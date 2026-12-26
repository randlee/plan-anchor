"""Run unittest with the offline policy installed before discovery."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "sc-plan-anchor"))
import offline_network

if __name__ == "__main__":
    unittest.main(module=None)
