"""Process-wide guard for offline tests, including the native Jev transport."""
import os
from pathlib import Path
import re
import socket
import sys
from urllib.parse import urlsplit


class NetworkBlocked(BaseException):
    """Avoid conversion to a normal provider error by broad Exception handlers."""


def refuse(host):
    raise NetworkBlocked(f"offline test blocked outbound network to {host}")


def check_address(address):
    if isinstance(address, tuple):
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


def guarded_send(send, *, allow_local=False):
    # sc-decidr sends from Rust, outside Python's socket hooks. Only
    # DecidrClientTests.test_real_wheel_prefers_environment_then_dotenv_with_keyring_trapped
    # needs the local HTTP server.
    def call(*args, **kwargs):
        url = kwargs.get("base_url") or "https://api.typesafe.ai/v1"
        if not allow_local or not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/v1", url):
            refuse(urlsplit(url).hostname)
        return send(*args, **kwargs)
    return call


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
    sc_agent.send = sc_agent._native.send = guarded_send(sc_agent.send, allow_local=True)
    sc_agent.send_batch = sc_agent._native.send_batch = guarded_send(sc_agent.send_batch)
