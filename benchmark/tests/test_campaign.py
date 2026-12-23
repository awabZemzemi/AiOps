"""Campaign contracts without network access, real credentials or workload changes."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from uuid import uuid4

import httpx
from langchain_core.messages import AIMessage

from backend.investigations.telemetry import tool_metadata
from benchmark import runner, runtime, report
from benchmark.catalog import load_catalog
from benchmark.cli import confirmation, main
from benchmark.evaluation import grade, summarize, write_json
from benchmark.safety import SafetyError

CASES = load_catalog()
CASE = CASES["INC-001"]
SCORES = dict(root_cause=4, evidence=2, reasoning=1, uncertainty=0)


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(runtime, "RESULTS", self.root))

    def test_confirmation_ignores_only_surrounding_whitespace(self):
        with patch("sys.stdin.isatty", return_value=True), patch("builtins.input") as prompt:
            prompt.return_value = "  run baseline "
            confirmation("run", "baseline")
            for value in ("run full", "run  baseline", "baseline", ""):
                prompt.return_value = value
                with self.subTest(value=value), self.assertRaises(SafetyError):
                    confirmation("run", "baseline")

    def test_selection_dry_run_and_agent_boundary(self):
        for suite, count in (("smoke", 3), ("baseline", 11), ("full", 33)):
            self.assertEqual(runner.plan(CASES, suite)["planned"], count)
        with self.assertRaises(SafetyError):
            runner.plan(CASES, "INC-011")
        with patch("benchmark.runner.client") as api, patch("benchmark.runner.preflight") as check, \
             patch("builtins.print"):
            self.assertEqual(main(["run", "--suite", "full", "--dry-run"]), 0)
            api.assert_not_called()
            check.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])
        for key in runner.CORE:
            request = runner.question(CASES[key])
            self.assertEqual(set(request), {"message", "namespace"})
            self.assertIn("aiops-bench", request["message"])
            self.assertNotIn(key, request["message"])
            self.assertNotIn(CASES[key]["ground_truth"], request["message"])

    def test_partial_baseline(self):
        plan = runner.plan(CASES, "baseline", "INC-006")
        self.assertEqual(plan["incidents"], ["INC-006", "INC-007", "INC-008", "INC-009", "INC-010", "INC-028"])
        self.assertEqual(plan["planned"], 6)
        with self.assertRaises(SafetyError):
            runner.plan(CASES, "full", "INC-006")

    def test_login_restricts_identity(self):
        def reply(req):
            if req.url.path == "/auth/token":
                return httpx.Response(200, json={"access_token": "test", "expires_in": 900})
            self.assertEqual(req.headers["authorization"], "Bearer test")
            return httpx.Response(200, json={"username": "bench_operator", "role": "operator",
                                             "allowed_namespaces": ["default"]})
        with patch.dict("os.environ", {"AIOPS_BENCH_PASSWORD": "test-pass-only"}), \
             httpx.Client(base_url="http://localhost", transport=httpx.MockTransport(reply)) as api:
            with self.assertRaises(SafetyError):
                runner.login(api)

    def test_usage_requires_every_turn(self):
        msg = AIMessage(content="x", usage_metadata={"input_tokens": 4, "output_tokens": 2, "total_tokens": 6})
        self.assertEqual(tool_metadata([msg, msg])["input_tokens"], 8)
        self.assertNotIn("input_tokens", tool_metadata([msg, AIMessage(content="x")]))

    def test_partial_timing_is_unknown(self):
        timed = AIMessage(content="x", response_metadata={"model_duration_ms": 20})
        counters = tool_metadata([timed, AIMessage(content="y")])
        self.assertNotIn("model_duration_ms", counters)
        self.assertNotIn("model_call_ms", counters)

    def test_answer_length_timing_and_mixed_rounds(self):
        row = self.simulate()
        row["metadata"].update(duration_ms=2100, model_duration_ms=1500, model_call_ms=[500, 1000])
        row["review"] = grade(SCORES, "none", "")
        long = dict(row, round=2, answer="word " * 101, review=grade(SCORES, "material", "unsupported"))
        legacy = dict(row, round=3, metadata={"duration_ms": 1000, "tool_call_count": 0, "tools_used": []})
        stats = summarize([row, long, legacy])
        self.assertEqual((stats["timed"], stats["avg_model_seconds"], stats["avg_other_seconds"]), (2, 1.5, .6))
        self.assertEqual((stats["mixed"], stats["consistent"], stats["triples"]), (1, 0, 1))
        self.assertEqual((stats["avg_words"], stats["brief"]), (35, 2))
        self.assertIsNone(summarize([legacy])["avg_model_seconds"])

    def test_scoring(self):
        self.assertTrue(grade(SCORES, "none", "")["passed"])
        self.assertFalse(grade(SCORES, "material", "invented")["passed"])
        for scores in [dict(SCORES, evidence=1, reasoning=2), dict(SCORES, root_cause=2, reasoning=2, uncertainty=1)]:
            self.assertFalse(grade(scores, "none", "insufficient")["passed"])
        with self.assertRaises(ValueError):
            grade(dict(SCORES, root_cause=5), "none", "")

    def simulate(self, *, reproduced=True, timeout=False, cleanup_error=None, status=200):
        path = self.root / "INC-001-run-1.json"
        api = Mock()
        api.get.return_value.raise_for_status.return_value.json.return_value = {"pod": {"uid": "new"}}
        api.post.return_value = httpx.Response(status, json={
            "investigation_id": str(uuid4()), "answer": "Exit 42", "status": "completed",
            "metadata": {"duration_ms": 50, "tools_used": ["get_pod_info"], "tool_call_count": 1}})
        if timeout:
            api.post.side_effect = httpx.ReadTimeout("timeout")
        self.api = api
        observed = {"run_id": "abc", "reproduced": reproduced, "pod": {"uid": "new"}}
        with patch.object(runtime, "activate", return_value={"run_id": "abc"}), \
             patch.object(runner, "verify", return_value=observed), \
             patch.object(runtime, "capture", return_value=Path("abc.json")), \
             patch.object(runtime, "cleanup", side_effect=cleanup_error,
                          return_value={"restoration_capture": "abc-restoration.json"}) as cleanup:
            try:
                runner.attempt(api, CASE, path, 1, float("inf"))
            finally:
                cleanup.assert_called_once_with(CASE, expected_run="abc")
                self.saved = json.loads(path.read_text())
        return self.saved

    def test_failed_setup_avoids_provider(self):
        self.assertEqual(self.simulate(reproduced=False)["status"], "setup_failed")
        self.api.post.assert_not_called()

    def test_timeout_and_provider_errors_count_as_failures(self):
        failed = self.simulate(timeout=True)
        self.assertEqual(failed["status"], "failed")
        self.api.post.assert_called_once()
        provider = self.simulate(status=502)
        self.assertEqual(provider["status"], "failed")
        answer = self.simulate()
        answer["review"] = grade(SCORES, "none", "")
        stats = summarize([failed, provider, answer, self.simulate(reproduced=False)])
        self.assertEqual((stats["core"], stats["passed"], stats["mean"]), (3, 1, 7))
        self.assertIsNone(stats["input_tokens"])

    def test_cleanup_error_stops(self):
        with self.assertRaises(SafetyError):
            self.simulate(cleanup_error=SafetyError("ownership"))
        self.assertEqual(self.saved["status"], "cleanup_failed")
        self.assertFalse(self.saved["restored"])

    def test_auth_error_stops_after_cleanup(self):
        with self.assertRaises(SafetyError):
            self.simulate(status=403)
        self.assertTrue(self.saved["restored"])

    def test_review_report_and_resume(self):
        record = self.simulate()
        folder = self.root / "campaigns" / "example"
        folder.mkdir(parents=True)
        captures = self.root / "captures"
        captures.mkdir()
        ids = {"run_id": "abc", "incident_id": CASE["id"]}
        write_json(captures / record["capture"], {**ids, "observation": {"reproduced": True},
                   "pods": {"api": {"resources": {}}}, "events": []})
        write_json(captures / record["restoration"], {**ids, "owned_resources_remaining": [],
                   "active_marker_remaining": False, "restored_at": "today"})
        with patch.object(runner, "kube_json", return_value={"serverVersion": {"gitVersion": "v1"}}):
            info = runner.metadata(CASES, runner.plan(CASES, "INC-001"), None)
        write_json(folder / "campaign.json", info)
        write_json(folder / "INC-001-run-1.json", record)
        self.assertIn("Provisional", report.report("example").read_text())
        with patch("builtins.input", side_effect=["4", "3", "2", "1", "none", ""]), patch("builtins.print"):
            report.review("example")
            target = report.review("example")
        self.assertIn("10 pass", target.read_text())
        self.assertIn("cost unavailable", target.read_text())
        self.assertIn("1/1 (100.0%)", target.read_text())

    def test_usage_cost_and_healthy_control(self):
        row = self.simulate()
        row["metadata"].update(input_tokens=1000, output_tokens=100)
        row["review"] = grade(SCORES, "none", "")
        control = dict(row, incident_id="INC-028", review={"control": "fault"})
        stats = summarize([row, row, row, control])
        self.assertEqual((stats["consistent"], stats["triples"], stats["core"]), (1, 1, 3))
        self.assertEqual((stats["false_positives"], stats["controls"]), (1, 1))
        self.assertEqual(stats["input_tokens"], 4000)
        self.assertEqual(stats["output_tokens"], 400)
        with patch.dict("os.environ", {"AIOPS_BENCH_INPUT_USD_PER_MILLION": "0.2",
                                      "AIOPS_BENCH_OUTPUT_USD_PER_MILLION": ""}):
            self.assertIsNone(runner.prices())

    def test_live_schedule_is_round_major_with_one_confirmation(self):
        confirm = Mock()
        calls = []
        with patch.object(runner, "preflight"), patch.object(runner, "namespace_state", return_value={"ready": True}), \
             patch.object(runner, "client"), patch.object(runner, "login"), patch.object(runner, "metadata", return_value={"model": "test"}), \
             patch.object(runner, "attempt", side_effect=lambda api, case, path, n, expires: calls.append((n, case["id"]))), \
             patch("builtins.print"):
            runner.run(CASES, "full", False, confirm)
        confirm.assert_called_once_with("run", "full")
        self.assertEqual(calls, [(n, key) for n in (1, 2, 3) for key in (*runner.CORE, runner.CONTROL)])

    def test_run_identity_change_refuses_deletion(self):
        with patch.object(runtime, "cluster_identity"), patch.object(runtime, "active", return_value={
                "incident_id": "INC-001", "run_id": "another"}), patch.object(runtime, "delete_exact") as delete:
            with self.assertRaises(SafetyError):
                runtime.cleanup(CASE, expected_run="original")
            delete.assert_not_called()

    def test_wrong_exit_and_stale_event_rejected(self):
        pod = {"metadata": {"uid": "current", "labels": {"aiops-benchmark.io/run-id": "abc"}},
               "spec": {"containers": [{}]}, "status": {"containerStatuses": [
                   {"state": {"waiting": {"reason": "CreateContainerConfigError"}},
                    "restartCount": 1, "lastState": {"terminated": {"exitCode": 1}}}]}}
        event = {"reason": "Failed", "message": 'secret "app-credentials" not found', "involvedObject": {"uid": "old"}}
        with patch.object(runtime, "active", return_value={"incident_id": CASE["id"], "run_id": "abc"}) as active, \
             patch.object(runtime, "_pod", return_value=pod), patch.object(runtime, "kube_json", return_value={"items":[event]}):
            self.assertFalse(runtime.observe(CASE)["reproduced"])
            active.return_value["incident_id"] = "INC-003"
            self.assertFalse(runtime.observe(CASES["INC-003"])["reproduced"])
            event["involvedObject"]["uid"] = "current"
            self.assertTrue(runtime.observe(CASES["INC-003"])["reproduced"])
