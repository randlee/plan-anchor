"""Exercise real socket and sc-decidr entry points without credentials."""
import importlib
import socket
import sys
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

from offline_network import NetworkBlocked
from child_support import run_test_child


class OfflineNetworkTests(unittest.TestCase):
    def test_jev_connect_is_refused_before_dns(self):
        with self.assertRaisesRegex(NetworkBlocked, r"api\.typesafe\.ai"):
            socket.create_connection(("api.typesafe.ai", 443))
        with socket.socket() as sock:
            for connect in (sock.connect, sock.connect_ex):
                with self.subTest(connect=connect), self.assertRaisesRegex(
                    NetworkBlocked, r"api\.typesafe\.ai"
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
                        with self.assertRaisesRegex(NetworkBlocked, r"api\.typesafe\.ai"):
                            send(request, base_url="https://api.typesafe.ai/v1")
                        with self.assertRaisesRegex(NetworkBlocked, r"other\.invalid"):
                            send(request, base_url="https://other.invalid/v1")

    def test_isolated_installer_child_also_blocks_network(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "probe.py"
            script.write_text("import socket; socket.create_connection(('api.typesafe.ai', 443))")
            result = run_test_child([sys.executable, "-I", str(script)], capture_output=True, text=True)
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
