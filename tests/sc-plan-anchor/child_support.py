"""Bound test subprocesses without changing their inputs or shorter timeouts."""
import os
from pathlib import Path
import subprocess
import sys

HANG_GUARD_SECONDS = 60


def run_test_child(args, **options):
    timeout = options.pop("timeout", HANG_GUARD_SECONDS)
    if timeout is None or timeout > HANG_GUARD_SECONDS:
        raise ValueError("test child timeout must be at most 60 seconds")
    if options.get("input") is None:
        options.setdefault("stdin", subprocess.DEVNULL)
    environment = dict(options.get("env") or os.environ)
    test_support = str(Path(__file__).resolve().parent)
    existing = environment.get("PYTHONPATH", "")
    environment["PYTHONPATH"] = os.pathsep.join(part for part in (test_support, existing) if part)
    options["env"] = environment
    # The isolated installer tests use -I, which ignores PYTHONPATH. Run the
    # guard by absolute path without adding test helpers to their import path.
    interpreters = (sys.executable, os.environ.get("PLAN_ANCHOR_LEGACY_PYTHON"))
    if len(args) >= 3 and args[0] in interpreters and args[1] == "-I":
        bootstrap = ("import runpy, sys; runpy.run_path(sys.argv.pop(1)); "
                     "sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')")
        guard = str(Path(test_support) / "offline_network.py")
        args = [*args[:2], "-c", bootstrap, guard, *args[2:]]
    try:
        return subprocess.run(args, timeout=timeout, **options)
    except subprocess.TimeoutExpired as error:
        raise AssertionError(f"test child timed out after {error.timeout} seconds: {error.cmd!r}") from error
