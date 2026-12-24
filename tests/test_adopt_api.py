# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Run adopt_existing against a small in-memory stand-in for the database."""

import importlib
import sys
import types
import unittest
from unittest import mock


class Row(dict):
    __getattr__ = dict.get


def fake_frappe(tables):
    frappe = types.ModuleType("frappe")
    frappe.flags = {}
    frappe._ = lambda s: s
    frappe.PermissionError = PermissionError
    frappe.whitelist = lambda *a, **k: (lambda fn: fn)
    frappe.get_roles = lambda: ["PLM Manager"]
    frappe.inserted, frappe.updates = [], []

    def get_all(doctype, filters=None, fields=None, pluck=None, **kw):
        rows = [Row(r) for r in tables.get(doctype, [])]
        for key, value in (filters or {}).items():
            allowed = value[1] if isinstance(value, list) else [value]
            rows = [r for r in rows if r.get(key) in allowed]
        return [r.get(pluck) for r in rows] if pluck else rows

    def get_doc(data):
        def insert(**kw):
            row = dict(data)
            if row["doctype"] == "PLM Item Revision":
                row["name"] = "%s-%s" % (row["part_number"], row["revision"])
            frappe.inserted.append(data)
            tables.setdefault(row["doctype"], []).append(row)
            doc.name = row.get("name")

        doc = types.SimpleNamespace(insert=insert)
        return doc

    def get_value(doctype, name, field):
        return next(r.get(field) for r in tables[doctype] if r.get("name") == name)

    frappe.get_all, frappe.get_doc = get_all, get_doc
    frappe.utils = types.SimpleNamespace(now_datetime=lambda: "2026-01-01 00:00:00")
    def set_value(doctype, name, values, **kw):
        frappe.updates.append((doctype, name, values))
        for row in tables.get(doctype, []):
            if row.get("name") == name:
                row.update(values)

    frappe.db = types.SimpleNamespace(get_value=get_value, set_value=set_value)
    return frappe


def erp_tables():
    item = {"item_group": "Products", "stock_uom": "Nos"}
    return {
        "Item": [dict(item, item_code="FG", disabled=0), dict(item, item_code="OLD", disabled=1)],
        "BOM": [{"name": "ERP-BOM-1", "item": "FG", "docstatus": 1, "is_active": 1,
                 "is_default": 1, "quantity": 1}],
        "BOM Item": [{"parent": "ERP-BOM-1", "item_code": "BOUGHT", "qty": 2, "uom": "Nos"}],
    }


class TestAdoptApi(unittest.TestCase):
    def run_adopt(self, frappe, **kw):
        with mock.patch.dict(sys.modules, {"frappe": frappe}):
            for name in ("chatnext_plm.integration.adopt", "chatnext_plm.integration.guards"):
                sys.modules.pop(name, None)
            return importlib.import_module("chatnext_plm.integration.adopt").adopt_existing(**kw)

    def test_dry_run_writes_nothing(self):
        frappe = fake_frappe(erp_tables())
        result = self.run_adopt(frappe)
        self.assertEqual((result["revisions"], result["boms"]), (2, 1))
        self.assertEqual((frappe.inserted, frappe.updates), ([], []))

    def test_adopts_and_links_both_ways(self):
        frappe = fake_frappe(erp_tables())
        self.run_adopt(frappe, dry_run=0)
        states = {name: values.get("plm_lifecycle_state")
                  for dt, name, values in frappe.updates if dt == "Item"}
        self.assertEqual(states, {"FG": "Released", "OLD": "Obsolete"})
        boms = [d for d in frappe.inserted if d["doctype"] == "PLM BOM"]
        self.assertEqual(boms[0]["lines"][0]["component_type"], "Item")
        self.assertIn(("BOM", "ERP-BOM-1", {"plm_bom": "BOM-FG-A-MBOM", "plm_revision_label": "A"}),
                      frappe.updates)
        self.assertFalse(any(frappe.flags.values()))

    def test_revisions_are_inserted_in_the_first_workflow_state(self):
        # Frappe rejects a new document that does not start there; the state is set afterwards.
        frappe = fake_frappe(erp_tables())
        self.run_adopt(frappe, dry_run=0)
        revisions = [d for d in frappe.inserted if d["doctype"] == "PLM Item Revision"]
        self.assertEqual({d["state"] for d in revisions}, {"Draft"})
        states = {name: values["state"] for dt, name, values in frappe.updates
                  if dt == "PLM Item Revision"}
        self.assertEqual(sorted(states.values()), ["Obsolete", "Released"])

    def test_non_managers_are_refused(self):
        frappe = fake_frappe(erp_tables())
        frappe.get_roles = lambda: ["PLM Viewer"]

        def throw(message, exc):
            raise exc(message)

        frappe.throw = throw
        with self.assertRaises(PermissionError):
            self.run_adopt(frappe, dry_run=0)


if __name__ == "__main__":
    unittest.main()
