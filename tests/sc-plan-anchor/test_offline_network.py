"""Exercise real socket and sc-decidr entry points without credentials."""
import importlib
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from child_support import run_test_child


class OfflineNetworkTests(unittest.TestCase):
    def setUp(self):
        # The runner must install the guard. This probe must never install it.
        self.blocked = sys.modules["offline_network"].NetworkBlocked

    def test_jev_connect_is_refused_before_dns(self):
        with self.assertRaisesRegex(self.blocked, r"api\.typesafe\.ai"):
            socket.create_connection(("api.typesafe.ai", 443))
        with socket.socket() as sock:
            for connect in (sock.connect, sock.connect_ex):
                with self.subTest(connect=connect), self.assertRaisesRegex(
                    self.blocked, r"api\.typesafe\.ai"
                ):
                    connect(("api.typesafe.ai", 443))

    def test_installed_wheel_refuses_remote_before_entering_rust(self):
        # Other test modules install an offline double. Reimport the real wheel.
        with patch.dict(sys.modules):
            sys.modules.pop("sc_agent", None)
            wheel = importlib.import_module("sc_agent")
            for module in (wheel, importlib.import_module("sc_agent._native")):
                for send, request in ((module.send, "{}"), (module.send_batch, ["{}"])):
                    with self.subTest(module=module.__name__, send=send):
                        with self.assertRaisesRegex(self.blocked, r"api\.typesafe\.ai"):
                            send(request, base_url="https://api.typesafe.ai/v1")
                        with self.assertRaisesRegex(self.blocked, r"other\.invalid"):
                            send(request, base_url="https://other.invalid/v1")

    def test_native_run_requires_named_context_and_rejects_other_endpoints(self):
        from sc_agent import decidr
        from offline_network import allow_test_loopback

        with self.assertRaisesRegex(self.blocked, "native Run without a named test context"):
            decidr.Run(tool="test", agent_role="test")
        with allow_test_loopback(self.id(), 12345):
            for endpoint in ("https://api.typesafe.ai/v1", "http://127.0.0.1:12346/v1",
                             "http://127.0.0.1:12345/other"):
                with self.subTest(endpoint=endpoint), self.assertRaises(self.blocked):
                    decidr.Run(tool="test", agent_role="test", base_url=endpoint)

    def test_run_refuses_non_temporary_home_and_config_before_native_constructor(self):
        from offline_network import allow_test_loopback, guarded_run
        from unittest.mock import Mock

        native_run = Mock()
        run = guarded_run(native_run)
        temporary = tempfile.gettempdir()
        with tempfile.TemporaryDirectory() as home, allow_test_loopback(self.id(), 12345):
            for value in ("", ".", temporary):
                with self.subTest(home=value), patch.dict(os.environ, SC_AGENT_HOME=value):
                    with self.assertRaisesRegex(self.blocked, "SC_AGENT_HOME"):
                        run()
            with patch.dict(os.environ, SC_AGENT_HOME=home):
                with self.assertRaisesRegex(self.blocked, "config_dir"):
                    run(config_dir=temporary)
                native_run.assert_not_called()
                run(config_dir=Path(home) / "config")
                native_run.assert_called_once()

    def test_grandchild_rejects_remote_and_other_loopback_ports(self):
        env = dict(os.environ, PLAN_ANCHOR_TEST_LOOPBACK_ID=self.id(),
                   PLAN_ANCHOR_TEST_LOOPBACK_PORT="12345")
        for endpoint in ("https://other.invalid/v1", "http://127.0.0.1:12346/v1"):
            with self.subTest(endpoint=endpoint):
                program = ("from sc_agent import decidr; "
                           f"decidr.Run(tool=\"test\", agent_role=\"test\", base_url={endpoint!r})")
                proc = run_test_child([sys.executable, "-c", program], env=env,
                                      capture_output=True, text=True)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("offline_network.NetworkBlocked", proc.stderr)

    def test_isolated_installer_child_also_blocks_network(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "probe.py"
            script.write_text("import socket; socket.create_connection(('api.typesafe.ai', 443))")
            interpreters = {sys.executable, os.environ.get("PLAN_ANCHOR_LEGACY_PYTHON", sys.executable)}
            for python in interpreters:
                with self.subTest(python=python):
                    result = run_test_child([python, "-I", str(script)], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("NetworkBlocked: offline test blocked outbound network to api.typesafe.ai",
                                  result.stderr)

    def test_python_children_block_socket_and_native_jev_calls(self):
        # No guard import in the child. Exercise the same startup as the CLI tests.
        for operation in (
            "import socket; socket.create_connection(('api.typesafe.ai', 443))",
            "import sc_agent; sc_agent.send('{}')",
            "import sc_agent; sc_agent.send_batch(['{}'])",
        ):
            with self.subTest(operation=operation):
                result = run_test_child([sys.executable, "-c", operation],
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("NetworkBlocked: offline test blocked outbound network to api.typesafe.ai",
                              result.stderr)
