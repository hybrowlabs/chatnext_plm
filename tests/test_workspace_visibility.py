# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Frappe shows a card or chart only to users who can read its ``document_type``."""
import json
import pathlib
import unittest

MODULE = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm" / "chatnext_plm"


def records(folder):
    return {d["name"]: d for d in (json.loads(p.read_text()) for p in MODULE.glob(folder + "/*/*.json"))}


def readers():
    return {name: {p["role"] for p in d.get("permissions", []) if p.get("read") and not p.get("permlevel")}
            for name, d in records("doctype").items()}


class TestWorkspaceVisibility(unittest.TestCase):
    def test_every_card_and_chart_is_visible_to_the_workspace_role(self):
        cards, charts, can_read = records("number_card"), records("dashboard_chart"), readers()
        hidden = []
        for name, ws in records("workspace").items():
            used = [cards[c["number_card_name"]] for c in ws.get("number_cards", [])]
            used += [charts[c["chart_name"]] for c in ws.get("charts", [])]
            for role in (r["role"] for r in ws["roles"]):
                hidden += ["%s: %s" % (role, d["name"]) for d in used
                           if role not in can_read.get(d.get("document_type"), ())]
        self.assertEqual(hidden, [])


class TestReportAccess(unittest.TestCase):
    def test_listed_roles_may_run_the_report(self):
        """Frappe also requires "report" permission on the report's ref_doctype."""
        may_report = {name: {p["role"] for p in d.get("permissions", []) if p.get("report") and not p.get("permlevel")}
                      for name, d in records("doctype").items()}
        refused = ["%s: %s" % (r["role"], d["name"])
                   for d in records("report").values() if d["ref_doctype"] in may_report
                   for r in d["roles"] if r["role"] not in may_report[d["ref_doctype"]]]
        self.assertEqual(refused, [])


if __name__ == "__main__":
    unittest.main()
