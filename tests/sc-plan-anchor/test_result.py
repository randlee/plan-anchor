"""Tests for the Result<T, E> helpers and how expected failures propagate through the scripts.

result.py is the shared discriminated union (Ok / Err, ToolError, err). The
scripts return Err for every expected failure; only their CLI boundary turns
an Err into a JSON envelope and an exit code. These tests pin both halves.
Standard library only.
"""
import contextlib
import dataclasses
import io
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
from jev_test_support import JevTestCase  # noqa: E402
from layout_support import SCRIPTS  # noqa: E402 - the scripts as installed for one tracker
sys.path.insert(0, str(SCRIPTS))
import anchor_runner_contract as rc  # noqa: E402
import anchor_tuning_contract as tc  # noqa: E402
import jev_judge as jj  # noqa: E402
import result  # noqa: E402
from result import Err, Ok, ToolError, err  # noqa: E402


class ResultHelperTests(JevTestCase):
    def test_ok_and_err_are_discriminated_by_the_ok_literal(self):
        self.assertIs(Ok(1).ok, True)
        self.assertIs(Err("x").ok, False)
        self.assertEqual(Ok(1).value, 1)
        self.assertEqual(Err("x").error, "x")
        self.assertNotIsInstance(Ok(1), Err)
        self.assertNotIsInstance(Err("x"), Ok)

    def test_variants_are_frozen_value_objects(self):
        self.assertEqual(Ok([1]), Ok([1]))
        self.assertNotEqual(Ok(1), Err(1))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            Ok(1).value = 2
        with self.assertRaises(TypeError):
            Ok(1, ok=False)  # the discriminant is not settable

    def test_tool_error_envelope_and_err_helper(self):
        made = err("CODE.X", "went wrong", "do this", {"k": 1})
        self.assertIsInstance(made, Err)
        self.assertEqual(made.error, ToolError("CODE.X", "went wrong", "do this", {"k": 1}))
        self.assertEqual(list(made.error.to_json().items()),
                         [("code", "CODE.X"), ("message", "went wrong"), ("recoverable", False), ("suggested_action", "do this")])
        self.assertIsNone(err("C", "m").error.to_json()["suggested_action"])

    def test_scripts_share_one_result_module(self):
        for module in (rc, tc, jj):
            self.assertIs(module.Ok, result.Ok)
            self.assertIs(module.Err, result.Err)


class ScriptErrValueTests(JevTestCase):
    """Expected failures come back as Err values, not exceptions."""

    def test_runner_contract(self):
        dup = rc.parse_single_fenced_json('```json\n{"a": 1, "a": 2}\n```', kind="request")
        self.assertEqual(dup.error, ToolError("ENVELOPE.DUPLICATE_KEY", "JSON object contains a duplicate key"))
        self.assertEqual(rc.validate_runtime([]).error.code, "ENVELOPE.RUNTIME")

    def test_tuning_contract(self):
        checked = tc.reject_forbidden({"x": [{"desired_verdict": 1}]})
        self.assertIsInstance(checked, Err)
        self.assertEqual(tc.render_error(checked.error), "VALIDATION.FORBIDDEN_FIELD: $.x[0].desired_verdict")
        self.assertIs(tc.reject_forbidden({"x": [1]}), tc.OK)

    def test_jev_judge(self):
        missing = jj.load_json("/nonexistent/x.json", "thing")
        self.assertEqual((missing.error.code, missing.error.message), ("INPUT.MISSING", "thing not found: '/nonexistent/x.json'"))
        self.assertEqual(jj.decidr_client.DECIDR_CATEGORY_CODES["auth"], "AUTH.CREDENTIALS")

    def test_shared_error_is_carried_as_a_value_and_can_be_raised(self):
        self.assertIs(jj.ClientError, jj.decidr_client.ClientError)
        self.assertTrue(issubclass(jj.ClientError, RuntimeError))
        e = jj.ClientError("C.X", "msg", retryable=True, action="act")
        self.assertEqual(str(e), "msg")
        self.assertEqual(jj.fail("C.X", "msg").error.to_json()["error"]["message"], "msg")


