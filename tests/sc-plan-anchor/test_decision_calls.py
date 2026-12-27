"""Decision calls go through the client rendered from the sc-decidr wheel, and nothing else."""
import ast
import unittest

from layout_support import SCRIPTS


class DecisionCallTests(unittest.TestCase):
    def test_only_the_rendered_client_imports_sc_agent(self):
        importers = {
            script.name for script in SCRIPTS.glob("*.py") for node in ast.walk(ast.parse(script.read_text(encoding="utf-8")))
            if (isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "sc_agent" for alias in node.names))
            or (isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "sc_agent")}
        self.assertEqual(importers, {"decidr_client.py"})


if __name__ == "__main__":
    unittest.main()
