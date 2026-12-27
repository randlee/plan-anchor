"""run_test_child puts this directory on Python children's startup path."""
try:
    import offline_network
except Exception as error:
    # Python otherwise reports a sitecustomize error and continues unguarded.
    raise SystemExit(f"cannot install offline network guard: {error}") from error

# The only opt-in is provided by a named test subprocess. It carries no URL:
# the guard constructs the literal loopback endpoint from the bound port.
import os
_test_id = os.environ.get("PLAN_ANCHOR_TEST_LOOPBACK_ID")
_test_port = os.environ.get("PLAN_ANCHOR_TEST_LOOPBACK_PORT")
if _test_id and _test_port:
    _scope = offline_network.allow_test_loopback(_test_id, int(_test_port))
    _scope.__enter__()

_replay_id = os.environ.get("PLAN_ANCHOR_TEST_REPLAY_ID")
if _replay_id:
    import http.server
    import socket
    _http_server = http.server.ThreadingHTTPServer

    class _GuardedReplayServer(_http_server):
        def __init__(self, address, handler):
            if address != ("127.0.0.1", 0):
                offline_network.refuse(address[0])
            getfqdn = socket.getfqdn
            try:
                socket.getfqdn = lambda *_: "localhost"
                super().__init__(address, handler)
            finally:
                socket.getfqdn = getfqdn
            self._scope = offline_network.allow_test_loopback(_replay_id, self.server_address[1])
            self._scope.__enter__()
            os.environ.pop("PLAN_ANCHOR_TEST_REPLAY_ID", None)
            os.environ["PLAN_ANCHOR_TEST_LOOPBACK_ID"] = _replay_id
            os.environ["PLAN_ANCHOR_TEST_LOOPBACK_PORT"] = str(self.server_address[1])

        def server_close(self):
            try:
                return super().server_close()
            finally:
                os.environ.pop("PLAN_ANCHOR_TEST_LOOPBACK_ID", None)
                os.environ.pop("PLAN_ANCHOR_TEST_LOOPBACK_PORT", None)
                self._scope.__exit__(None, None, None)

    http.server.ThreadingHTTPServer = _GuardedReplayServer
