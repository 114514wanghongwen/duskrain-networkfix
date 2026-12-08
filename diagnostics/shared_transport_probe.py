"""One selected-path download with paired production/isolated HTTPS probes.

Only --run enables traffic. Proxy URLs are read by the existing credential
loader, and existing Harness.request sends them to curl over binary stdin.
This script never launches/reconfigures a proxy or changes production settings.
"""
import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
import statistics
import sys
import threading

import proxy_regression_harness as base

PATHS = ("production", "isolated")


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--run", action="store_true")
    modes.add_argument("--self-test", action="store_true", help="Offline tests; sockets/process launches are blocked")
    p.add_argument("--production-json", help="Existing JSON with production proxy URL")
    p.add_argument("--isolated-json", help="Existing JSON with isolated listener proxy URL")
    p.add_argument("--load-path", choices=PATHS, default="production", help="Download route; probe labels remain unchanged")
    p.add_argument("--proxy-key", default="proxy_url")
    p.add_argument("--node-json", help="Optional existing numeric IPv4 node/source_address JSON")
    p.add_argument("--probe-url", default="https://www.gstatic.com/generate_204")
    p.add_argument("--expected-status", type=int, default=204)
    p.add_argument("--download-url", default="https://speed.cloudflare.com/__down?bytes={bytes}")
    p.add_argument("--byte-limit", type=int, choices=(30_000_000, 50_000_000), default=30_000_000, help="Total response body cap, including probes; control reserve is subtracted from download")
    p.add_argument("--download-rate", type=int, default=2_000_000)
    p.add_argument("--before-seconds", type=float, default=20)
    p.add_argument("--after-seconds", type=float, default=20)
    p.add_argument("--interval", type=float, default=1, help="Wait after both requests finish before next pair")
    p.add_argument("--connect-timeout", type=float, default=4)
    p.add_argument("--probe-timeout", type=float, default=6)
    p.add_argument("--load-timeout", type=float, default=70)
    p.add_argument("--min-samples", type=int, default=3)
    p.add_argument("--min-load-seconds", type=float, default=10)
    p.add_argument("--max-pair-skew", type=float, default=.25)
    p.add_argument("--curl", default="curl.exe" if os.name == "nt" else "curl")
    p.add_argument("--output", help="Exclusive new JSON output, opened before requests")
    p.set_defaults(resource_report=[], concurrency=3)
    return p


def control_reserve(args):
    # Zero-duration probes give the largest pair count. Include curl's outer
    # watchdog margin (+12), final in-flight probes and scheduling endpoints.
    duration = args.before_seconds + args.load_timeout + 12 + args.after_seconds + args.probe_timeout + 12
    return (math.ceil(duration / args.interval) + 4) * 2 * 4096


def validate(args):
    if not args.production_json or not args.isolated_json:
        raise ValueError("both_proxy_json_files_required")
    times = (args.before_seconds, args.after_seconds, args.interval, args.connect_timeout, args.probe_timeout, args.load_timeout, args.min_load_seconds, args.max_pair_skew)
    if not all(math.isfinite(x) for x in times):
        raise ValueError("finite_timing_required")
    if not (20 <= args.before_seconds <= 60 and 20 <= args.after_seconds <= 60 and .5 <= args.interval <= 5):
        raise ValueError("before_after_require_20_to_60_seconds_interval_half_to_five")
    if not (0 < args.connect_timeout <= args.probe_timeout <= 10 and 0 < args.load_timeout <= 70):
        raise ValueError("invalid_timeouts")
    if args.byte_limit not in (30_000_000, 50_000_000) or not 1 <= args.download_rate <= 5_000_000:
        raise ValueError("invalid_body_or_rate_budget")
    if args.min_samples < 1 or args.min_load_seconds <= 0 or not 0 < args.max_pair_skew <= 1:
        raise ValueError("invalid_comparison_limits")
    if control_reserve(args) >= args.byte_limit:
        raise ValueError("insufficient_load_budget")
    for url in (args.probe_url, args.download_url):
        base.endpoint_origin(url)
    args.concurrency = 4 if args.node_json else 3


