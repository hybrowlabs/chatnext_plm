# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The demo loader against a stand-in that enforces what a real site enforces."""
import json
import pathlib
import types
import unittest
from types import SimpleNamespace

from chatnext_plm.demo import synthetic

DOCTYPES = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm" / "chatnext_plm" / "doctype"
META = {d["name"]: d for d in (json.loads(p.read_text()) for p in DOCTYPES.glob("*/*.json"))}


class Site:
    """Checks mandatory fields, child fieldnames and links; new records start as Draft."""

    def __init__(self):
        # What the ERPNext setup wizard leaves behind.
        self.rows = {("Item Group", "Products"): {}, ("UOM", "Nos"): {},
                     ("User", "Administrator"): {}}
        roles = json.loads((DOCTYPES.parent.parent / "fixtures" / "role.json").read_text())
        self.rows.update({("Role", r["name"]): {} for r in roles})
        self.db = self
        self.utils = SimpleNamespace(now_datetime=lambda: "2026-01-20 00:00:00")

    def exists(self, doctype, name):
        if isinstance(name, dict):
            return next((n for (dt, n), row in self.rows.items()
                         if dt == doctype and all(row.get(k) == v for k, v in name.items())), None)
        return name if (doctype, name) in self.rows else None

    def set_value(self, doctype, name, values, **kw):
        self.rows[(doctype, name)].update(values)

    def get_doc(self, record):
        site = self

        class Doc:
            flags = types.SimpleNamespace()

            def insert(self, **kw):
                row = dict(record)
                doctype = row["doctype"]
                site.check(doctype, row)
                if any(f["fieldname"] == "state" for f in META[doctype]["fields"]):
                    row["state"] = "Draft"
                row.pop("previous_revision", None)  # the controller clears it on insert
                self.name = row["type_name"] if doctype == "PLM ECO Type" else \
                    "%s-%s" % (row["part_number"], row["revision"]) if doctype == "PLM Item Revision" else \
                    "BOM-" + row["item_revision"] if doctype == "PLM BOM" else \
                    "%s %d" % (doctype, len(site.rows))
                site.rows[(doctype, self.name)] = row

        return Doc()

    def check(self, doctype, row):
        fields = {f["fieldname"]: f for f in META[doctype]["fields"]}
        for name, field in fields.items():
            value = row.get(name)
            if field.get("reqd") and not field.get("default") and value in (None, "", []):
                raise AssertionError("%s: %s is mandatory" % (doctype, name))
            if field["fieldtype"] == "Link" and value and not self.exists(field["options"], value):
                raise AssertionError("%s: no %s %s" % (doctype, field["options"], value))
            if field["fieldtype"] == "Table":
                for child in value or []:
                    unknown = set(child) - {f["fieldname"] for f in META[field["options"]]["fields"]}
                    if unknown:
                        raise AssertionError("%s: unknown %s" % (field["options"], unknown))
                    self.check(field["options"], child)


class TestLoaderOnSite(unittest.TestCase):
    def test_load_works_and_keeps_lifecycle_states(self):
        site = Site()
        synthetic.load(site)
        states = {(dt, row["state"]) for (dt, _), row in site.rows.items() if "state" in row}
        for expected in (("PLM Item Revision", "Released"), ("PLM Item Revision", "Obsolete"),
                         ("PLM BOM", "Released"), ("PLM Document", "Released"), ("PLM ECO", "Draft")):
            self.assertIn(expected, states)

    def test_released_revisions_have_a_release_date(self):
        # The loader writes the state directly, so the release hook never stamps the date.
        site = Site()
        synthetic.load(site)
        rows = [row for (dt, _), row in site.rows.items() if dt == "PLM Item Revision"]
        for row in rows:
            self.assertEqual(bool(row.get("released_on")), row["state"] != "Draft", row)

    def test_revision_lineage_survives(self):
        site = Site()
        synthetic.load(site)
        expected = {r["name"]: r["previous_revision"]
                    for r in synthetic.build_dataset()["PLM Item Revision"] if r.get("previous_revision")}
        self.assertTrue(expected)
        for name, previous in expected.items():
            self.assertEqual(site.rows[("PLM Item Revision", name)].get("previous_revision"), previous)

    def test_second_load_adds_nothing(self):
        site = Site()
        synthetic.load(site)
        count = len(site.rows)
        self.assertEqual(synthetic.load(site), {})
        self.assertEqual(len(site.rows), count)


if __name__ == "__main__":
    unittest.main()
