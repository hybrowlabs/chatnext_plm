# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The demo loader against a stand-in that enforces what a real site enforces."""
import json
import pathlib
import types
import unittest
from types import SimpleNamespace

from chatnext_plm.demo import model, synthetic
from chatnext_plm.logic import cad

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
        self.flags = {}
        self.utils = SimpleNamespace(now_datetime=lambda: "2026-01-20 00:00:00")

    def exists(self, doctype, name):
        if isinstance(name, dict):
            return next((n for (dt, n), row in self.rows.items()
                         if dt == doctype and all(row.get(k) == v for k, v in name.items())), None)
        return name if (doctype, name) in self.rows else None

    def set_value(self, doctype, name, values, value=None, **kw):
        values = {values: value} if isinstance(values, str) else values
        self.rows[(doctype, name)].update(values)

    def get_doc(self, record):
        site = self

        class Doc:
            flags = types.SimpleNamespace()

            def insert(self, set_name=None, **kw):
                row = dict(record)
                doctype = row["doctype"]
                site.check(doctype, row)
                if any(f["fieldname"] == "state" for f in META.get(doctype, {"fields": []})["fields"]):
                    row["state"] = "Draft"
                row.pop("previous_revision", None)  # the controller clears it on insert
                self.doctype = doctype
                self.file_url = "/private/files/" + row.get("file_name", "")
                self.name = set_name or (row["type_name"] if doctype == "PLM ECO Type" else \
                    "%s-%s" % (row["part_number"], row["revision"]) if doctype == "PLM Item Revision" else \
                    "BOM-" + row["item_revision"] if doctype == "PLM BOM" else \
                    "%s %d" % (doctype, len(site.rows)))
                site.rows[(doctype, self.name)] = row
                return self

            def check_out(self):
                site.rows[(self.doctype, self.name)]["checked_out_by"] = "Administrator"

            def check_in(self, file_url=None, comment=None):
                row = site.rows[(self.doctype, self.name)]
                assert row.pop("checked_out_by", None), "check out first"
                row["file"] = file_url

        return Doc()

    def check(self, doctype, row):
        if doctype not in META:  # a core DocType
            return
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

    def test_every_record_is_marked_and_numbered_as_a_sample(self):
        site = Site()
        before = set(site.rows)
        synthetic.load(site)
        synthetic.attach_models(site)
        for (doctype, name), row in site.rows.items():
            if (doctype, name) in before or doctype == "PLM Document Link":
                continue
            with self.subTest(record=(doctype, name)):
                if doctype == "File":
                    self.assertEqual(row["attached_to_field"], synthetic.FILE_MARK)
                    continue
                self.assertEqual(row["is_sample"], 1)
                self.assertIn("SAMPLE-" if doctype != "PLM ECO Type" else "Sample", name)

    def test_a_site_without_the_products_group_uses_another(self):
        site = Site()
        del site.rows[("Item Group", "Products")]
        site.rows[("Item Group", "All")] = {"is_group": 1}
        site.rows[("Item Group", "Goods")] = {"is_group": 0}
        synthetic.load(site)
        self.assertEqual(site.rows[("PLM Item Revision", "SAMPLE-0001-A")]["item_group"], "Goods")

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

    def test_every_assembly_with_a_bom_gets_a_model_once(self):
        site = Site()
        synthetic.load(site)
        states = {b["item_revision"]: b["state"] for b in synthetic.build_dataset()["PLM BOM"]}
        self.assertEqual(set(states.values()), {"Released", "Draft"})
        self.assertEqual(synthetic.attach_models(site), len(states))
        links = {row["parent"]: row["document"] for (dt, _), row in site.rows.items()
                 if dt == "PLM Document Link" and "parent" in row}
        self.assertEqual(set(links), set(states))
        for revision, name in links.items():
            row = site.rows[("PLM Document", name)]
            released = states[revision] == "Released"
            self.assertEqual(row.get("state") == "Released", released)
            # A supplier must not be offered the model of a revision still being worked on.
            self.assertEqual(row["external_visible"], int(released))
            self.assertTrue(row["file"].endswith(".glb"))
        self.assertEqual(synthetic.attach_models(site), 0)


class TestDemoModel(unittest.TestCase):
    def test_the_bracket_is_a_readable_model_with_named_parts(self):
        found = cad.parse("bracket.glb", model.bracket_glb())
        self.assertEqual(len(found["summary"]["parts"]), 14)

    def test_its_parts_take_the_names_of_the_bom_lines(self):
        found = cad.parse("b.glb", model.bracket_glb("P-B", ["A-A", "B-A", "C-A"]))
        self.assertEqual(sorted(p["name"] for p in found["summary"]["parts"]),
                         ["A-A", "B-A", *["C-A:%d" % n for n in range(1, 7)]])

    def test_two_parts_get_different_files(self):
        self.assertNotEqual(model.bracket_glb("P-A"), model.bracket_glb("P-B"))

    def test_every_solid_is_closed_and_faces_outwards(self):
        for outline in (model.rectangle(1, 2, 3, 4), model.polygon(5, 5, 2, 6)):
            points, faces = model.extrude(outline, 1, 3)
            edges = [(f[i], f[(i + 1) % 3]) for f in faces for i in range(3)]
            self.assertEqual(len(edges), len(set(edges)))
            self.assertEqual(set(edges), {(b, a) for a, b in edges})
            volume = sum(a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                         + a[2] * (b[0] * c[1] - b[1] * c[0])
                         for a, b, c in ([points[i] for i in f] for f in faces))
            self.assertGreater(volume, 0)


if __name__ == "__main__":
    unittest.main()