def summarize(data, min_samples=3, min_load_seconds=10, max_pair_skew=.25):
    data["expected_paths"] = list(PATHS)
    summary = base.summarize_round(data, min_samples, min_load_seconds)
    # This experiment has no additional public IP calls. Listener/node/config
    # equivalence is an operator precondition, not a fabricated exit result.
    summary["issues"] = [issue for issue in summary["issues"] if issue != "exit_unknown"]
    summary.pop("exit_consistency", None)
    load = data.get("download", {})
    start, end = load.get("body_start_s"), load.get("body_end_s")
    pairs = []
    for pair_id in sorted({row["pair_id"] for row in data["http_probes"]}):
        rows = {row["path"]: row for row in data["http_probes"] if row["pair_id"] == pair_id}
        pair = {"pair_id": pair_id, "complete": all(name in rows for name in PATHS)}
        if pair["complete"]:
            a, b = (rows[name] for name in PATHS)
            skew = abs(a["start_s"]-b["start_s"])
            overlap = min(a["end_s"], b["end_s"]) > max(a["start_s"], b["start_s"])
            pair.update(start_skew_s=skew, requests_overlap=overlap, phase=base.classify_interval(min(a["start_s"], b["start_s"]), max(a["end_s"], b["end_s"]), start, end), valid=all(r.get("measurement_valid", True) for r in (a,b)) and overlap and skew <= max_pair_skew,
                        production_ok=bool(a.get("ok")), isolated_ok=bool(b.get("ok")))
            if a.get("ok") and b.get("ok"):
                pair["production_minus_isolated_s"] = a["total_s"]-b["total_s"]
        pairs.append(pair)
    data["pairs"] = pairs
    summary["paired_phases"] = {}
    for phase in ("before", "during", "after", "transition", "unclassified"):
        selected = [pair for pair in pairs if pair.get("phase") == phase and pair.get("valid")]
        deltas = [pair["production_minus_isolated_s"] for pair in selected if "production_minus_isolated_s" in pair]
        summary["paired_phases"][phase] = {"valid_pairs": len(selected), "production_failed_only": sum(not p["production_ok"] and p["isolated_ok"] for p in selected), "isolated_failed_only": sum(p["production_ok"] and not p["isolated_ok"] for p in selected), "both_failed": sum(not p["production_ok"] and not p["isolated_ok"] for p in selected), "median_success_delta_s": statistics.median(deltas) if deltas else None}
        if phase in ("before", "during", "after") and len(selected) < min_samples:
            summary["issues"].append("insufficient_synchronous_pairs:" + phase)
    if data.get("status") != "complete":
        summary["issues"].append("experiment_incomplete")
    summary["status"] = "eligible_for_comparison" if not summary["issues"] else "inconclusive"
    for row in data.get("node_tcp", []):
        row["phase"] = base.classify_interval(row["start_s"], row["end_s"], start, end)
    return summary


def run_experiment(harness, proxies, args):
    budget = base.ByteBudget(args.byte_limit)
    finished = threading.Event()
    pair_begin, pair_end = threading.Barrier(2), threading.Barrier(2)
    ready = threading.Barrier(3)
    lock = threading.Lock()
    data = {"status": "running", "started_utc": base.utc_now(), "load_path": args.load_path, "http_probes": [], "node_tcp": [], "worker_errors": []}

    def abort():
        for barrier in (ready, pair_begin, pair_end):
            barrier.abort()

    def http_worker(path):
        pair_id = 0
        try:
            ready.wait(timeout=10)
            while not finished.is_set() and not harness.stop.is_set():
                pair_begin.wait(timeout=args.probe_timeout + 20)
                if finished.is_set() or harness.stop.is_set():
                    break
                row = harness.request(proxies[path], args.probe_url, budget, 4096, "probe")
                row.update(path=path, pair_id=pair_id)
                with lock:
                    data["http_probes"].append(row)
                pair_end.wait(timeout=args.probe_timeout + 20)
                pair_id += 1
                finished.wait(args.interval)
        except threading.BrokenBarrierError:
            if not finished.is_set() and not harness.stop.is_set():
                with lock:
                    data["worker_errors"].append({"path": path, "error_kind": "barrier_broken"})
                harness.shutdown()
        except Exception as error:
            with lock:
                data["worker_errors"].append({"path": path, "error_kind": type(error).__name__})
            harness.shutdown()
        finally:
            abort()

    def node_worker():
        try:
            while not finished.is_set() and not harness.stop.is_set():
                data["node_tcp"].append(harness.node_probe())
                finished.wait(args.interval)
        except Exception as error:
            with lock:
                data["worker_errors"].append({"path": "node_tcp", "error_kind": type(error).__name__})
            harness.shutdown()
            abort()

    workers = [threading.Thread(target=http_worker, args=(path,), name="paired-"+path) for path in PATHS]
    if harness.node is not None:
        workers.append(threading.Thread(target=node_worker, name="paired-node-tcp"))
    for worker in workers:
        worker.start()
    try:
        ready.wait(timeout=10)
        data["baseline_start"] = harness.stamp()
        if not harness.stop.wait(args.before_seconds):
            data["download"] = harness.request(proxies[args.load_path], args.download_url, budget, args.byte_limit-control_reserve(args), "download")
            data["after_start"] = harness.stamp()
            harness.stop.wait(args.after_seconds)
        data["status"] = "failed" if data["worker_errors"] or harness.stop.is_set() else "complete"
    except KeyboardInterrupt:
        data["status"] = "interrupted"
        harness.shutdown()
    except Exception as error:
        data.update(status="failed", error_kind=type(error).__name__)
        harness.shutdown()
    finally:
        finished.set()
        abort()
        for worker in workers:
            worker.join(timeout=args.probe_timeout + args.connect_timeout + 16)
        data["workers_stopped"] = not any(worker.is_alive() for worker in workers)
        if not data["workers_stopped"]:
            harness.shutdown()
            data["status"] = "failed"
        data["finished_utc"] = base.utc_now()
    if data["worker_errors"]:
        data["status"] = "failed"
    data["http_probes"].sort(key=lambda row: (row["pair_id"], row["path"]))
    data["body_budget"] = {"limit_bytes": budget.limit, "received_bytes": budget.used, "unsettled_reservation_bytes": budget.reserved, "control_reserve_bytes": control_reserve(args), "within_limit": budget.used <= budget.limit and budget.reserved == 0}
    data["summary"] = summarize(data, args.min_samples, args.min_load_seconds, args.max_pair_skew)
    return data


