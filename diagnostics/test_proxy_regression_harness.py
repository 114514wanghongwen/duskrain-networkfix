"""Offline tests: sockets and real subprocess creation are blocked."""
import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import proxy_regression_harness as h

WORK = Path(__file__).parent


def round_fixture(label, repetition=1):
    result = {"proxy_label": label, "repetition": repetition, "expected_paths": ["proxy"], "exit_before": {"address_sha256": "fixture-same-exit"}, "exit_after": {"address_sha256": "fixture-same-exit"}, "download": {"ok": True, "body_bytes": 1_000_000, "body_start_s": 10, "body_end_s": 30, "body_started_utc": "2026-12-08T12:00:10Z", "body_ended_utc": "2026-12-08T12:00:30Z"}, "body_budget": {"within_limit": True}, "http_probes": []}
    for start in (1, 3, 5, 11, 15, 19, 31, 33, 35):
        result["http_probes"].append({"path": "proxy", "start_s": start, "end_s": start + .5, "ok": True, "measurement_valid": True, "total_s": .5})
    return result


class RememberingInput(io.BytesIO):
    def close(self):
        self.written = self.getvalue()
        super().close()


class FakeProcess:
    instances = []
    body = b"192.0.2.7"
    stderr_bytes = (h.METRIC_MARKER + "200\t0.001\t0.1\t0.2\t0.3\t9\n").encode()

    def __init__(self, argv, **kwargs):
        self.argv = argv
        self.kwargs = kwargs
        self.stdin = RememberingInput()
        self.stdout = io.BytesIO(self.body)
        self.stderr = io.BytesIO(self.stderr_bytes)
        self.returncode = 0
        self.instances.append(self)

    def poll(self):
        return self.returncode

    def wait(self, **kwargs):
        return self.returncode

    def kill(self):
        self.returncode = -9


