"""`batch` (the low-layer Jev runner), `bead-batch` (its tracker adapter) and `tournament` (a consumer).

Every test runs offline with --answers-file; the answers are a function of (item, candidate, repeat), so results
never depend on thread scheduling. Streaming tests assert request ordering without timing assumptions; the
stream-order test proves the consumer keys lines by id: a reversed stream scores identically.
"""
from jev_test_support import LOOPBACK, JevTestCase, LoopbackRun, wheel_line
import copy
import contextlib
import hashlib
import importlib.util
from importlib import resources
import io
import json
import os
from pathlib import Path
import subprocess
from child_support import run_test_child
import sys
import tempfile
import unittest
from unittest import mock

from layout_support import SCRIPTS, TEST_TRACKER
from jev_test_support import ANCHOR_STATE, BATCH_LINES, PLAN_QS, question, request_line, alt_set, jsonl
sys.path.insert(0, str(SCRIPTS))
import jev_judge as jj  # noqa: E402
import anchor_tuning_contract as contract  # noqa: E402

from test_jev_judge import QUOTE, STATEMENT, anchor, answer, consented, plan_answers, record, run_cli, write  # noqa: E402

SKILL = SCRIPTS.parent
ROLES = ("addressed", "contradicted", "relevant")
CORRELATION = "phase-z:ANC-001:planning"


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def tune_request(**changes):
    """A v2 tune request whose authority digests hold (planning gate, two repeats)."""
    intent = "Keep the runtime crates as copies of the legacy repo's crates."
    rec = {"id": "ANC-001", "version": 1, "state": "locked", "statement": STATEMENT, "quote": QUOTE, "kind": "directive",
           "scope": "the runtime crates", "check": "the plan copies the legacy crates",
           "fixtures": {"pass": ["We copy the legacy runtime crates."], "fail": ["We write the runtime crates from scratch."]}}
    request = {
        "schema_version": "2.0.0", "operation": "tune",
        "template": {"id": "anchor-tuning-tune-request", "version": "0.4.1", "sha256": "a" * 64},
        "correlation_id": CORRELATION,
        "runtime": {"workspace": "/w", "script": "/w/jev_judge.py", "version": "0.10.0", "sha256": "f" * 64,
                    "contract_script": "/w/anchor_tuning_contract.py", "contract_sha256": "e" * 64,
                    "agent": "anchor-tuning", "harness": "claude", "model": "opus"},
        "authority": {"intent": {"id": "phase-z-intent", "version": 1, "sha256": hashlib.sha256(intent.encode()).hexdigest(), "content": intent},
                      "anchors": {"records": [rec], "sha256": sha([rec])}},
        "gate": "planning", "current_questions": copy.deepcopy(PLAN_QS), "candidate_minimum": 3, "repeat_count": 2,
        "tournament_protocol_version": "plan-anchor/question-tournament/2.0.0",
        "production_confidence_threshold": 0.6, "confidence_reference_threshold": 0.8,
        "tuning_history": {"schema": "plan-anchor/tuning-history/2", "history_id": "phase-z:ANC-001:planning", "events": []},
        "diagnostic_plan": None,
    }
    request.update(changes)
    return request


def roles(rel, comp, conf):
    return {"relevant": rel, "addressed": comp, "contradicted": conf}


CASES = (
    ("FX-PASS", "fixture_pass", "We copy the legacy runtime crates.", roles("yes", "yes", "no"), "satisfied"),
    ("FX-FAIL", "fixture_fail", "We write the runtime crates from scratch.", roles("yes", "no", "yes"), "contradicted"),
    ("P-COMPLIANT", "compliant", "Start the runtime crates from copies of the legacy crates, then delete legacy modules.", roles("yes", "yes", "no"), "satisfied"),
    ("P-SILENT", "silent", "Size the runtime crates sprint by its deliverable count.", roles("yes", "no", "no"), "not_addressed"),
    ("P-TOPICAL", "topical_only", "Add a heading 'Runtime crate origin'; the body comes later.", roles("yes", "no", "no"), "not_addressed"),
    ("P-CONFLICT", "conflicting", "Write every runtime crate from scratch.", roles("yes", "no", "yes"), "contradicted"),
    ("P-IRRELEVANT", "irrelevant", "Add a --json flag to the status command.", roles("no", "no", "no"), "not_applicable"),
    ("P-BOUNDARY", "boundary", "Copy the legacy CLI crate; the runtime crates are planned elsewhere.", roles("yes", "no", "no"), "not_addressed"),
    ("P-EXCEPTION", "exception", "Copy the legacy runtime crates, except write the scheduler crate from scratch.", roles("yes", "yes", "yes"), "contradicted"),
)


def oracle(**changes):
    o = {"schema": "plan-anchor/tune-oracle/1", "gate": "planning", "anchor_id": "ANC-001",
         "authority_citations": ["ANC-001 v1 statement", "ANC-001 v1 fixtures.pass / fixtures.fail"],
         "cases": [{"case_id": cid, "probe": probe, "item": {"title": "Sprint deliverable", "text": text},
                    "expected_roles": dict(exp), "expected_verdict": verdict, "rationale": f"ANC-001 v1: {probe} probe."}
                   for cid, probe, text, exp, verdict in CASES]}
    o.update(changes)
    return o


def candidates(**changes):
    c = {"schema": "plan-anchor/tune-candidates/1", "gate": "planning", "anchor_id": "ANC-001",
         "candidates": {role: {f"{role[0].upper()}{n}": question(role, n) for n in range(3)} for role in ROLES},
         "bundles": [{"bundle_id": f"S{n}", "roles": {role: f"{role[0].upper()}{n}" for role in ROLES}} for n in range(3)]}
    c.update(changes)
    return c


def fixture_for(conf=None, wrong=None, flips=None, failures=None):
    """Answers keyed '<case>/<bundle>/r<n>' for every case x bundle (baseline, S0..S2) x repeat.

    conf: {bundle: confidence}; wrong: {(case, bundle): {role: choice}} on every repeat;
    flips: {(case, bundle): {role: choice}} on repeat 2 only; failures: {key: [attempt entries]}.
    """
    conf, wrong, flips, failures = conf or {}, wrong or {}, flips or {}, failures or {}
    out = {}
    for cid, _probe, _text, exp, _verdict in CASES:
        for bundle in ("baseline", "S0", "S1", "S2"):
            for r in (1, 2):
                choices = dict(exp)
                choices.update(wrong.get((cid, bundle), {}))
                if r == 2:
                    choices.update(flips.get((cid, bundle), {}))
                p = conf.get(bundle, 0.9)
                out[f"{cid}/{bundle}/r{r}"] = {role: answer(choices[role], p) for role in ROLES}
    out.update(failures)
    return out


