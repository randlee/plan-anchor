"""The judge scripts on the real sc-decidr wheel, with every request answered by a loopback server.

``JevTestCase`` gives each test its own temporary HOME and SC_AGENT_HOME, so its own session database and log.
``LoopbackRun`` stands in for ``decidr.Run``: it opens a real Run on a model served at 127.0.0.1, whatever model the
command names, so no test reaches a provider or the OS keychain. ``reply`` decides each answer; tests patch it.
"""
import atexit
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

import offline_network
from sc_agent import decidr

from layout_support import SCRIPTS
from jev_inputs import (
    ANCHOR_STATE, BATCH_LINES, PLAN_QS, QUOTE, STATEMENT, alt_set, anchor,
    context_overflow_line, jsonl, question, record, request_line, wheel_line, write,
)

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import jev_judge as jj

BACKSTOP_SECONDS = 30  # bounds a broken test; no assertion depends on elapsed time
MISSING_KEY = {"error": {"id": "auth.credentials", "category": "auth", "message": "missing key", "attempts": 0}}
RealRun = decidr.Run


class Loopback:
    """A model server on 127.0.0.1: answers with ``answer`` and keeps every request body it receives."""

    def __init__(self):
        self.answer, self.received, self.server, self.thread, self.respond = None, [], None, None, None

    def start(self):
        loopback = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with loopback.lock:
                    loopback.received.append(body)
                status, payload = loopback.respond(body) if loopback.respond else (200, loopback.answer)
                encoded = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        with mock.patch("socket.getfqdn", return_value="localhost"):
            self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.thread.join(BACKSTOP_SECONDS)
        self.server.server_close()
        if self.thread.is_alive():
            raise AssertionError("loopback server did not stop")
        self.server = self.thread = None

    def config(self):
        host, port = self.server.server_address
        return {"project": "configured-phase",
                "providers": {"fake": {"base_url": f"http://{host}:{port}/v1", "wire": "systemone", "key": "FAKE_KEY",
                                       "timeout_secs": BACKSTOP_SECONDS}},
                "models": [{"short": "loopback", "provider": "fake", "id": "laya:en", "released": "2026-01-01"}]}


LOOPBACK = Loopback()


def reply(body, **options):
    """The wheel envelope for one request; the default is a provider without a key."""
    return wheel_line(MISSING_KEY)


class LoopbackRun:
    """A real Run on the loopback model. An error ``reply`` is returned as the wheel's result; an answer goes over HTTP."""

    options = []  # the keyword arguments of every Run a test opened

    def __init__(self, *, model, **options):
        LoopbackRun.options.append(dict(options, model=model))
        self._run, self._model, self._cancelled = RealRun(model="loopback", **options), model, False

    def __getattr__(self, name):
        return getattr(self._run, name)

    def sends_to(self, provider):
        return {"ok": True, "value": provider == decidr.TYPESAFE and self._model.startswith("jev")}

    def cancel(self):
        self._cancelled = True
        return self._run.cancel()

    def send(self, request, *, cache=None):
        if not self._cancelled:
            got = reply(dict(request), cache=cache)
            if not got["ok"]:
                return got
            LOOPBACK.answer = {k: got["value"][k] for k in ("model", "answers", "usage") if k in got["value"]}
        return self._run.send(dict(request, model="loopback"), cache=cache)

    def send_batch(self, requests, *, on_result, cache=None):
        items = []
        for index, request in enumerate(requests):
            result = self.send(request, cache=cache)
            on_result(index, result)
            items.append({"index": index, "result": result})
        return {"ok": True, "value": items}


def test_environment(home):
    system = {key: os.environ[key] for key in ("SYSTEMROOT", "TEMP", "TMP", "TMPDIR") if key in os.environ}
    return {**system, "PATH": os.environ["PATH"], "HOME": str(home), "USERPROFILE": str(home),
            "SC_AGENT_HOME": str(Path(home) / "sc-agent"), "FAKE_KEY": "loopback",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class JevTestCase(unittest.TestCase):
    """Own HOME, session database and log for each test; every Run is a LoopbackRun."""

    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        LOOPBACK.start()
        self.addCleanup(LOOPBACK.close)
        guard = offline_network.allow_test_loopback(self.id(), LOOPBACK.server.server_address[1])
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        write(self.home / "sc-agent", "sc-agent.json", LOOPBACK.config())
        LOOPBACK.answer, LOOPBACK.received[:], LOOPBACK.respond, LoopbackRun.options[:] = None, [], None, []
        for patcher in (mock.patch.dict(os.environ, test_environment(self.home), clear=True),
                        mock.patch.object(decidr, "Run", LoopbackRun),
                        mock.patch.object(jj.decidr_client, "_logger_handle", None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self._flush)

    def new_home(self):
        """An empty session database for a further case of one test, so no answer comes from the earlier case's cache."""
        self._flush()
        self.home = self.home / "next"
        write(self.home / "sc-agent", "sc-agent.json", LOOPBACK.config())
        os.environ.update(test_environment(self.home))
        jj.decidr_client._logger_handle = None

    def _flush(self):
        if jj.decidr_client._logger_handle is not None:
            decidr.flush(jj.decidr_client._logger_handle)

    def rows(self, sql, *parameters):
        """Rows of the session database, through the wheel."""
        store = jj.anchor_store.open_tables()
        self.assertIsInstance(store, jj.Ok, store)
        found = store.value.query(sql, list(parameters))
        self.assertTrue(found["ok"], found)
        return found["value"]


def core_run(run_id, mode="judge"):
    """The wheel's own row of a run whose verdicts a test records itself."""
    added = jj.anchor_store.open_tables().value.execute("INSERT INTO runs VALUES (?, 'plan-anchor', ?)", [run_id, mode])
    assert added["ok"], added


def run_cli(argv):
    """Run main() in-process: (exit code, parsed JSON or raw text)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = jj.main(argv)
    out = buf.getvalue()
    try:
        return code, json.loads(out)
    except json.JSONDecodeError:
        return code, out
