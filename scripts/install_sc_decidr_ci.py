#!/usr/bin/env python3
"""Install plan-anchor's pinned sc-decidr wheel from PyPI for CI."""
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import urlopen

INSTALLER = Path(__file__).resolve().parent.parent / "plugins/sc-plan-anchor/install.py"
TIMEOUT_SECONDS = 300


def run_child(argv):
    try:
        return subprocess.run(argv, check=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        print(f"install_sc_decidr_ci: subprocess timed out after {exc.timeout}s: {exc.cmd!r}", file=sys.stderr)
        raise SystemExit(2) from None


def main():
    pins = re.findall(r'^SC_DECIDR_SPEC = "sc-decidr==([0-9]+\.[0-9]+\.[0-9]+)"$',
                      INSTALLER.read_text(encoding="utf-8"), re.M)
    if len(pins) != 1:
        raise SystemExit(f"Expected exactly one SC_DECIDR_SPEC in {INSTALLER}")
    version = pins[0]
    install = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
               "--only-binary=:all:", "--index-url", "https://pypi.org/simple", f"sc-decidr=={version}"]
    try:
        with urlopen(f"https://pypi.org/pypi/sc-decidr/{version}/json", timeout=30):
            pass
    except HTTPError as exc:
        not_published = exc.code == 404
        exc.close()
        if not_published:
            raise SystemExit(f"sc-decidr {version} is not published on PyPI") from None
        raise
    run_child(install)


if __name__ == "__main__":
    main()
