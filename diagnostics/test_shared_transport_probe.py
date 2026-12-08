"""Offline tests: network sockets and actual process creation are forbidden."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import proxy_regression_harness as base
import shared_transport_probe as subject


class FakeHarness:
    def __init__(self, args, fail_probe=False):
        self.args, self.node, self.stop = args, ({} if args.node_json else None), threading.Event()
        self.origin = time.perf_counter()
        self.lock = threading.Lock()
        self.probe_entered = threading.Barrier(2)
        self.triple_overlap = threading.Event()
        self.active = self.active_probe = self.peak = self.peak_probe = 0
        self.calls = []
        self.fail_probe = fail_probe

    def stamp(self):
        return {"s": time.perf_counter() - self.origin, "utc": base.utc_now()}

    def shutdown(self):
        self.stop.set()
        self.probe_entered.abort()
        self.triple_overlap.set()

    def request(self, proxy, url, budget, limit, kind):
        begin = self.stamp()
        if self.fail_probe and kind == "probe" and proxy["label"] == "isolated":
            raise RuntimeError("fixture-secret-must-not-be-logged")
        allowance = budget.reserve(limit)
        with self.lock:
            self.calls.append((proxy["label"], kind, url))
            self.active += 1
            self.active_probe += kind == "probe"
            self.peak, self.peak_probe = max(self.peak, self.active), max(self.peak_probe, self.active_probe)
            if self.active == 3:
                self.triple_overlap.set()
        if kind == "probe":
            # The first request cannot finish until the peer really entered.
            # perf_counter avoids coarse Windows monotonic ticks hiding the
            # overlap of very short offline requests.
            try:
                self.probe_entered.wait(timeout=1)
            except threading.BrokenBarrierError:
                # A final unpaired request may be interrupted at experiment
                # teardown, or the deliberate peer failure aborts this gate.
                pass
        else:
            # Hold the fake download open until both HTTP workers actually
            # overlap it; do not guess scheduling with a short sleep.
            if not self.triple_overlap.wait(timeout=2):
                raise AssertionError("paired probes never overlapped download")
        end = self.stamp()
        body = min(allowance, 100) if kind == "download" else 0
        budget.settle(allowance, body)
        with self.lock:
            self.active -= 1
            self.active_probe -= kind == "probe"
        row = {"kind": kind, "start_s": begin["s"], "end_s": end["s"], "started_utc": begin["utc"], "ended_utc": end["utc"], "total_s": end["s"]-begin["s"], "ok": True, "measurement_valid": True, "body_bytes": body}
        if kind == "download":
            row.update(body_start_s=begin["s"], body_end_s=end["s"])
        return row

    def node_probe(self):
        begin = self.stamp()
        time.sleep(.002)
        end = self.stamp()
        return {"start_s": begin["s"], "end_s": end["s"], "ok": True, "connect_ms": 2}


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(callable(getattr(subject, "run_experiment", None)), "synchronous experiment must exist")
        self.socket_patch = patch.object(base.socket, "socket", side_effect=AssertionError("no network"))
        self.process_patch = patch.object(base.subprocess, "Popen", side_effect=AssertionError("no real subprocess"))
        self.socket_patch.start()
        self.process_patch.start()
        self.addCleanup(self.socket_patch.stop)
        self.addCleanup(self.process_patch.stop)

    def args(self):
        args = subject.parser().parse_args(["--run", "--production-json", "unused", "--isolated-json", "unused"])
        args.before_seconds = args.after_seconds = .06
        args.interval = .005
        args.min_samples = 1
        args.min_load_seconds = .01
        return args

    def proxies(self):
        return {name: {"label": name, "url": "socks5h://fixture:secret@127.0.0.1:" + port} for name, port in (("production", "12345"), ("isolated", "12346"))}

    def test_actual_concurrent_pairs_and_production_only_load(self):
        args = self.args()
        harness = FakeHarness(args)
        data = subject.run_experiment(harness, self.proxies(), args)
        self.assertEqual(harness.peak_probe, 2)
        self.assertEqual(harness.peak, 3)
        self.assertEqual([label for label, kind, _ in harness.calls if kind == "download"], ["production"])
        self.assertEqual({url for _, kind, url in harness.calls if kind == "probe"}, {args.probe_url})
        self.assertTrue(data["workers_stopped"])
        self.assertTrue(data["pairs"])
        self.assertTrue(all(pair["requests_overlap"] for pair in data["pairs"] if pair["complete"]))
        self.assertNotIn("secret", json.dumps(data))
        self.assertEqual(data["body_budget"]["unsettled_reservation_bytes"], 0)

    def test_isolated_load_path_preserves_probe_labels(self):
        args = self.args()
        args.load_path = "isolated"
        harness = FakeHarness(args)
        data = subject.run_experiment(harness, self.proxies(), args)
        self.assertEqual([label for label, kind, _ in harness.calls if kind == "download"], ["isolated"])
        self.assertEqual(data["load_path"], "isolated")
        self.assertEqual({row["path"] for row in data["http_probes"]}, {"production", "isolated"})

    def test_worker_failure_aborts_barriers_without_deadlock(self):
        args = self.args()
        harness = FakeHarness(args, fail_probe=True)
        start = time.monotonic()
        data = subject.run_experiment(harness, self.proxies(), args)
        self.assertLess(time.monotonic()-start, 1)
        self.assertTrue(data["workers_stopped"])
        self.assertEqual(data["status"], "failed")
        self.assertNotIn("fixture-secret", json.dumps(data))

    def test_timing_limits_and_control_budget(self):
        args = subject.parser().parse_args(["--run", "--production-json", "unused", "--isolated-json", "unused"])
        subject.validate(args)
        self.assertEqual(args.load_timeout, 70)
        self.assertGreaterEqual(args.before_seconds, 20)
        self.assertGreaterEqual(args.after_seconds, 20)
        self.assertGreater(subject.control_reserve(args), 262144)
        self.assertLess(subject.control_reserve(args), args.byte_limit)
        args.before_seconds = 19
        with self.assertRaises(ValueError):
            subject.validate(args)

    def test_node_enabled_reserves_four_real_gate_slots(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            node = Path(directory)/"node.json"
            node.write_text(json.dumps({"host": "192.0.2.1", "port": 22, "source_address": "192.0.2.2"}))
            args = subject.parser().parse_args(["--run", "--production-json", "unused", "--isolated-json", "unused", "--node-json", str(node)])
            subject.validate(args)
            self.assertEqual(args.concurrency, 4)
            with patch.object(base.shutil, "which", return_value="offline-curl"):
                harness = base.Harness(args)
            for _ in range(4):
                self.assertTrue(harness.gate.acquire(blocking=False))
            self.assertFalse(harness.gate.acquire(blocking=False))
            for _ in range(4):
                harness.gate.release()

    def test_request_reuses_stdin_credentials_and_redacts_result(self):
        from test_proxy_regression_harness import FakeProcess
        args = self.args()
        with patch.object(base.shutil, "which", return_value="offline-curl"):
            harness = base.Harness(args)
        FakeProcess.instances = []
        with patch.object(base.subprocess, "Popen", FakeProcess):
            result = harness.request(self.proxies()["production"], args.probe_url, base.ByteBudget(4096), 4096, "probe")
        process = FakeProcess.instances[0]
        self.assertNotIn("secret", " ".join(process.argv))
        self.assertIn(b"secret", process.stdin.written)
        self.assertNotIn(b"\r", process.stdin.written)
        self.assertNotIn("secret", json.dumps(result))

    def test_node_thread_runs_and_stops_with_paired_workers(self):
        args = self.args()
        args.node_json = "offline-fixture"
        data = subject.run_experiment(FakeHarness(args), self.proxies(), args)
        self.assertTrue(data["workers_stopped"])
        self.assertGreater(len(data["node_tcp"]), 0)

    def test_nan_rejected_before_any_request(self):
        args = self.args()
        args.before_seconds = float("nan")
        with self.assertRaises(ValueError):
            subject.validate(args)

    def test_interval_boundaries_and_missing_body(self):
        probes = [{"path": name, "pair_id": 0, "start_s": 9, "end_s": 11, "ok": True, "total_s": 2} for name in ("production", "isolated")]
        data = {"http_probes": probes, "node_tcp": [], "download": {"body_start_s": 10, "body_end_s": 20, "body_bytes": 100, "ok": True}, "body_budget": {"within_limit": True}, "status": "complete"}
        subject.summarize(data, 1, 1)
        self.assertTrue(all(row["phase"] == "transition" for row in probes))
        self.assertEqual(data["pairs"][0]["phase"], "transition")
        data["download"] = {}
        summary = subject.summarize(data, 1, 1)
        self.assertEqual(summary["status"], "inconclusive")
        self.assertTrue(all(row["phase"] == "unclassified" for row in probes))

    def test_output_is_exclusive_before_harness_creation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            root = Path(directory)
            prod, isolated, out = root/"prod.json", root/"isolated.json", root/"existing.json"
            prod.write_text(json.dumps({"proxy_url": "socks5h://u:secret@127.0.0.1:12345"}))
            isolated.write_text(json.dumps({"proxy_url": "socks5h://u:secret@127.0.0.1:12346"}))
            out.write_text("preserve me")
            with patch.object(base, "Harness") as constructor:
                with self.assertRaises(FileExistsError):
                    subject.main(["--run", "--production-json", str(prod), "--isolated-json", str(isolated), "--output", str(out)])
                constructor.assert_not_called()
            self.assertEqual(out.read_text(), "preserve me")


if __name__ == "__main__":
    unittest.main()