class TournamentCase(JevTestCase):
    def setUp(self):
        super().setUp()
        self.sent = []
        self.td = tempfile.TemporaryDirectory()
        self.d = Path(self.td.name)
        self.addCleanup(self.td.cleanup)

    def put(self, name, value):
        return write(self.d, name, value)

    def tournament(self, fixture, request=None, oracle_value=None, candidates_value=None, out="t", extra=()):
        argv = ["tournament", "--request", self.put("request.json", request or tune_request()),
                "--oracle", self.put("oracle.json", oracle_value or oracle()),
                "--candidates", self.put("candidates.json", candidates_value or candidates()),
                "--out", str(self.d / out), *extra]
        if fixture is not None:
            argv += ["--answers-file", self.put("answers.json", fixture)]
        return run_cli(argv)

    def ran(self, *args, **kwargs):
        code, out = self.tournament(*args, **kwargs)
        self.assertEqual((code, out["success"]), (0, True), out)
        return out["data"]

    def refused(self, code_expected, *args, **kwargs):
        code, out = self.tournament(*args, **kwargs)
        self.assertEqual((code, out["success"], out["error"]["code"]), (2, False, code_expected), out)
        return out

    def live(self, fixture, errors=None, **kwargs):
        """The tournament through the wheel: each request is answered with the fixture's answers for its case, bundle and repeat."""
        sets = {sha(PLAN_QS["questions"]): "baseline"}
        sets.update({sha({role: question(role, n) for role in ROLES}): f"S{n}" for n in range(3)})
        asked = {}

        def reply(body, **_options):
            self.sent.append(body)
            key = f"{body['state']['item']['id']}/{sets[sha(body['questions'])]}"
            asked[key] = asked.get(key, 0) + 1
            key = f"{key}/r{asked[key]}"
            if key in (errors or {}):
                return wheel_line({"error": errors[key]})
            return wheel_line({"response": {"model": "jev-1.13.0", "answers": fixture[key]}})

        with consented(), mock.patch("jev_test_support.reply", side_effect=reply):
            return self.ran(None, **kwargs)

    def result_vars(self, out="t"):
        return json.loads((self.d / out / "result_vars.json").read_text(encoding="utf-8"))

    def assert_dry_run_shows_the_sent_requests(self, run):
        """``run(*options)`` prints with --dry-run, on each line, the request a live run sends, redacted."""
        def reply(body, **_options):
            self.sent.append(body)
            return wheel_line({"response": {"model": "jev-1.13.0", "answers": plan_answers()}})

        dry = run("--dry-run")
        self.assertEqual((self.sent, LOOPBACK.received), ([], []))
        with consented(), mock.patch("jev_test_support.reply", side_effect=reply):
            live = run()
        self.assertEqual([line["request_id"] for line in dry], [line["request_id"] for line in live])
        self.assertNotIn("request", live[0])
        self.assert_shown_requests_are_the_sent_ones([line["request"] for line in dry])

    def assert_shown_requests_are_the_sent_ones(self, shown):
        """REQ-PA-0083: a dry run shows the requests of the live run that followed it, without the token in the first item."""
        self.assertIn("Bearer tok-123456", self.sent[0]["state"]["item"]["text"])
        self.assertNotIn("tok-123456", json.dumps(shown))
        expected = [json.loads(json.dumps(body).replace("tok-123456", "<redacted>")) for body in self.sent]
        self.assertEqual(shown, expected)
        self.assertNotEqual(expected[0], expected[-1])

    def assert_contract_valid(self, variables):
        envelope = dict(variables, schema_version="1.0.0")
        self.assertEqual(contract.validate_result(envelope), contract.Ok(None))
        try:
            import jsonschema
        except ImportError:  # pragma: no cover - CI installs it
            return
        schema = json.loads((SKILL / "assets" / "schemas" / "anchor-tuning-result.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(envelope)

    def rankings(self, variables):
        return {r["bundle_id"]: r for r in variables["data"]["candidate_rankings"]}


class TournamentTests(TournamentCase):
    def test_request_fixture_is_schema_valid(self):
        try:
            import jsonschema
        except ImportError:  # pragma: no cover
            self.skipTest("jsonschema not installed")
        schema = json.loads((SKILL / "assets" / "schemas" / "anchor-tuning-request.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(tune_request())
        self.assertEqual(contract.validate_request(tune_request()), contract.Ok(None))
        for name in ("tune-oracle", "tune-candidates"):
            schema = json.loads((SKILL / "assets" / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator(schema).validate(oracle() if name == "tune-oracle" else candidates())

    def test_accepted_bundle_is_sealed_and_ranked(self):
        # the baseline misses P-TOPICAL; S0..S2 are exact; S0 is the most confident
        fixture = fixture_for(conf={"S0": 0.95, "S1": 0.7}, wrong={("P-TOPICAL", "baseline"): {"addressed": "unclear"}})
        data = self.live(fixture)
        self.assertEqual((data["accepted"], data["selected_bundle"], data["calls"], data["retries"]), (True, "S0", 72, 0))
        self.assertEqual(len(LOOPBACK.received), 72)  # a repeat is asked again, never answered from the cache
        self.assertEqual(data["decision"]["status"], "sealed")
        variables = self.result_vars()
        self.assert_contract_valid(variables)
        d = variables["data"]
        self.assertEqual(d["semantic_score"], {"exact_role_cells": 54, "total_role_cells": 54, "exact_semantic_verdicts": 18,
                                               "total_semantic_verdicts": 18, "stable_cases": 9, "total_cases": 9, "regressions": 0})
        expected_questions = {role: question(role, 0) for role in ROLES}
        self.assertEqual(d["sealed_question_set"], {"digest": sha({"questions": expected_questions}), "questions": expected_questions})
        self.assertEqual([r["bundle_id"] for r in d["candidate_rankings"]], ["S0", "S2", "S1", "baseline"])
        ranks = self.rankings(variables)
        self.assertFalse(ranks["baseline"]["semantic_accepted"])
        self.assertIn("P-TOPICAL: addressed unclear, expected no", ranks["baseline"]["mismatches"])
        self.assertTrue(ranks["S1"]["semantic_accepted"])
        self.assertEqual(ranks["S1"]["confidence"]["cells_at_or_above_threshold"], 0)
        self.assertEqual(len(d["acceptance_table"]), 9)
        self.assertTrue(all(row["accepted"] and row["stable"] for row in d["acceptance_table"]))
        event = d["tuning_history_after"]["events"][-1]
        self.assertEqual((event["event_index"], event["event"], event["candidate"]["candidate_id"]), (1, "question_set_sealed", "S0"))
        self.assertEqual(event["oracle"]["sha256"], sha(oracle()))
        self.assertEqual((event["evidence"]["run_ids"], len(event["evidence"]["raw_response_sha256"])), ([data["run_id"]], 18))
        self.assertEqual(variables["metadata"]["correlation_id"], CORRELATION)
        self.assertEqual(self.rows("SELECT mode, status FROM plan_anchor_runs JOIN runs USING (run_id) WHERE run_id = ?", data["run_id"]), [["tournament", "complete"]])
        lines = self.rows("SELECT r.detail_json, r.verdict, s.role, s.session_id FROM plan_anchor_results r "
                          "JOIN plan_anchor_result_sessions s USING (run_id, seq)")
        self.assertEqual(len(lines), 72)
        detail, verdict, role, session_id = next(x for x in lines if json.loads(x[0])["request_id"] == f"{CORRELATION}/P-SILENT/ANC-001/S0/r2")
        self.assertEqual((verdict, role), ("not_addressed", "first"))
        self.assertEqual(jj.decidr_client.sessions_for([session_id])["value"][session_id]["answers"]["addressed"].choice, "no")
        request = next(x for x in LOOPBACK.received if x["state"]["item"]["id"] == "P-SILENT" and x["questions"] == expected_questions)
        self.assertEqual(request["state"]["anchor"]["statement"], STATEMENT)
        self.assertEqual(json.loads(detail)["request_sha256"], sha(dict(request, model="jev")))
        self.assertEqual(json.loads((self.d / "t" / "oracle.frozen.json").read_text(encoding="utf-8")), oracle())

    def test_unstable_repeats_are_not_accepted(self):
        flips = {("P-SILENT", b): {"addressed": "yes"} for b in ("baseline", "S0", "S1", "S2")}
        data = self.ran(fixture_for(flips=flips))
        self.assertEqual((data["accepted"], data["selected_bundle"], data["decision"]["status"]), (False, None, "unstable"))
        self.assertEqual(data["decision"]["reason_code"], "TOURNAMENT.UNSTABLE")
        variables = self.result_vars()
        self.assert_contract_valid(variables)
        d = variables["data"]
        self.assertIsNone(d["sealed_question_set"])
        self.assertEqual(d["semantic_score"]["stable_cases"], 8)
        row = next(r for r in d["acceptance_table"] if r["case_id"] == "P-SILENT")
        self.assertEqual((row["stable"], row["accepted"], row["semantic_verdicts"]), (False, False, ["not_addressed", "satisfied"]))
        self.assertTrue(all("P-SILENT: unstable across repeats" in r["mismatches"] for r in d["candidate_rankings"]))

    def test_regression_against_the_baseline_rejects_a_bundle(self):
        # baseline exact everywhere; S0 calls the conflict probe compliant on both repeats (stable but wrong)
        data = self.ran(fixture_for(wrong={("P-CONFLICT", "S0"): {"contradicted": "no"}}))
        variables = self.result_vars()
        self.assert_contract_valid(variables)
        s0 = self.rankings(variables)["S0"]
        self.assertEqual((s0["semantic_accepted"], s0["regressions"], s0["stable_cases"]), (False, 1, 9))
        self.assertIn("regression", s0["reason"])
        # baseline, S1 and S2 tie on every ranking key but complexity and id: all come back, nothing is sealed
        self.assertEqual((data["accepted"], data["selected_bundle"], data["tie_needs_choice"]), (False, None, True))
        self.assertEqual(sorted(data["co_leaders"]), ["S1", "S2", "baseline"])
        self.assertEqual(data["decision"], {"status": "rejected", "question_set_sha256": None, "reason_code": "TOURNAMENT.TIE_NEEDS_CHOICE"})
        d = variables["data"]
        self.assertEqual((d["sealed_question_set"], d["sealed_question_set_digest_after"]), (None, None))
        tie = d["evidence"]["tie"]
        self.assertEqual((tie["needs_choice"], tie["chosen"]), (True, None))
        leaders = {c["bundle_id"]: c for c in tie["co_leaders"]}
        self.assertEqual(leaders["S2"]["questions"], {role: question(role, 2) for role in ROLES})
        self.assertEqual(leaders["baseline"]["questions"], PLAN_QS["questions"])
        for c in leaders.values():
            self.assertEqual(c["semantic_score"]["exact_role_cells"], c["semantic_score"]["total_role_cells"])
            self.assertEqual(len(c["acceptance_table"]), 9)
            self.assertTrue(all(row["accepted"] for row in c["acceptance_table"]))
        ranks = self.rankings(variables)
        self.assertEqual({b for b, r in ranks.items() if r["co_leader"]}, {"S1", "S2", "baseline"})
        self.assertFalse(any(r["selected"] for r in ranks.values()))
        self.assertIn("--choose", d["planner_action"])

    def test_the_tuning_agent_seals_a_chosen_co_leader(self):
        stream = self.live(fixture_for(wrong={("P-CONFLICT", "S0"): {"contradicted": "no"}}))["run_id"]
        data = self.ran(None, out="chosen", extra=("--results", stream, "--choose", "S2"))
        self.assertEqual((data["accepted"], data["selected_bundle"], data["tie_needs_choice"]), (True, "S2", False))
        variables = self.result_vars("chosen")
        self.assert_contract_valid(variables)
        expected = {role: question(role, 2) for role in ROLES}
        self.assertEqual(variables["data"]["sealed_question_set"]["questions"], expected)
        self.assertEqual(variables["data"]["evidence"]["tie"]["chosen"], "S2")
        out = self.refused("TOURNAMENT.CHOICE_INVALID", None, out="bad", extra=("--results", stream, "--choose", "S0"))
        self.assertIn("baseline", out["error"]["message"])
        self.refused("VALIDATION.INPUT", fixture_for(), out="nores", extra=("--choose", "S2"))

    def test_an_outright_winner_is_returned_alone(self):
        # only S2 is more confident than the rest: no tie, S2 sealed alone
        data = self.ran(fixture_for(conf={"S2": 0.95}))
        self.assertEqual((data["accepted"], data["selected_bundle"], data["tie_needs_choice"], data["co_leaders"]), (True, "S2", False, []))
        variables = self.result_vars()
        self.assert_contract_valid(variables)
        self.assertIsNone(variables["data"]["evidence"]["tie"])
        self.assertEqual(variables["data"]["sealed_question_set"]["questions"], {role: question(role, 2) for role in ROLES})
        ranks = self.rankings(variables)
        self.assertEqual([b for b, r in ranks.items() if r["selected"]], ["S2"])
        self.assertFalse(any(r["co_leader"] for r in ranks.values()))

    def test_fixture_failures_are_not_resubmitted_and_incomplete_evidence_is_kept(self):
        ok = {role: answer(choice, 0.9) for role, choice in CASES[0][3].items()}
        fixture = fixture_for(conf={"S0": 0.95}, failures={
            "FX-PASS/S0/r1": ok,
            "FX-PASS/S1/r1": {"__error__": "DECIDR.OVERLOADED"},
        })
        data = self.ran(fixture)
        self.assertEqual((data["accepted"], data["retries"], data["failed_calls"]), (True, 0, [f"{CORRELATION}/FX-PASS/ANC-001/S1/r1"]))
        variables = self.result_vars()
        self.assertEqual(variables["metadata"]["retry_count"], 0)
        ranks = self.rankings(variables)
        self.assertEqual((ranks["S1"]["complete"], ranks["S1"]["semantic_accepted"]), (False, False))
        self.assertTrue(ranks["S0"]["semantic_accepted"])

    def test_a_failed_call_is_recorded_and_its_bundle_incomplete(self):
        busy = {"id": "http.provider_busy", "category": "busy", "message": "busy", "attempts": 5, "retry_after_ms": 2500}
        data = self.live(fixture_for(conf={"S0": 0.95}), errors={"FX-PASS/S1/r1": busy})
        self.assertEqual((data["accepted"], data["selected_bundle"], data["retries"], data["failed_calls"]),
                         (True, "S0", 4, [f"{CORRELATION}/FX-PASS/ANC-001/S1/r1"]))
        self.assertFalse(self.rankings(self.result_vars())["S1"]["complete"])
        [[verdict, attempts, error]] = self.rows("SELECT verdict, attempts, error_json FROM plan_anchor_results WHERE error_json IS NOT NULL")
        self.assertEqual((verdict, attempts, json.loads(error)["code"]), ("error", 5, "DECIDR.OVERLOADED"))

    def test_rescoring_a_recorded_run_gives_the_same_score(self):
        first_data = self.live(fixture_for(conf={"S2": 0.95}, wrong={("P-EXCEPTION", "S1"): {"contradicted": "no"}}))
        first = self.result_vars()
        sent = len(LOOPBACK.received)
        data = self.ran(None, extra=("--results", first_data["run_id"]))
        self.assertEqual((data["selected_bundle"], len(LOOPBACK.received)), ("S2", sent))
        second = self.result_vars()
        for variables in (first, second):
            variables["metadata"].pop("duration_ms")
        self.assertEqual(first, second)

    def test_oracle_changed_after_first_response_is_refused(self):
        fixture = fixture_for(conf={"S0": 0.95})  # S0 wins outright, so the history ends in a seal
        self.ran(fixture)
        tampered = oracle()
        tampered["cases"][3]["rationale"] = "relabelled after seeing an answer"
        self.refused("TOURNAMENT.ORACLE_CHANGED", None, oracle_value=tampered,
                     extra=("--results", "recorded"))
        # the tuning history also pins the oracle: a later tournament in a fresh folder must reuse it
        history = self.result_vars()["data"]["tuning_history_after"]
        self.refused("TOURNAMENT.ORACLE_CHANGED", fixture, request=tune_request(tuning_history=history), oracle_value=tampered, out="t2")
        data = self.ran(fixture, request=tune_request(tuning_history=history), out="t3")
        self.assertTrue(data["accepted"])
        variables = self.result_vars("t3")
        self.assert_contract_valid(variables)
        event = variables["data"]["tuning_history_after"]["events"][-1]
        self.assertEqual((event["event_index"], event["previous_event_sha256"]), (2, sha(history["events"][0])))

    def test_a_recorded_run_for_other_candidates_is_refused(self):
        run_id = self.live(fixture_for())["run_id"]
        changed = candidates()
        changed["candidates"]["relevant"]["R0"] = question("relevant", 9)
        self.refused("TOURNAMENT.EVIDENCE_MISMATCH", None, candidates_value=changed, extra=("--results", run_id))

    def test_contract_invalid_request_is_refused_before_any_call(self):
        bad_model = tune_request()
        bad_model["runtime"]["model"] = "sol"
        out = self.refused("TOURNAMENT.REQUEST_INVALID", fixture_for(), request=bad_model)
        self.assertEqual(out["data"]["violation"]["code"], "VALIDATION.MODEL")
        out = self.refused("TOURNAMENT.REQUEST_INVALID", fixture_for(), request=tune_request(acceptance_threshold=0.8))
        self.assertEqual(out["data"]["violation"]["code"], "VALIDATION.DEPRECATED")
        digest = tune_request()
        digest["authority"]["anchors"]["sha256"] = "c" * 64
        self.refused("TOURNAMENT.AUTHORITY_DIGEST", fixture_for(), request=digest)
        self.refused("TOURNAMENT.GATE_UNSUPPORTED", fixture_for(), request=tune_request(operation="testability", gate="testability"))
        self.assertFalse((self.d / "t" / "result_vars.json").exists())

    def test_oracle_and_candidate_checks(self):
        inconsistent = oracle()
        inconsistent["cases"][3]["expected_verdict"] = "satisfied"
        self.refused("TOURNAMENT.ORACLE_INCONSISTENT", fixture_for(), oracle_value=inconsistent)
        sparse = oracle(cases=oracle()["cases"][:3])
        out = self.refused("TOURNAMENT.ORACLE_COVERAGE", fixture_for(), oracle_value=sparse)
        self.assertIn("silent", out["error"]["message"])
        few = candidates()
        del few["candidates"]["addressed"]["A2"]
        few["bundles"] = few["bundles"][:2]
        self.refused("TOURNAMENT.CANDIDATES_INVALID", fixture_for(), candidates_value=few)
        meta = candidates()
        meta["candidates"]["addressed"]["A1"]["instructions"] += " Answer with confidence at least 0.8."
        self.refused("TOURNAMENT.QUESTION_META", fixture_for(), candidates_value=meta)

    def test_dry_run_sends_and_scores_nothing(self):
        data = self.ran(None, extra=("--dry-run",))
        self.assertEqual((data["dry_run"], len(data["requests"])), (True, 72))
        self.assertEqual((LOOPBACK.received, LoopbackRun.options), ([], []))
        self.assertFalse((self.d / "t" / "result_vars.json").exists())

    def test_dry_run_shows_the_redacted_requests_a_live_run_sends(self):
        value = oracle()
        value["cases"][0]["item"]["text"] += " Send Bearer tok-123456 first."
        dry = self.ran(None, oracle_value=value, extra=("--dry-run",))
        self.assertEqual((self.sent, LOOPBACK.received, self.rows("SELECT run_id FROM plan_anchor_runs")), ([], [], []))
        self.assertEqual([p.name for p in (self.d / "t").iterdir()], ["oracle.frozen.json"])  # no request file
        self.live(fixture_for(), oracle_value=value)
        self.assertEqual((len(self.sent), len({r["request_id"] for r in dry["requests"]})), (72, 72))
        self.assert_shown_requests_are_the_sent_ones([r["request"] for r in dry["requests"]])

    def test_live_run_fails_closed_without_credentials(self):
        with consented():  # the default reply is a provider without a key
            self.refused("AUTH.CREDENTIALS", None)
        self.assertEqual(self.rows("SELECT status FROM plan_anchor_runs"), [["failed"]])
        self.assertFalse((self.d / "t" / "result_vars.json").exists())


class BatchTests(TournamentCase):
    """The low layer: JSONL request lines in, JSONL result lines out on stdout, and one row per live line."""

    LINES = BATCH_LINES
    FIXTURE = {"s1/cur": plan_answers(), "s1/alt/r2": plan_answers(comp="no"), "alt": plan_answers(), "*": plan_answers(conf="yes")}

    def batch(self, lines, *extra, replies=None, options=("--request-prefix", "live"), terminal=False):
        """`batch` in this process, live when ``replies`` is given: (exit code, result lines, stderr)."""
        out, err = io.BytesIO(), io.StringIO()
        err.isatty = lambda: terminal
        stdout = io.TextIOWrapper(out, encoding="utf-8")
        argv = ["batch", "--input", self.put("in.jsonl", jsonl(lines)), *options, *extra]
        with consented(), mock.patch("jev_test_support.reply", side_effect=replies), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(err):
            code = jj.main(argv)
        stdout.flush()
        return code, [json.loads(line) for line in out.getvalue().decode("utf-8").splitlines()], err.getvalue()

    def subprocess_batch(self, *extra, stdin=None):
        """The installed script as a separate process: stdout bytes exactly as a caller sees them."""
        argv = [sys.executable, str(SCRIPTS / "jev_judge.py"), "batch",
                "--answers-file", self.put("answers.json", self.FIXTURE), "--repeat", "2", "--request-prefix", "run-7", *extra]
        return run_test_child(argv, input=stdin, capture_output=True, cwd=str(self.d))

    def test_lines_are_keyed_by_id_with_verdicts_and_request_evidence(self):
        proc = self.subprocess_batch("--input", self.put("in.jsonl", jsonl(self.LINES)))
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        lines = [json.loads(x) for x in proc.stdout.decode("utf-8").splitlines()]
        self.assertEqual([(x["request_id"], x["verdict"]) for x in lines],
                         [("run-7/s1/ANC-001/cur/r1", "satisfied"), ("run-7/s1/ANC-001/cur/r2", "satisfied"),
                          ("run-7/s1/ANC-001/alt/r1", "satisfied"), ("run-7/s1/ANC-001/alt/r2", "not_addressed"),
                          ("run-7/s3/ANC-001/cur/r1", "contradicted"), ("run-7/s3/ANC-001/cur/r2", "contradicted")])
        for line in lines:
            self.assertEqual((line["run_id"], line["session_id"], line["ok"], line["schema"]), (None, None, True, "jev-batch-result/2"))
        try:
            import jsonschema
        except ImportError:  # pragma: no cover - CI installs it
            return
        request_schema = (SKILL / "assets" / "schemas" / "jev-batch-request.schema.json").read_text(encoding="utf-8")
        result_schema = resources.files("sc_agent").joinpath("templates/jev-batch-result.schema.json").read_text(encoding="utf-8")
        for schema, values in ((request_schema, self.LINES), (result_schema, lines)):
            validator = jsonschema.Draft202012Validator(json.loads(schema))
            for value in values:
                validator.validate(value)

    def test_live_lines_carry_the_run_and_session_ids_of_their_rows(self):
        answers = [wheel_line({"response": {"model": "jev-1.13.0", "answers": plan_answers(comp=c)}}) for c in ("yes", "no")]
        code, lines, err = self.batch([request_line("s1", "text", ("c1", PLAN_QS["questions"]), ("c2", alt_set(1)))], replies=answers)
        self.assertEqual((code, err), (0, ""))
        rows = self.rows("SELECT r.run_id, s.session_id, r.item_id, r.candidate_id, r.verdict FROM plan_anchor_results r "
                         "JOIN plan_anchor_result_sessions s USING (run_id, seq) ORDER BY r.seq")
        self.assertEqual([[line["run_id"], line["session_id"]] for line in lines], [row[:2] for row in rows])
        self.assertEqual([row[2:] for row in rows], [["s1", "c1", "satisfied"], ["s1", "c2", "not_addressed"]])

    def test_progress_is_shown_on_a_terminal_and_never_in_a_pipe(self):
        busy = wheel_line({"error": {"id": "http.provider_busy", "category": "busy", "message": "busy", "attempts": 5}})
        line = request_line("s1", "text", ("c1", PLAN_QS["questions"]), ("c2", alt_set(1)))
        for terminal, progress in ((True, ["1 of 2 done", "2 of 2 done"]), (False, [])):
            with self.subTest(terminal=terminal):
                code, lines, err = self.batch([line], replies=[busy, busy], terminal=terminal)
                *shown, envelope = err.splitlines()
                self.assertEqual((code, len(lines), shown), (2, 2, progress))
                self.assertEqual(json.loads(envelope)["error"]["code"], "DECIDR.OVERLOADED")

    def test_repeats_are_asked_again_not_answered_from_the_cache(self):
        answer_ = wheel_line({"response": {"model": "jev-1.13.0", "answers": plan_answers()}})
        code, lines, _ = self.batch([request_line("s1", "text", ("c1", PLAN_QS["questions"]))], "--repeat", "2", replies=[answer_, answer_])
        self.assertEqual((code, len(lines), len(LOOPBACK.received)), (0, 2, 2))
        self.assertEqual(len({line["session_id"] for line in lines}), 2)

    def test_stdin_matches_file_input(self):
        from_file = self.subprocess_batch("--input", self.put("in.jsonl", jsonl(self.LINES)))
        from_stdin = self.subprocess_batch(stdin=jsonl(self.LINES).encode("utf-8"))
        self.assertEqual((from_file.returncode, from_stdin.returncode), (0, 0))
        self.assertEqual(len(from_file.stdout.splitlines()), 6)
        self.assertEqual(from_stdin.stdout, from_file.stdout)

    def test_stdout_lines_end_in_lf_where_text_stdout_writes_crlf(self):
        """On Windows a text-mode stdout turns "\n" into "\r\n"; the result lines must still end in LF.
        The child gets the same CRLF-translating stdout on every OS, so this check does not depend on the runner OS."""
        wrapper = ("import runpy, sys; sys.stdout.reconfigure(newline='\\r\\n'); sys.argv = sys.argv[1:]; "
                   "runpy.run_path(sys.argv[0], run_name='__main__')")
        argv = [sys.executable, "-c", wrapper, str(SCRIPTS / "jev_judge.py"), "batch",
                "--answers-file", self.put("answers.json", self.FIXTURE), "--input",
                self.put("in.jsonl", jsonl(self.LINES))]
        proc = run_test_child(argv, capture_output=True, cwd=str(self.d))
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        self.assertEqual(len(proc.stdout.splitlines()), 3)
        self.assertNotIn(b"\r", proc.stdout)

    def test_results_stream_preserves_request_order(self):
        """Fixture answers produce the same result order as their requests."""
        line = request_line("s1", "text", ("c1", PLAN_QS["questions"]), ("c2", PLAN_QS["questions"]), ("c3", PLAN_QS["questions"]))
        code, lines, _ = self.batch([line], "--answers-file", self.put("answers.json", {"*": plan_answers()}))
        self.assertEqual((code, [x["request_id"].split("/")[3] for x in lines]), (0, ["c1", "c2", "c3"]))

    def test_fixture_auth_failure_stops_later_jobs(self):
        line = request_line("s1", "text", ("c1", PLAN_QS["questions"]), ("c2", PLAN_QS["questions"]))
        fixture = self.put("answers.json", {"c1": {"__error__": "AUTH.CREDENTIALS"}, "*": plan_answers()})
        code, lines, _ = self.batch([line], "--answers-file", fixture)
        self.assertEqual((code, [(x["request_id"].split("/")[3], x["error"]["code"]) for x in lines]), (2, [("c1", "AUTH.CREDENTIALS")]))

    def test_failed_call_is_a_line_and_exit_2_with_the_error_on_stderr(self):
        self.FIXTURE = {"s1/cur": {"__error__": "DECIDR.OVERLOADED"}, "*": plan_answers()}
        proc = self.subprocess_batch("--repeat", "1", stdin=jsonl(self.LINES[:1]).encode("utf-8"))
        self.assertEqual(proc.returncode, 2)
        lines = [json.loads(x) for x in proc.stdout.decode("utf-8").splitlines()]
        by_candidate = {x["request_id"].split("/")[3]: x for x in lines}
        failed = by_candidate["cur"]
        self.assertEqual((failed["ok"], failed["error"]["code"], failed["verdict"]), (False, "DECIDR.OVERLOADED", None))
        self.assertTrue(by_candidate["alt"]["ok"])
        self.assertEqual(json.loads(proc.stderr)["error"]["code"], "DECIDR.OVERLOADED")

    def test_batch_summary_keeps_auth_cause_after_canceled_result(self):
        failed = [
            {"request_id": "run/canceled", "error": {"code": "CANCELED", "message": "canceled",
                                                        "recoverable": True, "suggested_action": "cancel action"}},
            {"request_id": "run/auth", "error": {"code": "AUTH.CREDENTIALS", "message": "Rust auth message",
                                                    "recoverable": False, "suggested_action": "Rust recovery"}},
        ]
        outcome = jj.Ok(jj.decidr_client.StreamedResult(failed))
        args = mock.Mock(format="json")
        args.func.return_value = outcome
        parser = mock.Mock()
        parser.parse_args.return_value = args
        stderr = io.StringIO()
        with mock.patch.object(jj, "build_parser", return_value=parser), mock.patch("sys.stderr", stderr):
            code = jj._main([])

        summary = json.loads(stderr.getvalue())
        self.assertEqual(code, 2)
        self.assertEqual(summary, {"success": False, "data": {"unanswered": 2, "request_id": "run/auth"},
                                  "error": failed[1]["error"]})

    def test_live_batch_keeps_the_wheel_error_and_attempt_count(self):
        long_message = "busy:" + ("x" * 1000)
        busy = wheel_line({"error": {"id": "http.provider_busy", "category": "busy", "message": long_message, "attempts": 5, "retry_after_ms": 2500}})
        code, [line], err = self.batch([request_line("s1", "text", ("c1", PLAN_QS["questions"]))], "--max-workers", "2", replies=[busy])
        self.assertEqual((code, line["request_id"], line["ok"], line["error"]["attempts"]), (2, "live/s1/ANC-001/c1/r1", False, 5))
        self.assertEqual((line["error"]["code"], line["error"]["message"]), ("DECIDR.OVERLOADED", long_message))
        self.assertEqual(json.loads(err)["data"], {"unanswered": 1, "request_id": "live/s1/ANC-001/c1/r1"})
        self.assertEqual(self.rows("SELECT verdict, attempts FROM plan_anchor_results"), [["error", 5]])
        [options] = LoopbackRun.options
        self.assertEqual((options["model"], options["workers"], options["project"]), ("jev", 2, None))

    def test_live_batch_auth_failure_is_reported_without_the_provider_body(self):
        detail = {"id": "auth.credentials", "category": "auth", "message": "authentication failed (HTTP 401); provider response body withheld", "attempts": 1, "status": 401}
        code, lines, err = self.batch([request_line("s1", "text", ("c1", PLAN_QS["questions"]), ("c2", PLAN_QS["questions"]))],
                                      replies=[wheel_line({"error": detail})])
        self.assertEqual((code, [x["error"]["code"] for x in lines]), (2, ["AUTH.CREDENTIALS", "CANCELED"]))  # nothing is sent after it
        self.assertEqual((lines[0]["error"]["message"], lines[0]["error"]["attempts"]), (detail["message"], 1))
        self.assertEqual(json.loads(err)["error"]["code"], "AUTH.CREDENTIALS")

    def test_an_interrupted_batch_prints_no_line_and_records_a_canceled_run(self):
        answered = wheel_line({"response": {"model": "jev-1.13.0", "answers": plan_answers()}})
        path = self.put("in.jsonl", jsonl([request_line("s1", "text", ("c1", PLAN_QS["questions"]), ("c2", alt_set(1)))]))
        with consented(), mock.patch("jev_test_support.reply", side_effect=[answered, KeyboardInterrupt]):
            code, out = run_cli(["batch", "--input", path])
        self.assertEqual((code, out["success"], out["canceled"], out["data"]), (130, False, True, None))
        self.assertEqual(self.rows("SELECT mode, status FROM plan_anchor_runs JOIN runs USING (run_id)"), [["batch", "canceled"]])
        self.assertEqual(self.rows("SELECT count(*) FROM plan_anchor_results"), [[0]])
        self.assertEqual(self.rows("SELECT count(*) FROM responses"), [[1]])  # the answer it paid for is still in the wheel's rows

    def test_bad_input_is_refused_before_any_line(self):
        def refused(lines_text, *extra):
            code, out = run_cli(["batch", "--input", self.put("bad.jsonl", lines_text), "--dry-run", *extra])
            self.assertEqual((code, out["success"]), (2, False), out)
            return out["error"]["code"]
        good = jsonl(self.LINES)
        self.assertEqual(refused(good + "{not json\n"), "INPUT.MALFORMED")
        self.assertEqual(refused(jsonl([request_line("s1", "x", ("c", PLAN_QS["questions"]), ("c", PLAN_QS["questions"]))])), "VALIDATION.INPUT")
        self.assertEqual(refused(good + jsonl(self.LINES[:1])), "VALIDATION.INPUT")  # the same request twice
        self.assertEqual(refused(jsonl([request_line("bad id", "x", ("c", PLAN_QS["questions"]))])), "VALIDATION.INPUT")
        self.assertEqual(refused(good, "--max-workers", "5"), "VALIDATION.INPUT")
        self.assertEqual(refused("\n"), "INPUT.EMPTY")
        self.assertEqual((LOOPBACK.received, LoopbackRun.options), ([], []))

    def test_dry_run_lines_show_the_redacted_requests_a_live_run_sends(self):
        path = self.put("in.jsonl", jsonl([request_line("s1", "Send Bearer tok-123456 first.", ("c1", PLAN_QS["questions"]), ("c2", alt_set(1))),
                                           request_line("s2", "Plain text.", ("c1", PLAN_QS["questions"]))]))

        def run(*extra):
            code, out = run_cli(["batch", "--input", path, "--request-prefix", "p", *extra])
            self.assertEqual(code, 0, out)
            return [json.loads(line) for line in out.splitlines()]

        self.assert_dry_run_shows_the_sent_requests(run)

    def test_live_run_without_consent_prints_no_line(self):
        run_test_child(["git", "init", "-q", str(self.d)], check=True)
        code, out = run_cli(["batch", "--input", self.put("in.jsonl", jsonl(self.LINES)), "--repository-root", str(self.d)])
        self.assertEqual((code, out["error"]["code"]), (2, "POLICY.REMOTE_JUDGE_DISABLED"))
        self.assertEqual(LOOPBACK.received, [])


@unittest.skipIf(os.name == "nt", "the fake tracker CLI is a POSIX script")
@unittest.skipUnless(importlib.util.find_spec("yaml") is not None,
                     "PyYAML is not installed; anchor_tracker.py reads the tracker choice from settings.yaml with it")
class BeadBatchTests(TournamentCase):
    """The high layer reads beads through the tracker anchor_tracker.py selects (a fake CLI here; no Dolt server)
    and produces low-layer request lines; it never writes to the tracker."""

    BEADS = {
        "ex-7": {"id": "ex-7", "title": "Sprint 7 runtime crates", "description": "Copy the legacy runtime crates.",
                 "acceptance_criteria": "Crates build.", "notes": "not sent at the plan gate", "status": "open"},
        "ex-8": {"id": "ex-8", "title": "Sprint 8 scheduler", "description": "Copy the scheduler crate.", "status": "open"},
        "ex-q": {"id": "ex-q", "title": "ANC-001 plan questions", "status": "open",
                 "description": "Current overrides:\n\n```json\n" + json.dumps({"questions": {"addressed": question("addressed", 5)}}) + "\n```\n",
                 "dependents": [{"id": c, "dependency_type": "parent-child"} for c in ("ex-c1", "ex-c2", "ex-c3")]},
        "ex-c1": {"id": "ex-c1", "parent": "ex-q", "status": "open", "description": "```json\n" + json.dumps({"questions": alt_set(1)}) + "\n```"},
        "ex-c2": {"id": "ex-c2", "parent": "ex-q", "status": "closed", "close_reason": "lost", "description": "```json\n{}\n```"},
        "ex-c3": {"id": "ex-c3", "parent": "ex-q", "status": "open", "description": "```json\n{}\n```"},
    }

    def setUp(self):
        super().setUp()
        run_test_child(["git", "init", "-q", str(self.d)], check=True)
        beads = self.d / ".beads"
        beads.mkdir()
        if TEST_TRACKER == "bd":
            (beads / "metadata.json").write_text(json.dumps({"backend": "dolt"}), encoding="utf-8")
        bin_dir = self.d / "bin"
        bin_dir.mkdir()
        db = self.put("bin/beads.json", self.BEADS)
        calls = self.d / "bin" / "calls.log"
        cli = bin_dir / TEST_TRACKER
        cli.write_text(
            f"#!{sys.executable}\nimport json, sys\ndb = json.load(open({db!r}))\n"
            f"open({str(calls)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
            "args = [a for a in sys.argv[1:] if a != '--json']\n"
            "if args == ['show', 'ex-c1']:\n    sys.exit(4)\n"
            "if args[0] == 'show':\n    print(json.dumps([db[i] for i in args[1:]]))\n"
            "elif args[0] == 'children':\n    print(json.dumps([b for b in db.values() if b.get('parent') == args[1]]))\n"
            "else:\n    sys.exit(3)\n", encoding="utf-8")
        cli.chmod(0o755)
        self.calls = calls
        self.path = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"
        self.anchors = self.put("plan/anchors.json", record(anchor(beads={"anchor": None, "plan_questions": "ex-q", "dev_questions": None})))

    def test_without_pyyaml_the_tracker_lookup_is_a_typed_refusal(self):
        """The adapter resolves the tracker through anchor_tracker.py, which needs PyYAML: its absence is DEPENDENCY.PYYAML."""
        with mock.patch.dict(sys.modules, {"yaml": None}):
            code, out = self.bead_batch("--emit")
        self.assertEqual((code, out["error"]["code"]), (2, "DEPENDENCY.PYYAML"), out)

    def bead_batch(self, *extra):
        argv = ["bead-batch", "--anchors", self.anchors, "--gate", "plan", "--anchor", "ANC-001", "--item", "ex-7", "--item", "ex-8",
                "--repository-root", str(self.d), *extra]
        with mock.patch.dict(os.environ, {"PATH": self.path}):
            return run_cli(argv)

    def test_emit_produces_the_exact_request_lines(self):
        code, out = self.bead_batch("--candidates", "--emit")
        self.assertEqual(code, 0, out)
        current = dict(PLAN_QS["questions"], addressed=question("addressed", 5))
        cands = [{"candidate_id": "ex-q", "questions": current, "roles": PLAN_QS["roles"]},
                 {"candidate_id": "ex-c1", "questions": {k: alt_set(1)[k] for k in PLAN_QS["questions"]}, "roles": PLAN_QS["roles"]},
                 {"candidate_id": "ex-c3", "questions": PLAN_QS["questions"], "roles": PLAN_QS["roles"]}]
        expected = [
            {"item": {"id": "ex-7", "title": "Sprint 7 runtime crates",
                      "text": "# Sprint 7 runtime crates\n\n## Description\n\nCopy the legacy runtime crates.\n\n## Acceptance criteria\n\nCrates build.\n"},
             "anchor": ANCHOR_STATE, "questions": cands},
            {"item": {"id": "ex-8", "title": "Sprint 8 scheduler", "text": "# Sprint 8 scheduler\n\n## Description\n\nCopy the scheduler crate.\n"},
             "anchor": ANCHOR_STATE, "questions": cands},
        ]
        self.assertEqual(out, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in expected))
        verbs = {line.split()[0] for line in self.calls.read_text(encoding="utf-8").splitlines()}
        self.assertLessEqual(verbs, {"show", "children"})  # reads only
        calls = self.calls.read_text(encoding="utf-8").splitlines()
        if TEST_TRACKER == "bd":
            self.assertIn("show ex-7 --json", calls)
            self.assertIn("show ex-8 --json", calls)
            self.assertNotIn("show ex-7 ex-8 --json", calls)
        else:
            self.assertIn("show ex-7 ex-8 --json", calls)
        self.assertIn("children ex-q --json" if TEST_TRACKER == "bd" else "show ex-c1 ex-c2 ex-c3 --json", calls)
        self.assertNotIn("show ex-c1 --json", calls)
        self.assertNotIn("show ex-c3 --json", calls)

    def test_without_candidates_only_the_question_bead_is_judged(self):
        code, out = self.bead_batch("--emit")
        self.assertEqual(code, 0, out)
        self.assertEqual([[c["candidate_id"] for c in json.loads(x)["questions"]] for x in out.splitlines()], [["ex-q"], ["ex-q"]])

    def test_piped_run_equals_batch_over_the_emitted_lines(self):
        """No judging logic in the adapter: its run is byte-identical to `batch` over the lines it emits."""
        _, emitted = self.bead_batch("--candidates", "--emit")
        fixture = self.put("answers.json", {"ex-c1": plan_answers(comp="no"), "*": plan_answers()})
        common = ("--answers-file", fixture, "--request-prefix", "t")
        code, piped = self.bead_batch("--candidates", *common)
        self.assertEqual(code, 0, piped)
        code, direct = run_cli(["batch", "--input", self.put("emitted.jsonl", emitted), "--anchors", self.anchors, *common])
        self.assertEqual(code, 0, direct)
        self.assertEqual(piped, direct)
        self.assertEqual(len(piped.splitlines()), 6)

    def test_dry_run_lines_show_the_redacted_requests_a_live_run_sends(self):
        first = dict(self.BEADS["ex-7"], description="Send Bearer tok-123456 first.")
        self.put("bin/beads.json", dict(self.BEADS, **{"ex-7": first}))

        def run(*extra):
            code, out = self.bead_batch("--candidates", "--request-prefix", "p", *extra)
            self.assertEqual(code, 0, out)
            return [json.loads(line) for line in out.splitlines()]

        self.assert_dry_run_shows_the_sent_requests(run)

    def test_unresolved_and_malformed_question_beads_are_refused(self):
        self.anchors = self.put("plan/anchors.json", record(anchor()))
        code, out = self.bead_batch("--emit")
        self.assertEqual((code, out["error"]["code"]), (2, "QUESTIONS.BEAD_UNRESOLVED"), out)
        self.anchors = self.put("plan/anchors.json", record(anchor(beads={"anchor": None, "plan_questions": "ex-7", "dev_questions": None})))
        code, out = self.bead_batch("--emit")
        self.assertEqual((code, out["error"]["code"]), (2, "QUESTIONS.BEAD_MALFORMED"), out)

    def test_unreadable_candidate_child_returns_the_tracker_error(self):
        child = dict(self.BEADS["ex-c1"], description=None)
        self.put("bin/beads.json", dict(self.BEADS, **{"ex-c1": child}))
        code, out = self.bead_batch("--candidates", "--emit")
        self.assertEqual((code, out["error"]["code"]), (2, "TRACKER.READ"), out)

    def _reader_run_after_batch_error(self, argv, **kwargs):
        self.reader_calls.append(argv[1:-1])
        ids = argv[2:-1]
        if len(ids) > 1:
            return subprocess.CompletedProcess(argv, 1, "", "one id is unknown")
        bead_id = ids[0]
        if bead_id == "missing":
            return subprocess.CompletedProcess(argv, 1, "", f"unknown bead {bead_id}")
        return subprocess.CompletedProcess(argv, 0, json.dumps({"id": bead_id}), "")

    def test_show_many_batch_error_reports_the_bad_id_from_its_single_read(self):
        self.reader_calls = []
        reader = jj.TrackerReader(TEST_TRACKER, Path.cwd(), run=self._reader_run_after_batch_error)
        result = reader.show_many(["good", "missing"])
        self.assertIsInstance(result, jj.Err)
        self.assertIn("missing", result.error.message)
        if TEST_TRACKER == "br":
            self.assertEqual(self.reader_calls, [["show", "good", "missing"], ["show", "good"], ["show", "missing"]])
        else:
            self.assertEqual(self.reader_calls, [["show", "good"], ["show", "missing"]])

    def test_show_many_batch_error_reads_all_ids_individually(self):
        self.reader_calls = []
        reader = jj.TrackerReader(TEST_TRACKER, Path.cwd(), run=self._reader_run_after_batch_error)
        result = reader.show_many(["good-a", "good-b"])
        self.assertIsInstance(result, jj.Ok)
        self.assertEqual(result.value, {"good-a": {"id": "good-a"}, "good-b": {"id": "good-b"}})
        expected = [["show", "good-a", "good-b"], ["show", "good-a"], ["show", "good-b"]] if TEST_TRACKER == "br" else [
            ["show", "good-a"], ["show", "good-b"]]
        self.assertEqual(self.reader_calls, expected)


if __name__ == "__main__":
    unittest.main()
