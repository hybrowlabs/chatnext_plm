# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Every dotted path in hooks.py doc_events/scheduler_events must point at a
function defined in the repository (checked with ast; frappe is not imported)."""
import ast
import os
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _hooks():
    tree = ast.parse(open(os.path.join(ROOT, "chatnext_plm", "hooks.py")).read())
    return {t.targets[0].id: ast.literal_eval(t.value) for t in tree.body
            if isinstance(t, ast.Assign) and isinstance(t.targets[0], ast.Name)}


def _paths(h):
    for events in h.get("doc_events", {}).values():
        for v in events.values():
            yield from ([v] if isinstance(v, str) else v)
    for v in h.get("scheduler_events", {}).values():
        yield from v


class TestHookTargets(unittest.TestCase):
    def test_targets_exist(self):
        for path in _paths(_hooks()):
            mod, func = path.rsplit(".", 1)
            f = os.path.join(ROOT, *mod.split(".")) + ".py"
            self.assertTrue(os.path.exists(f), path)
            names = {n.name for n in ast.parse(open(f).read()).body if isinstance(n, ast.FunctionDef)}
            self.assertIn(func, names, path)


if __name__ == "__main__":
    unittest.main()
