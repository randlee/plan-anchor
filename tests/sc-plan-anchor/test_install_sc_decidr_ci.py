"""Install the minimum supported wheel from PyPI only."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/install_sc_decidr_ci.py"
spec = importlib.util.spec_from_file_location("install_sc_decidr_ci", SCRIPT)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class DecidrWheelInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        pin_file = Path(self.temp.name) / "install.py"
        pin_file.write_text('SC_DECIDR_SPEC = "sc-decidr>=7.1.2,<8"\n', encoding="utf-8")
        self.pin = mock.patch.object(installer, "INSTALLER", pin_file)
        self.pin.start()
        self.addCleanup(self.pin.stop)
        self.addCleanup(self.temp.cleanup)
        self.version = "7.1.2"

    @staticmethod
    def not_found(*_args, **_kwargs):
        error = HTTPError("url", 404, "missing", {}, None)
        error.close()
        raise error

    def test_published_wheel_uses_the_explicit_pin(self):
        with mock.patch.object(installer, "urlopen"), mock.patch.object(installer, "run_child") as run:
            installer.main()
        run.assert_called_once_with([
            sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
            "--only-binary=:all:", "--index-url", "https://pypi.org/simple",
            f"sc-decidr=={self.version}",
        ])

    def test_missing_pypi_wheel_is_refused_without_install(self):
        with mock.patch.object(installer, "urlopen", side_effect=self.not_found), \
                mock.patch.object(installer, "run_child") as run:
            with self.assertRaisesRegex(SystemExit, "is not published on PyPI"):
                installer.main()
        run.assert_not_called()

    def test_non_404_registry_error_does_not_install(self):
        def unavailable(*_args, **_kwargs):
            error = HTTPError("url", 503, "unavailable", {}, None)
            error.close()
            raise error

        with mock.patch.object(installer, "urlopen", side_effect=unavailable), \
                mock.patch.object(installer, "run_child") as run:
            with self.assertRaises(HTTPError):
                installer.main()
        run.assert_not_called()

    def test_subprocess_timeout_is_reported(self):
        with mock.patch.object(installer.subprocess, "run", side_effect=subprocess.TimeoutExpired(["pip"], 300)):
            with self.assertRaises(SystemExit) as caught:
                installer.run_child(["pip"])
        self.assertEqual(caught.exception.code, 2)
