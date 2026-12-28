"""plan-anchor's own tables: what a live command records, and what report and coverage read back."""
import contextlib
import json
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from jev_inputs import BATCH_LINES, jsonl, record, wheel_line, write
from jev_test_support import LOOPBACK, JevTestCase, LoopbackRun, jj, run_cli
from test_jev_judge import Judged, Transport, anchor, answer, consented, make_run, plan_answers
from test_triage_defaults import triage_answers

store = jj.anchor_store
NEAR = {"model": "jev-1.13.0", "answers": plan_answers(comp="no", comp_p=0.62)}  # near the threshold: asked once more


class AnchorStoreTests(JevTestCase):
    def test_one_verdict_records_every_request_it_used_with_its_role(self):
        with tempfile.TemporaryDirectory() as d:
            j = Judged(d, Transport(NEAR, NEAR, triage_answers()))
        self.assertEqual((j.code, j.result["verdict"], j.result["attempts"]), (0, "not_addressed", 2), j.out)
        used = self.rows("SELECT run_id, seq, ordinal, role, session_id FROM result_sessions ORDER BY ordinal")
        self.assertEqual([row[:4] for row in used], [[j.run["run_id"], 0, n, role] for n, role in enumerate(("first", "confirm", "triage"))])
        self.assertEqual(len({row[4] for row in used}), 3)
        self.assertEqual(self.rows("SELECT count(*) FROM responses WHERE session_id IN (SELECT session_id FROM result_sessions)"), [[3]])
        self.assertEqual(self.rows("SELECT run_id, project, mode, status FROM result_runs JOIN runs USING (run_id)"), [[j.run["run_id"], "phase-z", "judge", "complete"]])

    def test_the_answers_are_read_from_the_session_rows_and_not_stored_again(self):
        with tempfile.TemporaryDirectory() as d:
            j = Judged(d, Transport(), item_text="Sprint 2 copies the zebra crates.")
        [[detail]] = self.rows("SELECT detail_json FROM results")
        [[summary]] = self.rows("SELECT summary_json FROM result_runs")
        for text in (detail, summary):
            self.assertNotIn("probabilities", text)
            self.assertNotIn("zebra crates", text)
            self.assertNotIn("jev-1.13.0", text)
        run = jj.stored_run(j.run["run_id"], answers=True).value
        self.assertEqual(run["model_answered"], LOOPBACK.answer["model"])
        self.assertEqual({qid: a.choice for qid, a in run["results"][0]["answers"].items()},
                         {qid: a["choice"] for qid, a in plan_answers().items()})

    def test_an_interrupted_judge_is_canceled_and_records_no_verdict(self):
        with tempfile.TemporaryDirectory() as d:
            j = Judged(d, interrupted_after(Transport(), 1), anchors=[anchor("ANC-001"), anchor("ANC-002")])
        self.assertEqual((j.code, j.out["canceled"], j.out["data"]), (130, True, None))
        self.assertEqual(self.rows("SELECT mode, status, summary_json FROM result_runs JOIN runs USING (run_id)"), [["judge", "canceled", "{}"]])
        self.assertEqual(self.rows("SELECT count(*) FROM results"), [[0]])
        [[run_id]] = self.rows("SELECT run_id FROM result_runs")
        code, out = run_cli(["report", "--run", run_id])
        self.assertEqual((code, out["error"]["code"]), (2, "RUNS.NONE"))

    def test_a_dry_run_opens_no_run_and_records_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            j = Judged(d, Transport(), extra_args=["--dry-run"])
        self.assertEqual((j.code, LoopbackRun.options, LOOPBACK.received), (0, [], []))
        self.assertEqual(self.rows("SELECT * FROM result_runs"), [])

    def test_a_recorded_run_is_never_replaced(self):
        make_run("r", "plan", "ex-1", {"ANC-001": "satisfied"})
        again = store.RunRecord("r", "repo", "phase-a", [{"item_id": "ex-1", "repeat": 1, "verdict": "contradicted"}] * 2)
        refused = store.insert_run(store.open_tables().value, again, "complete")
        self.assertIsInstance(refused, jj.Err)
        self.assertEqual(self.rows("SELECT seq, verdict FROM results"), [[0, "satisfied"]])  # nothing of it was written

    def test_a_value_of_the_wrong_type_is_refused_and_nothing_is_written(self):
        tables = store.open_tables().value
        good = {"item_id": "ex-1", "repeat": 1, "verdict": "satisfied", "attempts": 1, "sessions": [("s-1", "first")]}
        refused = store.insert_run(tables, store.RunRecord("r", "repo", "phase-a", [good, dict(good, attempts="three")]), "complete")
        self.assertIsInstance(refused, jj.Err)
        self.assertEqual((refused.error.code, refused.error.data["id"]), ("DECIDR.LOG", "log.sqlite"))
        self.assertIn("cannot store TEXT value in INTEGER column results.attempts", refused.error.message)
        names = ("result_runs", "result_sessions", "results")
        self.assertEqual([self.rows(f"SELECT count(*) FROM {name}") for name in names], [[[0]]] * 3)
        self.assertEqual(self.rows("SELECT name, strict FROM pragma_table_list WHERE name IN ('result_runs', 'result_sessions', 'results') ORDER BY name"),
                         [[name, 1] for name in names])

    def test_0171_database_is_copied_and_old_runs_remain_readable(self):
        # Fixture was written by the 0.17.1 anchor_store from commit 528200b with sc-decidr 0.6.3.
        fixture = Path(__file__).parent / "fixtures" / "plan-anchor-0.17.1.sqlite3"
        shutil.copyfile(fixture, self.home / "sc-agent" / "sessions.sqlite3")
        self.assertEqual(self.rows("SELECT run_id FROM plan_anchor_runs"), [["old-run"]])
        self.assertEqual(self.rows("SELECT verdict FROM plan_anchor_results"), [["satisfied"]])
        found = store.load_runs(store.open_tables().value, command="judge")
        self.assertIsInstance(found, jj.Ok)
        self.assertEqual([run["run_id"] for run in found.value], ["old-run"])
        self.assertEqual(found.value[0]["results"][0]["verdict"], "satisfied")
        make_run("new-run", "plan", "new-item", {"ANC-001": "not_addressed"})
        self.assertEqual(self.rows("SELECT run_id FROM plan_anchor_runs"), [["old-run"]])
        self.assertEqual(self.rows("SELECT run_id FROM result_runs ORDER BY run_id"), [["new-run"], ["old-run"]])

    def test_damaged_common_result_row_is_a_typed_error(self):
        make_run("r", "plan", "ex-1", {"ANC-001": "satisfied"})
        tables = store.open_tables().value
        changed = tables.execute("UPDATE results SET detail_json = ? WHERE run_id = ?", ["not-json", "r"])
        self.assertTrue(changed["ok"], changed)
        found = store.load_runs(tables, command="judge", run_id="r")
        self.assertIsInstance(found, jj.Err)
        self.assertTrue(found.error.code)

    def test_result_details_and_summaries_redact_configured_secret(self):
        tables = store.open_tables().value
        secret = "loopback"
        row = {"item_id": "ex-1", "repeat": 1, "detail": {"message": f"secret={secret}"},
               "error": {"message": f"secret={secret}"}}
        record = store.RunRecord("r", "repo", "phase-a", [row], {"message": f"secret={secret}"})
        self.assertIsInstance(store.insert_run(tables, record, "complete"), jj.Ok)
        for sql in ("SELECT summary_json FROM result_runs", "SELECT detail_json FROM results", "SELECT error_json FROM results"):
            [[value]] = self.rows(sql)
            self.assertNotIn(secret, value)

    def test_the_question_set_version_is_written_as_text(self):
        """STRICT converts a whole number for a TEXT column without an error, so the row itself is checked."""
        def written(version):
            return jj.result_row({"question_set": {"version": version}}, {"gate": "plan", "threshold": 0.6}, "ex-1")["question_set_version"]
        self.assertEqual((written(1), written("1b"), written(None)), ("1", "1b", None))

    def test_coverage_reads_several_phases_and_repositories(self):
        make_run("a", "plan", "ex-1", {"ANC-001": "satisfied"}, project="phase-a", repo="one")
        make_run("b", "plan", "ex-2", {"ANC-001": "not_addressed"}, project="phase-b", repo="two")
        make_run("c", "plan", "ex-3", {"ANC-001": "satisfied"}, project="phase-c", repo="one")

        def items(*argv):
            code, out = run_cli(["coverage", "--gate", "plan", *argv])
            self.assertEqual(code, 0, out)
            return out["data"]["items"]
        self.assertEqual(items("--project", "phase-a", "phase-b", "--repo", "one", "two"), ["one/phase-a/ex-1", "two/phase-b/ex-2"])
        self.assertEqual(items("--project", "phase-a", "phase-b", "--repo", "one"), ["ex-1"])
        self.assertEqual(items("--project", "phase-a", "phase-b"), ["one/phase-a/ex-1", "two/phase-b/ex-2"])  # every repository
        self.assertEqual(items("--project", "phase-b"), ["ex-2"])

    def test_rows_carry_the_repository_and_project_the_wheel_stores(self):
        with tempfile.TemporaryDirectory() as d:
            j = Judged(d, Transport())
        self.assertEqual(j.code, 0, j.out)
        wheel = self.rows("SELECT DISTINCT repo, project FROM responses")
        self.assertEqual(self.rows("SELECT repo, project FROM result_runs"), wheel)

    def test_a_run_started_in_another_folder_records_the_named_repository(self):
        with tempfile.TemporaryDirectory() as d:
            named, elsewhere = Path(d, "named"), Path(d, "elsewhere")
            for folder, name in ((named, "named"), (elsewhere, "elsewhere")):
                subprocess.run(["git", "init", "-q", str(folder)], check=True)
                subprocess.run(["git", "-C", str(folder), "remote", "add", "origin", f"https://github.com/acme/{name}.git"], check=True)
            with contextlib.chdir(elsewhere):
                j = Judged(d, Transport(), extra_args=["--repository-root", str(named)])
        self.assertEqual(j.code, 0, j.out)
        for table in ("result_runs", "responses"):
            self.assertEqual(self.rows(f"SELECT repo FROM {table}"), [["github.com/acme/named"]], table)

    def batch(self):
        """A live `batch` whose anchors.json has no plan, so the project comes from the configuration or is missing."""
        def reply(body, **_options):
            return wheel_line({"response": {"model": "jev-1.13.0", "answers": {qid: answer("yes") for qid in body["questions"]}}})
        with tempfile.TemporaryDirectory() as d, consented(), mock.patch("jev_test_support.reply", side_effect=reply):
            planless = {k: v for k, v in record(anchor()).items() if k != "plan"}
            return run_cli(["batch", "--input", write(d, "in.jsonl", jsonl(BATCH_LINES)), "--anchors", write(d, "anchors.json", planless)])

    def test_a_project_from_the_configuration_is_in_the_lines_the_run_row_and_the_session_rows(self):
        code, out = self.batch()
        self.assertEqual(code, 0, out)
        self.assertEqual([json.loads(line)["project"] for line in out.splitlines()], ["configured-phase"] * 3)
        for table in ("result_runs", "responses"):
            self.assertEqual(self.rows(f"SELECT DISTINCT project FROM {table}"), [["configured-phase"]], table)

    def test_without_a_project_nothing_is_sent_or_recorded(self):
        config = LOOPBACK.config()
        del config["project"]
        write(self.home / "sc-agent", "sc-agent.json", config)
        code, out = self.batch()
        self.assertEqual((code, out["error"]["code"], out["data"]["id"]), (2, "DECIDR.CONFIG", "config.missing_project"), out)
        self.assertEqual(LOOPBACK.received, [])
        self.assertEqual(self.rows("SELECT * FROM result_runs"), [])


def interrupted_after(transport, answered):
    """``transport`` for the first ``answered`` requests, then Ctrl-C."""
    def ask(*args, **kwargs):
        if len(transport.bodies) == answered:
            raise KeyboardInterrupt
        return transport(*args, **kwargs)
    return ask


if __name__ == "__main__":
    unittest.main()