def main(argv=None):
    args = parser().parse_args(argv)
    if args.self_test:
        import unittest
        suite = unittest.defaultTestLoader.loadTestsFromName("test_shared_transport_probe")
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    validate(args)
    proxies = {name: base.proxy_from_json(name+"="+filename, args.proxy_key) for name, filename in (("production", args.production_json), ("isolated", args.isolated_json))}
    if proxies["production"]["url"] == proxies["isolated"]["url"]:
        raise ValueError("proxy_urls_must_be_distinct")
    output = Path(args.output) if args.output else Path(__file__).with_name("shared-transport-" + dt.datetime.now(base.UTC).strftime("%Y%m%dT%H%M%S") + ".json")
    with output.open("x", encoding="utf-8") as stream:
        report = {"schema": "shared-transport-probe/v1", "status": "running", "started_utc": base.utc_now(), "settings": {key: getattr(args, key) for key in ("byte_limit", "download_rate", "before_seconds", "after_seconds", "interval", "connect_timeout", "probe_timeout", "load_timeout", "concurrency", "min_samples", "min_load_seconds", "max_pair_skew")}, "limitations": ["Same node, credentials, interface, DNS, host-key policy and route must be verified outside this harness; only the two local listeners should differ.", "A second listener/process/SSH connection is a confounder: one experiment can localize transport contention, not establish private-client patch benefit or universal causality.", "No additional exit-IP service is queried; egress equivalence is not independently verified here.", "The body window is first/last observed curl stdout chunk, not continuous packet-level occupancy. Boundary-crossing requests/pairs are transitions.", "Successful latency deltas exclude failures; inspect paired failure counts as well. TCP success does not prove SSH channel health.", "The HTTP body cap includes probes; TCP/TLS/SSH overhead, retransmissions and ACKs are excluded. No endpoint or proxy credentials are written."]}
        report["settings"].update(load_path=args.load_path, probe_origin=base.endpoint_origin(args.probe_url), download_origin=base.endpoint_origin(args.download_url), node_tcp_enabled=bool(args.node_json), download_body_limit=args.byte_limit-control_reserve(args))
        harness = None
        try:
            harness = base.Harness(args)
            report["experiment"] = run_experiment(harness, proxies, args)
            report["status"] = report["experiment"]["status"]
        except KeyboardInterrupt:
            report["status"] = "interrupted"
        except Exception as error:
            report.update(status="failed", error_kind=type(error).__name__)
        finally:
            if harness:
                harness.shutdown()
            report["finished_utc"] = base.utc_now()
            json.dump(report, stream, indent=2)
    print(json.dumps({"status": report["status"], "output_filename": output.name}))
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_kind": type(error).__name__}), file=sys.stderr)
        raise SystemExit(2)
