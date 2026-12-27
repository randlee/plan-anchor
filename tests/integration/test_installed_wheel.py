"""Live variants of the existing judge, batch-order and auth-error cases; no answer stubs."""
import contextlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests/sc-plan-anchor'))
from child_support import run_test_child
from layout_support import SCRIPTS, TEST_TRACKER
from live_keyring_policy import (keyring_case_result, keyring_error_id, keyring_guidance_present,
                                 secret_service_available)
from jev_inputs import BATCH_LINES, PLAN_QS, anchor, jsonl, record, write
from live_cli_output import parse_cli_output

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import jev_judge as jj


def run_cli(argv):
    """Run the judge in-process, parsing batch stdout as JSONL."""
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = jj.main(argv)
    return code, parse_cli_output(output.getvalue(), jsonl=bool(argv and argv[0] == 'batch'))


if os.environ.get('PLAN_ANCHOR_LIVE_INTEGRATION') != '1':
    pytest.skip('select the real-provider suite with scripts/integration.py', allow_module_level=True)


@pytest.fixture
def live(tmp_path, monkeypatch, record_property):
    assert importlib.metadata.version('sc-decidr') == os.environ['PLAN_ANCHOR_INTEGRATION_WHEEL_VERSION']
    monkeypatch.chdir(tmp_path)
    run_test_child(['git', 'init', '-q', str(tmp_path)], check=True, timeout=30)
    run_test_child([sys.executable, str(SCRIPTS / 'plan_anchor_settings.py'), 'set', 'allow_remote_judge', 'true'],
                   check=True, capture_output=True, text=True, timeout=30)
    write(tmp_path / 'sc-agent', 'sc-agent.json', {'max_sends': 1})
    monkeypatch.setenv('SC_AGENT_HOME', str(tmp_path / 'sc-agent'))
    record_property('provider', 'typesafe')
    record_property('model', 'jev')
    record_property('mode', 'live')
    record_property('tracker', TEST_TRACKER)
    return tmp_path


def ask(body):
    """One request on its own Run."""
    opened = jj.decidr_client.open_run('judge', model='jev', timeout_secs=120)
    if not opened['ok']:
        return jj.Err(opened['error'])
    outcome = jj.send_cell_jobs(opened['value'], [body])[0]
    jj.decidr_client.close_run(opened['value'])
    return outcome


def test_judge_records_a_real_run(live, record_property):
    # Same inputs and artifact assertions as JudgeFixtureTests, without --answers-file.
    anchors = write(str(live), 'anchors.json', record(anchor()))
    item = write(str(live), 'item.txt', 'Sprint 2 copies the legacy runtime crates into crates/runtime.')
    code, output = run_cli(['judge', '--anchors', anchors, '--gate', 'plan', '--item-id', 'live-item',
                            '--item-file', item, '--anchor', 'ANC-001',
                            '--timeout', '120', '--repository-root', str(live)])
    assert code == 0 and output['success'], output
    run = output['data']
    assert run['fixture'] is False
    assert run['model_answered'].startswith('jev')
    assert [row['anchor_id'] for row in run['results']] == ['ANC-001']
    assert run['results'][0]['verdict'] != 'error'
    stored = jj.anchor_store.finished_run(jj.anchor_store.open_tables().value, run['run_id'], 'judge').value
    assert [(r['anchor_id'], r['verdict'], [s['session_id'] for s in r['sessions']])
            for r in stored['results']] == [
                (r['anchor_id'], r['verdict'], [s[0] for s in r['sessions']]) for r in run['results']]
    assert all(r['sessions'] for r in stored['results'])
    code, report = run_cli(['report', '--run', run['run_id']])
    assert code == 0 and report['data']['run_id'] == run['run_id'], report
    assert report['data']['pass'] == run['summary']['pass'], report
    record_property('result', 'real recorded judge run; verdict=' + run['results'][0]['verdict'])


def test_batch_preserves_correlation_and_records_its_rows(live, record_property):
    # Reuse BatchTests' request/candidate inputs, with real answers instead of FIXTURE.
    requests = write(str(live), 'requests.jsonl', jsonl(BATCH_LINES))
    code, output = run_cli(['batch', '--input', requests, '--request-prefix', 'integration', '--repeat', '1',
                            '--model', 'jev', '--max-workers', '2', '--timeout', '120',
                            '--repository-root', str(live)])
    assert code == 0, output
    rows = output
    assert sorted(row['request_id'] for row in rows) == sorted(['integration/s1/ANC-001/cur/r1',
                                                 'integration/s1/ANC-001/alt/r1',
                                                 'integration/s3/ANC-001/cur/r1'])
    assert all(row['ok'] and row['verdict'] != 'error' for row in rows)
    stored = jj.anchor_store.finished_run(jj.anchor_store.open_tables().value, rows[0]['run_id'], 'batch').value
    assert [r['sessions'][0]['session_id'] for r in stored['results']] == [row['session_id'] for row in rows]
    record_property('result', 'three real results; complete correlation; every line has its recorded row')


def test_invalid_key_maps_auth_and_withholds_body(live, monkeypatch, record_property):
    key = 'invalid-plan-anchor-integration-key-0001'
    monkeypatch.setenv(os.environ['PLAN_ANCHOR_INTEGRATION_KEY_VARIABLE'], key)
    body = {'model': 'jev', 'state': jj.build_state(anchor(),
            {'id': 's1', 'title': 'Sprint', 'text': 'Copy the legacy runtime crates.'}),
            'questions': PLAN_QS['questions']}
    outcome = ask(body)
    assert isinstance(outcome, jj.Err)
    assert outcome.error.code == 'AUTH.CREDENTIALS'
    assert outcome.error.status is None or outcome.error.status >= 400
    assert 'Cannot authenticate with the server' in outcome.error.message
    assert key not in json.dumps(outcome.error.to_json())
    assert all(key not in path.read_text() for path in live.rglob('*.jsonl'))
    record_property('result', 'AUTH.CREDENTIALS; provider message preserved; key absent from error/log')


def test_default_keychain_succeeds_or_times_out(live, monkeypatch, record_property):
    monkeypatch.delenv(os.environ['PLAN_ANCHOR_INTEGRATION_KEY_VARIABLE'], raising=False)
    body = {'model': 'jev', 'state': jj.build_state(anchor(),
            {'id': 's1', 'title': 'Sprint', 'text': 'Copy the legacy runtime crates.'}),
            'questions': PLAN_QS['questions']}
    outcome = ask(body)
    if isinstance(outcome, jj.Ok):
        error_id = None
    else:
        assert isinstance(outcome, jj.Err), outcome
        error_id = keyring_error_id(outcome)
    service_available = secret_service_available() if error_id == 'secrets.keyring_read' else None
    result = keyring_case_result(error_id, service_available)
    record_property('result', 'default keychain: ' + result)
    if error_id == 'secrets.keyring_read':
        guidance = 'present' if keyring_guidance_present(outcome) else 'missing; sc-agent fix'
        record_property('keyring_guidance', guidance)
