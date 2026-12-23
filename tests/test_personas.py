# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Persona logic, API guards and fixture structure. No site needed."""
import ast
import glob
import json
import os
import sys
import unittest
from datetime import datetime

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from chatnext_plm.logic import persona  # noqa: E402

APP = os.path.join(ROOT, "chatnext_plm")
NOW = datetime(2026, 1, 20, 12, 0, 0)


def load(path):
    with open(path) as f:
        return json.load(f)


def hook_value(name):
    tree = ast.parse(open(os.path.join(APP, "hooks.py")).read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == name:
            return ast.literal_eval(node.value)
    raise KeyError(name)


class TestLanding(unittest.TestCase):
    def test_hook_matches_registry(self):
        self.assertEqual(hook_value("role_home_page"), persona.role_home_page_map())

    def test_priority(self):
        self.assertEqual(persona.home_route_for(["PLM Viewer", "PLM Engineer"]), "/studio/plm-engineer-home")
        self.assertEqual(persona.home_route_for(["PLM Engineer", "PLM Manager"]), "/studio/plm-manager-home")
        self.assertIsNone(persona.home_route_for(["Guest"]))

    def test_roles_exist_in_fixture(self):
        roles = {r["name"] for r in load(os.path.join(APP, "fixtures", "role.json"))}
        self.assertTrue({p.role for p in persona.PERSONAS} <= roles)


class TestApprovals(unittest.TestCase):
    rows = [
        {"approver_role": "PLM Approver", "user": None, "decision": "Pending"},
        {"approver_role": "PLM Quality Manager", "user": "q@example.com", "decision": "Pending"},
        {"approver_role": "PLM Approver", "user": None, "decision": "Approved"},
    ]

    def test_pending_rows(self):
        self.assertEqual(persona.pending_rows_for(self.rows, "a@example.com", ["PLM Approver"]), [0])
        self.assertEqual(persona.pending_rows_for(self.rows, "q@example.com", []), [1])
        self.assertEqual(persona.pending_rows_for(self.rows, "x@example.com", ["PLM Viewer"]), [])

    def test_reject_needs_comment(self):
        with self.assertRaises(ValueError):
            persona.validate_decision("Rejected", "  ")
        with self.assertRaises(ValueError):
            persona.validate_decision("Maybe", "x")
        persona.validate_decision("Approved", None)

    def test_apply_does_not_mutate_and_denies_outsiders(self):
        new = persona.apply_decision(self.rows, "a@example.com", ["PLM Approver"], "Approved", "ok", NOW)
        self.assertEqual(new[0]["decision"], "Approved")
        self.assertEqual(new[0]["user"], "a@example.com")
        self.assertEqual(self.rows[0]["decision"], "Pending")
        with self.assertRaises(PermissionError):
            persona.apply_decision(self.rows, "x@example.com", ["PLM Viewer"], "Approved", "", NOW)


class TestQueues(unittest.TestCase):
    def test_aging_sorted(self):
        recs = [{"name": "a", "modified": "2026-01-19 10:00:00"}, {"name": "b", "modified": "2026-01-10 10:00:00"},
                {"name": "c", "modified": "2026-01-01 00:00:00"}]
        out = persona.aging(recs, NOW, 5)
        self.assertEqual([r["name"] for r in out], ["c", "b"])
        self.assertEqual(out[1]["days_waiting"], 10)

    def test_stale_checkouts(self):
        docs = [{"name": "d1", "checked_out_by": "u", "checked_out_on": "2026-01-01 00:00:00"},
                {"name": "d2", "checked_out_by": None, "checked_out_on": None},
                {"name": "d3", "checked_out_by": "u", "checked_out_on": "2026-01-19 00:00:00"}]
        self.assertEqual([d["name"] for d in persona.stale_checkouts(docs, NOW)], ["d1"])

    def test_impact(self):
        items = [{"eco": "E1", "item_code": "P1"}, {"eco": "E1", "item_code": "P2", "disposition_of_stock": "Scrap"}]
        rows = persona.summarise_impact(items, [{"production_item": "P1"}] * 2,
                                        [{"item_code": "P1", "actual_qty": 3}, {"item_code": "P1", "actual_qty": 4.5}])
        self.assertEqual((rows[0]["open_work_orders"], rows[0]["on_hand"]), (2, 7.5))
        self.assertEqual((rows[1]["open_work_orders"], rows[1]["disposition"]), (0, "Scrap"))
        with self.assertRaises(ValueError):
            persona.validate_disposition("Burn")


class TestSupplier(unittest.TestCase):
    def test_only_shared_released(self):
        recs = [{"name": "R1", "state": "Released"}, {"name": "R2", "state": "Draft"},
                {"name": "R3", "state": "Released"}]
        shares = [{"user": "s@example.com", "item_revision": "R1"},
                  {"user": "s@example.com", "item_revision": "R2"},
                  {"user": "other@example.com", "item_revision": "R3"}]
        self.assertEqual([r["name"] for r in persona.shared_released(recs, shares, "s@example.com")], ["R1"])

    def test_acknowledge_rules(self):
        self.assertTrue(persona.can_supplier_acknowledge({"user": "s", "acknowledged": 0}, "s"))
        self.assertFalse(persona.can_supplier_acknowledge({"user": "s", "acknowledged": 1}, "s"))
        self.assertFalse(persona.can_supplier_acknowledge({"user": "s", "acknowledged": 0}, "t"))


class TestApiModules(unittest.TestCase):
    """Every whitelisted API function must call the role guard first."""

    def test_guard_first(self):
        files = [f for f in glob.glob(os.path.join(APP, "api", "*.py"))
                 if os.path.basename(f) not in ("__init__.py", "guard.py", "common.py")]
        self.assertEqual(len(files), 10)
        for f in files:
            tree = ast.parse(open(f).read())
            for fn in [n for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]:
                body = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
                first = body[0]
                src = ast.unparse(first)
                self.assertIn("require_roles", src, "%s.%s lacks guard" % (os.path.basename(f), fn.name))

    def test_guard_logic(self):
        from chatnext_plm.api import guard

        guard.require_roles("PLM Engineer", roles=["PLM Engineer"])
        guard.require_roles("PLM Engineer", roles=["PLM Manager"])
        with self.assertRaises(PermissionError):
            guard.require_roles("PLM Engineer", roles=["PLM Supplier"])
        with self.assertRaises(PermissionError):
            guard.require_roles("PLM Planner", roles=["PLM Viewer"])


class TestFixtures(unittest.TestCase):
    def test_workspaces(self):
        cards = {c["name"] for c in self._all("number_card")}
        charts = {c["name"] for c in self._all("dashboard_chart")}
        wss = self._all("workspace")
        self.assertEqual({w["name"] for w in wss}, {p.workspace for p in persona.PERSONAS})
        for w in wss:
            role = persona.BY_ROLE[w["roles"][0]["role"]]
            self.assertEqual(role.workspace, w["name"])
            self.assertEqual(len(w["roles"]), 1)
            for c in w["number_cards"]:
                self.assertIn(c["number_card_name"], cards)
            for c in w["charts"]:
                self.assertIn(c["chart_name"], charts)
            for b in json.loads(w["content"]):
                self.assertIn(b["type"], ("header", "number_card", "chart", "shortcut"))

    def test_supplier_workspace_is_minimal(self):
        ws = [w for w in self._all("workspace") if w["name"] == "PLM Supplier"][0]
        self.assertEqual(ws["number_cards"], [])
        self.assertEqual([s["type"] for s in ws["shortcuts"]], ["URL"])

    def test_custom_cards_point_to_whitelisted_functions(self):
        for c in self._all("number_card"):
            if c.get("type") == "Custom":
                mod, fn = c["method"].rsplit(".", 1)
                path = os.path.join(ROOT, *mod.split(".")) + ".py"
                tree = ast.parse(open(path).read())
                f = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == fn][0]
                self.assertIn("whitelist", ast.unparse(f.decorator_list[0]))

    def test_studio_pages(self):
        pages = load(os.path.join(APP, "fixtures", "studio_page.json"))
        self.assertEqual({p["name"] for p in pages}, {p.home_page for p in persona.PERSONAS})
        for p in pages:
            self.assertIn("UNVERIFIED", p["chatnext_note"])
            for b in p["blocks"]:
                m = b["props"].get("method")
                if m:
                    mod, fn = m.rsplit(".", 1)
                    src = open(os.path.join(ROOT, *mod.split(".")) + ".py").read()
                    self.assertIn("def %s(" % fn, src)

    def test_supplier_share_doctype(self):
        d = load(os.path.join(APP, "chatnext_plm", "doctype", "plm_supplier_share", "plm_supplier_share.json"))
        self.assertEqual({p["role"] for p in d["permissions"] if p.get("write")},
                         {"PLM Manager", "System Manager", "PLM Administrator", "PLM Document Controller"})
        self.assertIn("PLM Supplier Share", hook_value("permission_query_conditions"))

    def _all(self, kind):
        return [load(f) for f in glob.glob(os.path.join(APP, "chatnext_plm", kind, "*", "*.json"))]


if __name__ == "__main__":
    unittest.main()