class OfflineRegressionTests(unittest.TestCase):
    def setUp(self):
        self.socket_guard = patch.object(h.socket, "socket", side_effect=AssertionError("offline test must not open a socket"))
        self.socket_guard.start()
        self.subprocess_guard = patch.object(h.subprocess, "Popen", side_effect=AssertionError("offline test must not spawn a real process"))
        self.subprocess_guard.start()
        FakeProcess.instances = []

    def tearDown(self):
        self.subprocess_guard.stop()
        self.socket_guard.stop()

    def test_builtin_invariants(self):
        with patch("builtins.print"):
            h.self_test()

    def test_credentials_never_enter_process_args_or_result(self):
        args = h.parser().parse_args(["--run", "--proxy", "current=unused.json"])
        proxy = {"label": "current", "url": "socks5h://fixture-user:fixture-secret@127.0.0.1:12345"}
        harness = h.Harness(args)
        budget = h.ByteBudget(10_000)
        with patch.object(h.subprocess, "Popen", FakeProcess):
            result = harness.request(proxy, "https://example.invalid/ip", budget, 4096, "exit", capture=True)
        self.assertTrue(result["ok"])
        self.assertEqual(result["address_sha256"], hashlib.sha256(b"192.0.2.7").hexdigest())
        self.assertNotIn("fixture-secret", " ".join(FakeProcess.instances[0].argv))
        self.assertNotIn("fixture-secret", json.dumps(result))
        self.assertNotIn(b"\r", FakeProcess.instances[0].stdin.written)
        self.assertIn(b"fixture-secret", FakeProcess.instances[0].stdin.written)
        self.assertEqual(budget.reserved, 0)

    def test_guest_script_stdin_is_binary_and_lf(self):
        args = h.parser().parse_args(["--run", "--proxy", "current=unused.json", "--guest-ssh-config", "fixture-ssh.conf", "--guest-target", "fixture-guest"])
        harness = h.Harness(args)
        with patch.object(h.subprocess, "Popen", FakeProcess):
            harness.request({"label": "current", "url": "socks5h://127.0.0.1:12345"}, "https://example.invalid/check", h.ByteBudget(10_000), 4096, "probe", guest=True)
        process = FakeProcess.instances[0]
        self.assertNotIn("text", process.kwargs)
        self.assertIn(b"export LC_ALL=C\nexec curl ", process.stdin.written)
        self.assertNotIn(b"\r", process.stdin.written)
        self.assertIn("StrictHostKeyChecking=yes", process.argv)

    def test_exception_messages_are_not_logged(self):
        args = h.parser().parse_args(["--run", "--proxy", "current=unused.json"])
        harness = h.Harness(args)
        budget = h.ByteBudget(10_000)
        with patch.object(h.subprocess, "Popen", side_effect=OSError("fixture-password-never-print")):
            result = harness.request({"label": "current", "url": "socks5h://127.0.0.1:12345"}, "https://example.invalid/check", budget, 4096, "probe")
        self.assertFalse(result["measurement_valid"])
        self.assertNotIn("fixture-password", json.dumps(result))
        self.assertEqual(budget.reserved, 0)

    def test_phase_crossing_does_not_count_as_during(self):
        data = round_fixture("candidate")
        for row in data["http_probes"]:
            if row["start_s"] == 19:
                row["end_s"] = 31
        summary = h.summarize_round(data)
        self.assertEqual(summary["paths"]["proxy"]["phases"]["during"]["valid_count"], 2)
        self.assertEqual(summary["status"], "inconclusive")

    def test_failure_is_preserved_instead_of_hidden_by_latency(self):
        data = round_fixture("current")
        row = next(row for row in data["http_probes"] if row["start_s"] == 15)
        row.update(ok=False, total_s=4, end_s=19)
        summary = h.summarize_round(data)
        phase = summary["paths"]["proxy"]["phases"]["during"]
        self.assertEqual(phase["failures"], 1)
        self.assertAlmostEqual(phase["failure_rate"], 1 / 3)
        self.assertEqual(phase["median_success_s"], .5)

    def test_same_proxy_url_is_read_without_exposing_credentials(self):
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            path = Path(directory) / "fixture.json"
            path.write_text(json.dumps({"nested": {"proxy_url": "socks5://user:fixture-password@127.0.0.1:10000"}}), encoding="utf-8")
            result = h.proxy_from_json("candidate=" + str(path), "nested.proxy_url")
            self.assertTrue(result["url"].startswith("socks5h://"))
            self.assertEqual(result["label"], "candidate")

    def test_missing_guest_samples_cannot_be_called_a_dual_path_comparison(self):
        # Self-contained analogue of a failed guest loop: only host samples
        # exist, so a healthy host must not imply a valid dual-path comparison.
        data = round_fixture("historical")
        data["expected_paths"] = ["proxy", "guest_reference"]
        summary = h.summarize_round(data)
        self.assertEqual(summary["status"], "inconclusive")
        self.assertTrue(any(issue.startswith("guest_reference:insufficient_samples") for issue in summary["issues"]))

    def test_old_remote_health_report_is_not_current_evidence(self):
        report = {"commands": [{"command": "vmstat 1 10", "exit_status": 0,
                   "started_utc": "2026-12-08T10:00:00Z", "finished_utc": "2026-12-08T10:00:10Z"}],
                  "Samples": [{"TimestampUtc": "2026-12-08T10:00:05Z", "CPUPercent": 1}]}
        overlap = h.resource_overlap(report, "2026-12-08T12:00:10Z", "2026-12-08T12:00:30Z")
        self.assertEqual(overlap["status"], "no_overlap")
        self.assertEqual(overlap["overlap_seconds"], 0)

    def test_fixture_valid_and_invalid_pairs(self):
        rounds = [round_fixture("current"), round_fixture("candidate"), round_fixture("current", 2), round_fixture("candidate", 2)]
        rounds[-1]["http_probes"] = [r for r in rounds[-1]["http_probes"] if r["start_s"] != 15]
        for row in rounds:
            row["summary"] = h.summarize_round(row)
        comparisons = h.compare_rounds(rounds)
        self.assertEqual(comparisons[0]["status"], "eligible_for_comparison")
        self.assertEqual(comparisons[1]["status"], "inconclusive")
        fixture_path = WORK / "proxy-regression-fixture.json"
        fixture = {"schema": h.SCHEMA, "synthetic_fixture": True, "rounds": rounds}
        if not fixture_path.exists():
            fixture_path.write_text(json.dumps(fixture, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    unittest.main(verbosity=2)
