"""Decision calls go through the client rendered from the sc-decidr wheel, and nothing else."""
import ast
import unittest

from layout_support import SCRIPTS


class DecisionCallTests(unittest.TestCase):
    def test_only_the_client_and_shared_judging_consumers_import_sc_agent(self):
        importers = {
            script.name for script in SCRIPTS.glob("*.py") for node in ast.walk(ast.parse(script.read_text(encoding="utf-8")))
            if (isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "sc_agent" for alias in node.names))
            or (isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "sc_agent")}
        self.assertEqual(importers, {"decidr_client.py", "anchor_store.py", "jev_judge.py"})
        for name in ("anchor_store.py", "jev_judge.py"):
            tree = ast.parse((SCRIPTS / name).read_text(encoding="utf-8"))
            self.assertFalse(any(isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "sc_agent" for alias in node.names)
                                 for node in ast.walk(tree)))
            imports = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                       and (node.module or "").split(".")[0] == "sc_agent"]
            self.assertTrue(imports)
            self.assertTrue(all(node.module in ("sc_agent", "sc_agent.judging") and
                                (node.module == "sc_agent.judging" or all(alias.name == "judging" for alias in node.names))
                                for node in imports))


if __name__ == "__main__":
    unittest.main()