class JevPropagationTests(JevTestCase):
    """An Err from the transport travels up unchanged, with its attempt bookkeeping, and becomes one envelope in main."""

    def body(self):
        return {"model": "m", "questions": {}, "state": {"anchor": {"statement": "s"}}}

    def test_batch_error_identity_and_batch_level_errors_are_isolated(self):
        error = jj.ClientError("AUTH.CREDENTIALS", "Rust authentication message", action="Rust recovery", attempts=0,
                               data={"id": "decidr.no_provider_key", "category": "auth"})
        failed = {"ok": False, "error": error, "attempts": 0}
        with mock.patch.object(jj.decidr_client, "call_batch_results", return_value={"ok": True, "value": [failed]}):
            outcome = jj.send_cell_jobs(None, [self.body()])[0]
        self.assertIs(outcome.error, error)
        self.assertEqual(outcome.error.to_json(), {"success": False, "data": error.data, "error": {
            "code": "AUTH.CREDENTIALS", "message": "Rust authentication message", "recoverable": False,
            "suggested_action": "Rust recovery"}})
        with mock.patch.object(jj.decidr_client, "call_batch_results", return_value={"ok": False, "error": error}):
            outcomes = jj.send_cell_jobs(None, [self.body(), self.body()])
        self.assertEqual([outcome.error.code for outcome in outcomes], ["AUTH.CREDENTIALS", "AUTH.CREDENTIALS"])
        self.assertIsNot(outcomes[0].error, outcomes[1].error)

    def test_partial_run_wrapper_preserves_rust_text_and_action(self):
        for action in (None, "Rust recovery text"):
            with self.subTest(action=action):
                error = jj.ClientError("DECIDR.NETWORK", "Rust network failure", action=action)
                wrapped = jj.jev_failure("cells", [("ANC-001", error)], 2, {"run_id": "partial"}).error
                self.assertIn(error.message, wrapped.message)
                self.assertEqual(wrapped.action, action)
                self.assertEqual(wrapped.data["run_id"], "partial")

    def test_non_transient_batch_err_is_returned_with_attempts(self):
        refused = jj.ClientError("AUTH.CREDENTIALS", "Jev HTTP 401", status=401)
        refused.attempts = 1
        with mock.patch.object(jj.decidr_client, "call_batch_results", return_value={"ok": True, "value": [{"ok": False, "error": refused, "attempts": 1}]}) as called:
            out = jj.send_cell_jobs(None, [self.body()])[0]
        self.assertIs(out.error, refused)
        self.assertEqual(out.error.attempts, 1)
        self.assertEqual(called.call_count, 1)

    def test_cancel_before_auth_in_input_order_reports_auth(self):
        canceled = jj.ClientError(jj.CANCELED, "canceled", attempts=0)
        refused = jj.ClientError("AUTH.CREDENTIALS", "bad key", attempts=1)
        records = [{"ok": False, "error": canceled, "attempts": 0},
                   {"ok": False, "error": refused, "attempts": 1}]

        def cell(identifier):
            return (yield {"model": "m", "questions": {}, "state": {"id": identifier}}, None)

        with mock.patch.object(jj.decidr_client, "call_batch_results", return_value={"ok": True, "value": records}):
            outcomes = jj.send_rounds(None, [cell("first"), cell("second")])
        self.assertEqual([outcome.error.code for outcome in outcomes], ["AUTH.CREDENTIALS", "AUTH.CREDENTIALS"])

    def test_wheel_attempt_count_is_returned_without_consumer_retry(self):
        down = jj.ClientError("DECIDR.NETWORK", "down", retryable=True)
        down.attempts = 5
        with mock.patch.object(jj.decidr_client, "call_batch_results", return_value={"ok": True, "value": [{"ok": False, "error": down, "attempts": 5}]}) as called:
            out = jj.send_cell_jobs(None, [self.body()])[0]
        self.assertIs(out.error, down)
        self.assertEqual((called.call_count, out.error.attempts), (1, 5))

    def test_success_uses_observed_send_count_and_preserves_unknown(self):
        for sends in (5, None):
            record = {"ok": True, "value": {}, "model_answered": "m", "usage": {}, "attempts": sends, "session_id": "s"}
            with self.subTest(sends=sends), mock.patch.object(jj.decidr_client, "call_batch_results", return_value={"ok": True, "value": [record]}) as called:
                out = jj.send_cell_jobs(None, [self.body()])[0]
            self.assertIsInstance(out, Ok)
            self.assertEqual(out.value[1]["attempts"], sends)
            called.assert_called_once()

    def test_wheel_typed_response_error_is_returned_without_consumer_retry(self):
        error = jj.ClientError("DECIDR.RESPONSE_INVALID", "invalid typed response")
        with mock.patch.object(jj.decidr_client, "call_batch_results", return_value={"ok": True, "value": [{"ok": False, "error": error, "attempts": 1}]}) as called:
            out = jj.send_cell_jobs(None, [self.body()])[0]
        self.assertIs(out.error, error)
        called.assert_called_once()

    def run_main(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = jj.main(argv)
        return code, json.loads(buf.getvalue())

    def test_main_emits_an_err_as_the_envelope_and_exits_2(self):
        code, out = self.run_main(["validate", "--anchors", "/nonexistent/anchors.json"])
        self.assertEqual(code, 2)
        self.assertEqual(set(out), {"success", "data", "error"})
        self.assertEqual((out["success"], out["error"]["code"]), (False, "INPUT.MISSING"))

    def test_main_reports_an_unexpected_exception_as_script_internal(self):
        with mock.patch.object(jj, "load_record", side_effect=RuntimeError("boom")):
            code, out = self.run_main(["validate", "--anchors", "x"])
        self.assertEqual((code, out["error"]["code"], out["error"]["message"]), (2, "SCRIPT.INTERNAL", "RuntimeError: boom"))


if __name__ == "__main__":
    unittest.main()
