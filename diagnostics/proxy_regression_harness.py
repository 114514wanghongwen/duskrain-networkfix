"""Bounded, credential-redacted proxy A/B diagnostics. Live work is opt-in.

Only --run starts network requests. --help, --self-test and --analyze-fixture
are offline. Existing app/network settings and evidence are never modified.
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import statistics
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

UTC = dt.timezone.utc
SCHEMA = "proxy-regression/v1"
METRIC_MARKER = "HARNESS_METRICS\t"
METRIC_FORMAT = "%{stderr}" + METRIC_MARKER + "%{http_code}\t%{time_connect}\t%{time_appconnect}\t%{time_starttransfer}\t%{time_total}\t%{size_download}\n"
ERROR_KINDS = {0: "none", 5: "proxy_resolution", 6: "endpoint_resolution", 7: "connect", 22: "http", 28: "timeout", 35: "tls", 47: "redirect", 60: "certificate", 63: "response_size_limit", 97: "proxy_handshake"}


def utc_now():
    return dt.datetime.now(UTC).isoformat()


def lf_bytes(text):
    """Pass bytes to subprocess stdin: Windows must not translate LF to CRLF."""
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def json_key(document, key):
    for part in key.split("."):
        document = document[part]
    return document


def proxy_from_json(spec, key):
    label, separator, filename = spec.partition("=")
    if not separator or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", label):
        raise ValueError("proxy_spec_requires_label_equals_json_file")
    proxy = json_key(read_json(filename), key)
    if not isinstance(proxy, str) or any(c in proxy for c in "\r\n\x00"):
        raise ValueError("invalid_proxy_url")
    parsed = urlsplit(proxy)
    if parsed.scheme not in {"socks5", "socks5h", "http", "https"} or not parsed.hostname or not parsed.port:
        raise ValueError("proxy_url_requires_supported_scheme_host_and_port")
    if parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
        raise ValueError("proxy_url_must_not_have_path_query_or_fragment")
    if parsed.scheme == "socks5":
        proxy = "socks5h:" + proxy[len("socks5:"):]
    return {"label": label, "url": proxy}


def endpoint_origin(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("endpoints_require_https_without_url_credentials")
    if any(c in url for c in "\r\n\x00"):
        raise ValueError("invalid_endpoint")
    return "https://" + parsed.netloc


def parse_utc(value):
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp_requires_timezone")
    return parsed.astimezone(UTC)


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def classify_interval(start, end, load_start, load_end):
    if load_start is None or load_end is None or load_end <= load_start:
        return "unclassified"
    if end <= load_start:
        return "before"
    if start >= load_end:
        return "after"
    if start >= load_start and end <= load_end:
        return "during"
    return "transition"


def summarize_round(round_data, min_samples=3, min_load_seconds=4):
    download = round_data.get("download", {})
    start = download.get("body_start_s")
    end = download.get("body_end_s")
    complete = bool(download.get("ok") and download.get("body_bytes", 0) > 0)
    duration = end - start if start is not None and end is not None else 0
    summary = {"load_body_seconds": round(duration, 3), "load_complete": complete, "paths": {}, "issues": []}
    if not complete:
        summary["issues"].append("download_failed_or_no_body")
    if duration < min_load_seconds:
        summary["issues"].append("load_window_too_short")
    if round_data.get("body_budget", {}).get("within_limit") is False:
        summary["issues"].append("body_budget_exceeded")
    rows = round_data.get("http_probes", [])
    expected_paths = round_data.get("expected_paths", ["proxy"])
    for path in expected_paths:
        selected = [r for r in rows if r.get("path") == path]
        phases = {}
        for row in selected:
            row["phase"] = classify_interval(row["start_s"], row["end_s"], start, end)
        for phase in ("before", "during", "after", "transition", "unclassified"):
            group = [r for r in selected if r["phase"] == phase]
            valid = [r for r in group if r.get("measurement_valid", True)]
            successes = [r for r in valid if r.get("ok")]
            latencies = [r["total_s"] for r in successes if isinstance(r.get("total_s"), (float, int))]
            phases[phase] = {"count": len(group), "valid_count": len(valid), "successes": len(successes), "failures": len(valid) - len(successes), "invalid_measurements": len(group) - len(valid), "failure_rate": (len(valid) - len(successes)) / len(valid) if valid else None, "median_success_s": statistics.median(latencies) if latencies else None, "p95_success_s": percentile(latencies, .95)}
        insufficient = [phase for phase in ("before", "during", "after") if phases[phase]["valid_count"] < min_samples]
        if insufficient:
            summary["issues"].append(path + ":insufficient_samples:" + ",".join(insufficient))
        summary["paths"][path] = {"phases": phases, "valid_for_comparison": not insufficient and complete and duration >= min_load_seconds}
    before = round_data.get("exit_before", {})
    after = round_data.get("exit_after", {})
    before_hash, after_hash = before.get("address_sha256"), after.get("address_sha256")
    if before_hash and after_hash:
        summary["exit_consistency"] = "same" if before_hash == after_hash else "changed"
    else:
        summary["exit_consistency"] = "unknown"
    if summary["exit_consistency"] != "same":
        summary["issues"].append("exit_" + summary["exit_consistency"])
    summary["node_tcp_phases"] = {}
    for phase in ("before", "during", "after", "transition", "unclassified"):
        group = [r for r in round_data.get("node_tcp", []) if classify_interval(r["start_s"], r["end_s"], start, end) == phase]
        latencies = [r["connect_ms"] for r in group if r.get("ok") and "connect_ms" in r]
        summary["node_tcp_phases"][phase] = {"count": len(group), "failures": sum(not r.get("ok") for r in group), "median_connect_ms": statistics.median(latencies) if latencies else None, "p95_connect_ms": percentile(latencies, .95)}
    summary["host_resource_samples_by_phase"] = {phase: sum(classify_interval(r["s"], r["s"], start, end) == phase for r in round_data.get("host_resources", []) if r.get("status") == "ok") for phase in ("before", "during", "after", "unclassified")}
    summary["status"] = "eligible_for_comparison" if not summary["issues"] else "inconclusive"
    return summary


def compare_rounds(rounds):
    labels = sorted({r["proxy_label"] for r in rounds})
    results = []
    for repetition in sorted({r["repetition"] for r in rounds}):
        group = [r for r in rounds if r["repetition"] == repetition]
        exits = [r.get("exit_before", {}).get("address_sha256") for r in group]
        same_exit = len(group) == len(labels) and all(exits) and len(set(exits)) == 1
        eligible = len(labels) >= 2 and same_exit and all(r["summary"]["status"] == "eligible_for_comparison" for r in group)
        results.append({"repetition": repetition, "labels": [r["proxy_label"] for r in group], "same_exit_across_proxies": same_exit if all(exits) else None, "status": "eligible_for_comparison" if eligible else "inconclusive", "reason": "Inspect before/during/after counts, failures and successful latency distributions; no automatic causality claim."})
    return results


class ByteBudget:
    """Reserve per-request body limits before concurrent requests begin."""
    def __init__(self, limit):
        self.limit = limit
        self.used = 0
        self.reserved = 0
        self.lock = threading.Lock()

    def reserve(self, wanted):
        with self.lock:
            allowance = min(wanted, max(0, self.limit - self.used - self.reserved))
            self.reserved += allowance
            return allowance

    def settle(self, allowance, received):
        with self.lock:
            self.reserved -= allowance
            self.used += received


class HostResources:
    def __init__(self):
        self.last_cpu = None

    def snapshot(self):
        if os.name != "nt":
            return {"status": "unsupported_platform"}
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(name, ctypes.c_ulonglong) for name in ("total_phys", "avail_phys", "total_commit", "avail_commit", "total_virtual", "avail_virtual", "extended_virtual")]
        class FileTime(ctypes.Structure):
            _fields_ = [("low", ctypes.c_ulong), ("high", ctypes.c_ulong)]
        memory = MemoryStatus()
        memory.length = ctypes.sizeof(memory)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
            return {"status": "memory_api_failed"}
        idle, kernel, user = FileTime(), FileTime(), FileTime()
        cpu_percent = None
        if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            values = [(x.high << 32) | x.low for x in (idle, kernel, user)]
            if self.last_cpu:
                di, dk, du = [a - b for a, b in zip(values, self.last_cpu)]
                if dk + du > 0:
                    cpu_percent = round(100 * (1 - di / (dk + du)), 2)
            self.last_cpu = values
        return {"status": "ok", "available_memory_bytes": memory.avail_phys, "total_memory_bytes": memory.total_phys, "commit_limit_bytes": memory.total_commit, "available_commit_bytes": memory.avail_commit, "cpu_percent_since_previous_sample": cpu_percent}


def resource_overlap(document, load_start_utc, load_end_utc):
    """Never reuse an old healthy sample as proof about a new load window."""
    if not load_start_utc or not load_end_utc:
        return {"status": "no_load_window", "overlap_seconds": 0}
    load_start, load_end = parse_utc(load_start_utc), parse_utc(load_end_utc)
    windows = []
    for cmd in document.get("commands", []):
        if cmd.get("command", "").startswith("vmstat ") and cmd.get("exit_status") == 0:
            windows.append((cmd["started_utc"], cmd["finished_utc"], "vmstat"))
    points = []
    for row in document.get("Samples", []):
        at = parse_utc(row["TimestampUtc"])
        if load_start <= at <= load_end:
            points.append({key: row[key] for key in ("TimestampUtc", "AvailableMiB", "CPUPercent", "PagesInputPerSec", "PageReadsPerSec", "DiskIdlePercent", "DiskQueueLength") if key in row})
    coverage = []
    for begin, finish, kind in windows:
        start, end = parse_utc(begin), parse_utc(finish)
        overlap = max(0, (min(end, load_end) - max(start, load_start)).total_seconds())
        coverage.append({"kind": kind, "started_utc": begin, "ended_utc": finish, "overlap_seconds": overlap, "covers_entire_load": start <= load_start and end >= load_end})
    overlap = max([x["overlap_seconds"] for x in coverage] or [0])
    status = "overlap_observed" if overlap > 0 or points else "no_overlap"
    return {"status": status, "overlap_seconds": overlap, "metric_windows": coverage, "host_samples_during_load": points, "limitations": "Resource report span is not continuous coverage. Only vmstat command windows and timestamped host samples are counted; sparse snapshots cannot rule out short spikes."}


class Harness:
    def __init__(self, args):
        self.args = args
        self.origin = time.monotonic()
        self.processes = set()
        self.process_lock = threading.Lock()
        self.gate = threading.Semaphore(args.concurrency)
        self.stop = threading.Event()
        self.curl = shutil.which(args.curl)
        if not self.curl:
            raise ValueError("curl_executable_not_found")
        self.node = read_json(args.node_json) if args.node_json else None
        if self.node:
            if not isinstance(self.node.get("host"), str) or not 1 <= int(self.node.get("port", 22)) <= 65535:
                raise ValueError("invalid_node_json")
            # Numeric addresses avoid making a separate unbound DNS request.
            if ipaddress.ip_address(self.node["host"]).version != 4:
                raise ValueError("node_requires_numeric_ipv4")
            if self.node.get("source_address") and ipaddress.ip_address(self.node["source_address"]).version != 4:
                raise ValueError("source_address_requires_ipv4")
        self.resource_reports = [Path(p) for p in args.resource_report]

    def stamp(self):
        return {"utc": utc_now(), "s": time.monotonic() - self.origin}

    def shutdown(self):
        self.stop.set()
        with self.process_lock:
            for proc in list(self.processes):
                if proc.poll() is None:
                    proc.kill()

    def request(self, proxy, url, budget, limit, kind, *, capture=False, guest=False):
        allowance = budget.reserve(limit)
        if allowance <= 0:
            at = self.stamp()
            return {"start_s": at["s"], "end_s": at["s"], "started_utc": at["utc"], "ended_utc": at["utc"], "ok": False, "measurement_valid": False, "error_kind": "body_budget_exhausted", "body_bytes": 0}
        begin = self.stamp()
        result = {"kind": kind, "start_s": begin["s"], "started_utc": begin["utc"], "ok": False, "measurement_valid": True, "body_bytes": 0, "body_limit_bytes": allowance}
        captured = bytearray()
        proc = None
        try:
            options = ["--disable", "--silent", "--show-error", "--fail", "--proto", "=https", "--proto-redir", "=https", "--noproxy", "", "--connect-timeout", str(self.args.connect_timeout), "--max-time", str(self.args.load_timeout if kind == "download" else self.args.probe_timeout), "--max-filesize", str(allowance), "--write-out", METRIC_FORMAT]
            if kind == "download":
                options.extend(["--limit-rate", str(self.args.download_rate), "--range", "0-" + str(allowance - 1), "--header", "Accept-Encoding: identity"])
                url = url.replace("{bytes}", str(allowance))
            endpoint_origin(url)
            if guest:
                import shlex
                if kind != "probe":
                    raise ValueError("guest_supports_reference_probes_only")
                # The guest's existing network route is a reference, not a candidate proxy.
                options = [item for item in options]
                command = "export LC_ALL=C\nexec curl " + " ".join(shlex.quote(item) for item in options + ["--output", "/dev/null", url]) + "\n"
                argv = [self.args.ssh, "-F", self.args.guest_ssh_config, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=5", self.args.guest_target, "sh -s"]
                stdin = lf_bytes(command)
            else:
                escaped_proxy = proxy["url"].replace("\\", "\\\\").replace('"', '\\"')
                stdin = lf_bytes('proxy = "' + escaped_proxy + '"\n')
                argv = [self.curl] + options + ["--config", "-", "--output", "-", url]
            with self.gate:
                if self.stop.is_set():
                    result["measurement_valid"] = False
                    result["error_kind"] = "cancelled"
                    return result
                launch = self.stamp()
                result.update(start_s=launch["s"], started_utc=launch["utc"])
                proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                with self.process_lock:
                    self.processes.add(proc)
                # Binary stdin is intentional. text=True reintroduced CRLF in the old script.
                proc.stdin.write(stdin)
                proc.stdin.close()
                timeout = (self.args.load_timeout if kind == "download" else self.args.probe_timeout) + 12
                timer = threading.Timer(timeout, proc.kill)
                timer.daemon = True
                timer.start()
                try:
                    while True:
                        chunk = proc.stdout.read1(min(65536, max(1, allowance - result["body_bytes"] + 1)))
                        if not chunk:
                            break
                        at = self.stamp()
                        if "body_start_s" not in result:
                            result["body_start_s"] = at["s"]
                            result["body_started_utc"] = at["utc"]
                        result["body_end_s"] = at["s"]
                        result["body_ended_utc"] = at["utc"]
                        result["body_bytes"] += len(chunk)
                        if capture and len(captured) < 4096:
                            captured.extend(chunk[:4096 - len(captured)])
                        if result["body_bytes"] > allowance:
                            proc.kill()
                            result["error_kind"] = "stream_body_limit_exceeded"
                            break
                    stderr = proc.stderr.read(32768).decode("utf-8", errors="replace")
                    returncode = proc.wait(timeout=3)
                finally:
                    timer.cancel()
                result["returncode"] = returncode
                metrics = next((line[len(METRIC_MARKER):].split("\t") for line in stderr.splitlines() if line.startswith(METRIC_MARKER)), None)
                if metrics and len(metrics) == 6:
                    try:
                        result.update(http_status=int(metrics[0]), connect_s=float(metrics[1]), tls_s=float(metrics[2]), first_byte_s=float(metrics[3]), total_s=float(metrics[4]), curl_body_bytes=int(float(metrics[5])))
                    except ValueError:
                        result["measurement_valid"] = False
                        result["error_kind"] = "invalid_curl_metrics"
                else:
                    result["measurement_valid"] = False
                    result["error_kind"] = "missing_curl_metrics"
                if guest:
                    result["body_bytes"] = result.get("curl_body_bytes", 0)
                result.setdefault("error_kind", ERROR_KINDS.get(returncode, "curl_or_transport_error"))
                result["ok"] = returncode == 0 and 200 <= result.get("http_status", 0) < 300 and result["measurement_valid"]
                if kind == "probe" and self.args.expected_status:
                    result["ok"] = result["ok"] and result.get("http_status") == self.args.expected_status
                if capture and result["ok"]:
                    try:
                        body = captured.decode("utf-8").strip()
                        if body.startswith("{"):
                            body = json.loads(body)["ip"]
                        address = str(ipaddress.ip_address(body))
                        result["address_sha256"] = hashlib.sha256(address.encode("ascii")).hexdigest()
                    except (ValueError, KeyError, TypeError):
                        result["ok"] = False
                        result["error_kind"] = "exit_endpoint_did_not_return_ip"
        except Exception as error:
            result["measurement_valid"] = False
            result["error_kind"] = "local_" + type(error).__name__
        finally:
            if proc:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                for pipe in (proc.stdin, proc.stdout, proc.stderr):
                    if pipe and not pipe.closed:
                        pipe.close()
                with self.process_lock:
                    self.processes.discard(proc)
            finish = self.stamp()
            result.update(end_s=finish["s"], ended_utc=finish["utc"])
            result.setdefault("total_s", finish["s"] - result["start_s"])
            budget.settle(allowance, result["body_bytes"])
        return result

    def node_probe(self):
        start = self.stamp()
        row = {"start_s": start["s"], "started_utc": start["utc"], "ok": False}
        try:
            with self.gate:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.settimeout(self.args.connect_timeout)
                    if self.node.get("source_address"):
                        sock.bind((self.node["source_address"], 0))
                    tick = time.monotonic()
                    sock.connect((self.node["host"], int(self.node.get("port", 22))))
                    row.update(ok=True, connect_ms=round((time.monotonic() - tick) * 1000, 3))
        except Exception as error:
            row["error_kind"] = type(error).__name__
        finish = self.stamp()
        row.update(end_s=finish["s"], ended_utc=finish["utc"])
        return row

    def run_round(self, proxy, repetition):
        args = self.args
        budget = ByteBudget(args.byte_limit)
        finished = threading.Event()
        resources = HostResources()
        data = {"proxy_label": proxy["label"], "repetition": repetition, "started_utc": utc_now(), "expected_paths": ["proxy"] + (["guest_reference"] if args.guest_ssh_config else []), "http_probes": [], "node_tcp": [], "host_resources": []}
        data["exit_before"] = self.request(proxy, args.exit_url, budget, 4096, "exit", capture=True)

        def http_loop():
            while not finished.is_set() and not self.stop.is_set():
                row = self.request(proxy, args.probe_url, budget, 4096, "probe")
                row["path"] = "proxy"
                data["http_probes"].append(row)
                if args.guest_ssh_config and not finished.is_set() and not self.stop.is_set():
                    reference = self.request(proxy, args.probe_url, budget, 4096, "probe", guest=True)
                    reference["path"] = "guest_reference"
                    data["http_probes"].append(reference)
                finished.wait(args.interval)

        def diagnostic_loop():
            while not finished.is_set() and not self.stop.is_set():
                at = self.stamp()
                data["host_resources"].append({"utc": at["utc"], "s": at["s"], **resources.snapshot()})
                if self.node:
                    data["node_tcp"].append(self.node_probe())
                finished.wait(args.interval)

        workers = [threading.Thread(target=http_loop, name="http-probes"), threading.Thread(target=diagnostic_loop, name="resource-probes")]
        for worker in workers:
            worker.start()
        try:
            self.stop.wait(args.before_seconds)
            data["download"] = self.request(proxy, args.download_url, budget, args.byte_limit - args.control_reserve, "download")
            self.stop.wait(args.after_seconds)
        finally:
            finished.set()
            for worker in workers:
                worker.join(timeout=args.probe_timeout + args.connect_timeout + 20)
            if any(worker.is_alive() for worker in workers):
                self.shutdown()
                raise RuntimeError("diagnostic_worker_did_not_finish")
        data["exit_after"] = self.request(proxy, args.exit_url, budget, 4096, "exit", capture=True)
        data["finished_utc"] = utc_now()
        data["body_budget"] = {"limit_bytes": args.byte_limit, "received_bytes": budget.used, "unsettled_reservation_bytes": budget.reserved, "within_limit": budget.used <= args.byte_limit, "scope": "HTTP response body bytes; TLS/TCP/SSH headers, ACKs and retransmissions are outside this application-level budget."}
        download = data.get("download", {})
        for row in data["node_tcp"]:
            row["phase"] = classify_interval(row["start_s"], row["end_s"], download.get("body_start_s"), download.get("body_end_s"))
        data["external_resources"] = attach_resource_reports(data, self.resource_reports)
        data["summary"] = summarize_round(data, args.min_samples, args.min_load_seconds)
        return data


def attach_resource_reports(round_data, paths):
    download = round_data.get("download", {})
    attached = []
    for path in paths:
        try:
            attached.append({"filename": Path(path).name, **resource_overlap(read_json(path), download.get("body_started_utc"), download.get("body_ended_utc"))})
        except (OSError, ValueError, KeyError, TypeError):
            attached.append({"filename": Path(path).name, "status": "unavailable_or_invalid", "overlap_seconds": 0})
    return attached


def self_test():
    assert lf_bytes("a\r\nb\rc\n") == b"a\nb\nc\n"
    assert b"\r" not in lf_bytes("while true; do\r\n true\r\ndone\r\n")
    assert classify_interval(1, 3, 4, 9) == "before"
    assert classify_interval(5, 8, 4, 9) == "during"
    assert classify_interval(8, 10, 4, 9) == "transition"
    assert classify_interval(9, 10, 4, 9) == "after"
    assert classify_interval(1, 2, None, None) == "unclassified"
    budget = ByteBudget(100)
    assert budget.reserve(80) == 80
    assert budget.reserve(40) == 20
    budget.settle(80, 30)
    assert budget.reserve(70) == 50
    stale = {"commands": [{"command": "vmstat 1 21", "exit_status": 0, "started_utc": "2026-12-08T09:21:06Z", "finished_utc": "2026-12-08T09:21:27Z"}]}
    assert resource_overlap(stale, "2026-12-08T10:00:00Z", "2026-12-08T10:00:20Z")["status"] == "no_overlap"
    assert resource_overlap(stale, "2026-12-08T09:21:10Z", "2026-12-08T09:21:20Z")["metric_windows"][0]["covers_entire_load"] is True
    round_data = {"download": {"ok": True, "body_bytes": 10, "body_start_s": 10, "body_end_s": 20}, "exit_before": {"address_sha256": "same"}, "exit_after": {"address_sha256": "same"}, "http_probes": []}
    for start in (1, 3, 5, 11, 13, 15, 21, 23, 25):
        round_data["http_probes"].append({"path": "proxy", "start_s": start, "end_s": start + 1, "total_s": 1, "ok": True, "measurement_valid": True})
    assert summarize_round(round_data)["status"] == "eligible_for_comparison"
    round_data["expected_paths"] = ["proxy", "guest_reference"]
    assert summarize_round(round_data)["status"] == "inconclusive"
    round_data["expected_paths"] = ["proxy"]
    round_data["http_probes"][3]["measurement_valid"] = False
    assert summarize_round(round_data)["status"] == "inconclusive"
    round_data["http_probes"][3]["measurement_valid"] = True
    round_data["exit_after"]["address_sha256"] = "changed"
    assert summarize_round(round_data)["status"] == "inconclusive"
    print(json.dumps({"status": "passed", "offline": True, "checks": ["binary_LF_shell_input", "interval_overlap_classification", "concurrent_body_budget_reservations", "stale_resource_rejection", "missing_guest_probe_rejection", "invalid_measurement_rejection", "exit_change_rejection"]}))


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", action="store_true", help="Explicitly run bounded live measurements")
    mode.add_argument("--self-test", action="store_true", help="Run offline invariant checks; no network")
    mode.add_argument("--analyze-fixture", metavar="JSON", help="Recompute summaries from an offline report/fixture")
    p.add_argument("--proxy", action="append", default=[], metavar="LABEL=JSON_FILE", help="Read proxy URL from this JSON; repeat for current/candidate")
    p.add_argument("--proxy-key", default="proxy_url", help="Dotted JSON key containing the proxy URL")
    p.add_argument("--probe-url", default="https://www.gstatic.com/generate_204")
    p.add_argument("--expected-status", type=int, default=204, help="Probe HTTP status; 0 accepts any 2xx")
    p.add_argument("--download-url", default="https://speed.cloudflare.com/__down?bytes={bytes}", help="HTTPS URL; {bytes} is replaced with the bounded load allocation")
    p.add_argument("--exit-url", default="https://api.ipify.org", help="Endpoint returning plain IP or JSON {ip:...}; only SHA256 is stored")
    p.add_argument("--node-json", help="Optional JSON {host: numeric IPv4, port: 22, source_address: local IPv4}")
    p.add_argument("--resource-report", action="append", default=[], help="Existing timestamped host/server diagnostic JSON; checked for real overlap")
    p.add_argument("--guest-ssh-config", help="Optional existing OpenSSH config for guest reference probes; not a candidate path")
    p.add_argument("--guest-target", help="Host alias in the existing SSH config; paired with --guest-ssh-config")
    p.add_argument("--curl", default="curl.exe" if os.name == "nt" else "curl")
    p.add_argument("--ssh", default="ssh.exe" if os.name == "nt" else "ssh")
    p.add_argument("--byte-limit", type=int, default=10_000_000, help="Maximum HTTP response body budget per proxy round, decimal bytes")
    p.add_argument("--control-reserve", type=int, default=262_144, help="Part of body budget reserved for exit/probe responses")
    p.add_argument("--download-rate", type=int, default=400_000, help="Curl body byte/second rate cap; encourages a measurable load window")
    p.add_argument("--concurrency", type=int, choices=(1, 2, 3), default=3, help="Maximum simultaneous network subprocesses/sockets")
    p.add_argument("--repeats", type=int, default=1, help="Repeat all proxy rounds, reversing order on alternate repeats")
    p.add_argument("--before-seconds", type=float, default=10)
    p.add_argument("--after-seconds", type=float, default=10)
    p.add_argument("--interval", type=float, default=1)
    p.add_argument("--connect-timeout", type=float, default=4)
    p.add_argument("--probe-timeout", type=float, default=6)
    p.add_argument("--load-timeout", type=float, default=35)
    p.add_argument("--min-samples", type=int, default=3)
    p.add_argument("--min-load-seconds", type=float, default=4)
    p.add_argument("--output", help="New JSON output path; refuses to overwrite an existing file")
    return p


def main():
    args = parser().parse_args()
    if args.self_test:
        self_test()
        return 0
    if args.analyze_fixture:
        report = read_json(args.analyze_fixture)
        for round_data in report["rounds"]:
            if args.resource_report:
                round_data["external_resources"] = attach_resource_reports(round_data, args.resource_report)
            round_data["summary"] = summarize_round(round_data, args.min_samples, args.min_load_seconds)
        result = {"offline": True, "round_summaries": [{"proxy_label": r["proxy_label"], "repetition": r["repetition"], "summary": r["summary"], "external_resources": r.get("external_resources", [])} for r in report["rounds"]], "comparisons": compare_rounds(report["rounds"])}
        if args.output:
            with Path(args.output).open("x", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if not args.proxy:
        raise ValueError("at_least_one_proxy_json_is_required")
    if bool(args.guest_ssh_config) != bool(args.guest_target):
        raise ValueError("guest_config_and_target_must_be_supplied_together")
    if not 1 <= args.repeats <= 5 or args.byte_limit < 65536 or not 8192 <= args.control_reserve < args.byte_limit:
        raise ValueError("invalid_round_or_body_budget_limits")
    if args.download_rate <= 0 or args.interval < .5 or args.min_samples < 1 or min(args.before_seconds, args.after_seconds, args.connect_timeout, args.probe_timeout, args.load_timeout, args.min_load_seconds) <= 0:
        raise ValueError("invalid_timing_or_rate_limits")
    for url in (args.probe_url, args.download_url, args.exit_url):
        endpoint_origin(url)
    proxies = [proxy_from_json(spec, args.proxy_key) for spec in args.proxy]
    if len({proxy["label"] for proxy in proxies}) != len(proxies):
        raise ValueError("proxy_labels_must_be_unique")
    if len({proxy["url"] for proxy in proxies}) != len(proxies):
        raise ValueError("proxy_urls_must_be_distinct")
    output = Path(args.output) if args.output else Path(__file__).with_name("proxy-regression-" + dt.datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + ".json")
    # Exclusive creation happens before any live request; never clobber earlier evidence.
    stream = output.open("x", encoding="utf-8")
    report = {"schema": SCHEMA, "started_utc": utc_now(), "status": "running", "settings": {"proxy_labels": [proxy["label"] for proxy in proxies], "body_limit_per_round": args.byte_limit, "download_rate": args.download_rate, "concurrency": args.concurrency, "repeats": args.repeats, "before_seconds": args.before_seconds, "after_seconds": args.after_seconds, "interval": args.interval, "connect_timeout": args.connect_timeout, "probe_timeout": args.probe_timeout, "load_timeout": args.load_timeout, "min_samples": args.min_samples, "min_load_seconds": args.min_load_seconds, "node_tcp_enabled": bool(args.node_json), "guest_reference_enabled": bool(args.guest_ssh_config), "probe_origin": endpoint_origin(args.probe_url), "download_origin": endpoint_origin(args.download_url), "exit_origin": endpoint_origin(args.exit_url)}, "rounds": [], "limitations": ["Sequential A/B rounds share endpoints and application body limits but occur at different wall-clock times; alternate order/repeat before generalizing.", "HTTP time_connect can refer to the local SOCKS listener, not the complete remote tunnel; connect/TLS/total values are reported separately.", "Successful latency statistics exclude failed probes; always inspect failure rate alongside median/p95.", "Intervals crossing load boundaries are transition samples and excluded from before/during/after comparisons.", "The body window is observed from local curl stdout chunks, not a packet capture; short loads or sparse samples are inconclusive.", "Optional guest reference uses its existing route and must never be described as traffic through the candidate proxy.", "A TCP connection check does not establish SSH-channel or remote application health. Local resources and externally supplied server reports are distinguished.", "Body budgets exclude wire overhead and retransmissions. A failing/oversized endpoint is reported, not silently treated as completed load."]}
    harness = None
    try:
        harness = Harness(args)
        for repeat in range(1, args.repeats + 1):
            order = proxies if repeat % 2 else list(reversed(proxies))
            for proxy in order:
                print(json.dumps({"event": "round_started", "proxy_label": proxy["label"], "repetition": repeat, "utc": utc_now()}), flush=True)
                report["rounds"].append(harness.run_round(proxy, repeat))
                print(json.dumps({"event": "round_finished", "proxy_label": proxy["label"], "repetition": repeat, "status": report["rounds"][-1]["summary"]["status"]}), flush=True)
        report["status"] = "complete"
    except KeyboardInterrupt:
        report["status"] = "interrupted"
    except Exception as error:
        report["status"] = "failed"
        report["error_kind"] = type(error).__name__
    finally:
        if harness:
            harness.shutdown()
        report["finished_utc"] = utc_now()
        report["comparisons"] = compare_rounds(report["rounds"])
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.close()
    print(json.dumps({"status": report["status"], "output_filename": output.name, "round_count": len(report["rounds"])}))
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        # Never stringify arbitrary OS/library exceptions: they can contain config/URLs.
        print(json.dumps({"status": "failed", "error_kind": type(error).__name__}), file=sys.stderr)
        raise SystemExit(2)
