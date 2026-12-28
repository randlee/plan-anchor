"""Process-wide guard for offline tests, including the native Jev transport."""
import os
import contextlib
import contextvars
from pathlib import Path
import re
import socket
import sys
import tempfile
from urllib.parse import urlsplit


class NetworkBlocked(BaseException):
    """Avoid conversion to a normal provider error by broad Exception handlers."""


def refuse(host):
    raise NetworkBlocked(f"offline test blocked outbound network to {host}")


_loopback = contextvars.ContextVar("offline_test_loopback", default=None)


@contextlib.contextmanager
def allow_test_loopback(test_name, port):
    """Allow only the named test's literal loopback server for this context."""
    if not test_name or not isinstance(port, int) or not 0 < port < 65536:
        raise ValueError("a named test and bound loopback port are required")
    token = _loopback.set((test_name, port))
    try:
        yield
    finally:
        _loopback.reset(token)


def check_address(address):
    if isinstance(address, tuple):
        allowed = _loopback.get()
        if allowed and address[0] == "127.0.0.1" and address[1] == allowed[1]:
            return
        refuse(address[0])


def audit(event, args):
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        refuse(args[0])
    elif event == "socket.getnameinfo":
        check_address(args[0])
    elif event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        check_address(args[1])


def guarded_connect(connect):
    # CPython resolves a hostname before raising its socket.connect audit event.
    def call(sock, address):
        check_address(address)
        return connect(sock, address)
    return call


def guarded_url(url):
    parsed = urlsplit(url)
    allowed = _loopback.get()
    if not allowed or url != f"http://127.0.0.1:{allowed[1]}/v1":
        refuse(parsed.hostname)
    return url


def guarded_send(send):
    def call(*args, **kwargs):
        guarded_url(kwargs.get("base_url") or "https://api.typesafe.ai/v1")
        return send(*args, **kwargs)
    return call


def check_temporary_path(value, label):
    """Keep the native Run away from operator storage and configuration."""
    temporary = Path(tempfile.gettempdir()).resolve()
    if value:
        path = Path(value)
        if path.is_absolute() and temporary in path.resolve().parents:
            return
    raise NetworkBlocked(f"offline test Run requires {label} in a temporary folder")


def guarded_run(native_run):
    class GuardedRun:
        def __init__(self, *args, **kwargs):
            allowed = _loopback.get()
            if allowed is None:
                refuse("native Run without a named test context")
            endpoint = f"http://127.0.0.1:{allowed[1]}/v1"
            requested = kwargs.get("base_url")
            if requested is not None and requested != endpoint:
                refuse(urlsplit(requested).hostname)
            check_temporary_path(os.environ.get("SC_AGENT_HOME"), "SC_AGENT_HOME")
            if kwargs.get("config_dir") is not None:
                check_temporary_path(kwargs["config_dir"], "config_dir")
            kwargs["base_url"] = endpoint
            kwargs["keyring_lookup"] = lambda _name: None
            self._endpoint = endpoint
            self._run = native_run(*args, **kwargs)

        def send(self, *args, **kwargs):
            guarded_url(self._endpoint)
            return self._run.send(*args, **kwargs)

        def send_batch(self, *args, **kwargs):
            guarded_url(self._endpoint)
            return self._run.send_batch(*args, **kwargs)

        def __getattr__(self, name):
            return getattr(self._run, name)

    return GuardedRun


# Direct Python children inherit this path. run_test_child also supplies it
# when a test deliberately gives its child a clean environment.
support = str(Path(__file__).resolve().parent)
paths = os.environ.get("PYTHONPATH", "").split(os.pathsep)
if support not in paths:
    os.environ["PYTHONPATH"] = os.pathsep.join([support, *filter(None, paths)])

sys.addaudithook(audit)
socket.socket.connect = guarded_connect(socket.socket.connect)
socket.socket.connect_ex = guarded_connect(socket.socket.connect_ex)

try:
    import sc_agent
except ModuleNotFoundError as error:
    if error.name != "sc_agent":
        raise
else:
    # The real-wheel test reimports the package after removing its test double.
    sc_agent.send = sc_agent._native.send = guarded_send(sc_agent.send)
    sc_agent.send_batch = sc_agent._native.send_batch = guarded_send(sc_agent.send_batch)
    if hasattr(sc_agent._native, "Run"):
        from sc_agent import decidr
        safe_run = guarded_run(decidr.Run)
        decidr.Run = sc_agent._native.Run = safe_run
        if hasattr(sc_agent, "Run"):
            sc_agent.Run = safe_run
