# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import json
import unittest

from chatnext_plm.logic import adoption, variants
from chatnext_plm.logic.revision_record import variant_view


def item(code, **kw):
    base = {"item_code": code, "item_name": code.title(), "item_group": "Products", "stock_uom": "Nos"}
    base.update(kw)
    return base


def bom(name, parent, lines, **kw):
    base = {"name": name, "item": parent, "docstatus": 1, "is_active": 1, "quantity": 1,
            "items": [{"item_code": c, "qty": q, "uom": "Nos", "scrap": 0} for c, q in lines]}
    base.update(kw)
    return base


class TestAdoption(unittest.TestCase):
    def setUp(self):
        self.items = [item("RAW-1"), item("FG-1"), item("OLD-1", disabled=1)]
        self.boms = [bom("BOM-FG-1-001", "FG-1", [("RAW-1", 2)])]

    def test_basic(self):
        p = adoption.plan_adoption(self.items, self.boms)
        names = {r["name"]: r for r in p["revisions"]}
        self.assertEqual(set(names), {"RAW-1-A", "FG-1-A", "OLD-1-A"})
        self.assertEqual(names["OLD-1-A"]["state"], "Obsolete")
        self.assertEqual(names["FG-1-A"]["state"], "Released")
        b = p["boms"][0]
        self.assertEqual(b["item_revision"], "FG-1-A")
        self.assertEqual(b["lines"][0]["component"], "RAW-1-A")
        self.assertEqual(p["links"]["BOM"], {"BOM-FG-1-001": b["name"]})
        self.assertEqual(p["links"]["Item"]["FG-1"], "FG-1-A")

    def test_idempotent_second_run(self):
        p = adoption.plan_adoption(self.items, self.boms)
        items2 = [dict(i, plm_item_revision=p["links"]["Item"].get(i["item_code"])) for i in self.items]
        boms2 = [dict(b, plm_bom=p["links"]["BOM"].get(b["name"])) for b in self.boms]
        p2 = adoption.plan_adoption(items2, boms2)
        self.assertEqual(adoption.summarize(p2), {"revisions": 0, "boms": 0, "skipped": 4})

    def test_linked_maps_used(self):
        p = adoption.plan_adoption(self.items, self.boms, linked_items={"FG-1": "FG-1-A", "RAW-1": "RAW-1-A"},
                                   linked_boms={"BOM-FG-1-001"})
        self.assertEqual([r["part_number"] for r in p["revisions"]], ["OLD-1"])
        self.assertEqual(p["boms"], [])

    def test_an_incomplete_item_is_skipped(self):
        p = adoption.plan_adoption([item("X", stock_uom=None)], [])
        self.assertEqual((p["revisions"], len(p["skipped"])), ([], 1))

    def test_bom_rules(self):
        p = adoption.plan_adoption(
            [item("FG-1")],
            [bom("B1", "FG-1", [("EXT", 1)], docstatus=0), bom("B2", "NOPE", []),
             bom("B3", "FG-1", [("EXT", 1)], is_active=0), bom("B4", "FG-1", [("EXT", 3)])])
        # One PLM BOM per revision: the active ERPNext BOM wins over the inactive one.
        self.assertEqual([b["erpnext_bom"] for b in p["boms"]], ["B4"])
        line = p["boms"][0]["lines"][0]
        self.assertEqual((line["component"], line["component_type"]), ("EXT", "Item"))
        reasons = {s["name"]: s["reason"] for s in p["skipped"]}
        self.assertEqual(reasons["B1"], "not submitted")

    def test_default_bom_preferred_and_name_follows_doctype_rule(self):
        p = adoption.plan_adoption(
            [item("FG-1"), item("RAW-1")],
            [bom("B1", "FG-1", [("RAW-1", 1)], is_default=1), bom("B2", "FG-1", [("RAW-1", 2)])])
        self.assertEqual([(b["name"], b["erpnext_bom"]) for b in p["boms"]], [("BOM-FG-1-A-MBOM", "B1")])
        self.assertEqual(p["boms"][0]["lines"][0]["component_type"], "PLM Item Revision")

    def test_existing_part_and_existing_bom_are_not_duplicated(self):
        p = adoption.plan_adoption(
            [item("FG-1"), item("NEW")], [bom("B1", "NEW", [("EXT", 1)])],
            linked_items={"NEW": "NEW-B"}, existing_parts=["FG-1", "NEW"],
            revisions_with_bom=["NEW-B"])
        self.assertEqual(adoption.summarize(p), {"revisions": 0, "boms": 0, "skipped": 3})

    def test_batches_progress_and_boms_wait_for_components(self):
        items = [item("A-FG"), item("B-RAW")]
        boms = [bom("B1", "A-FG", [("B-RAW", 1)])]
        first = adoption.plan_adoption(items, boms, limit=1)
        self.assertEqual([r["part_number"] for r in first["revisions"]], ["A-FG"])
        self.assertEqual(first["boms"], [])
        second = adoption.plan_adoption(
            [dict(items[0], plm_item_revision="A-FG-A"), items[1]], boms,
            linked_items={"A-FG": "A-FG-A"}, existing_parts=["A-FG"], limit=1)
        self.assertEqual([r["part_number"] for r in second["revisions"]], ["B-RAW"])
        self.assertEqual(second["boms"][0]["lines"][0]["component"], "B-RAW-A")

    def test_unusable_boms_are_skipped(self):
        p = adoption.plan_adoption(
            [item("FG-1"), item("FG-2"), item("FG-3")],
            [bom("B1", "FG-1", []), bom("B2", "FG-2", [("EXT", 0)]), bom("B3", "FG-3", [("FG-3", 1)])])
        self.assertEqual(p["boms"], [])

    def test_deterministic_order(self):
        a = adoption.plan_adoption(self.items, self.boms)
        b = adoption.plan_adoption(list(reversed(self.items)), self.boms)
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()


class TestAdoptApiSource(unittest.TestCase):
    def test_api_is_whitelisted_and_permission_checked(self):
        import os
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "chatnext_plm", "integration", "adopt.py")
        with open(path) as fh:
            src = fh.read()
        self.assertIn('@frappe.whitelist(methods=["POST"])\ndef adopt_existing(dry_run=1', src)
        self.assertIn("PermissionError", src)
        self.assertIn("MANAGER", src)


def template(code="T", attributes=("Colour", "Size"), **kw):
    return item(code, has_variants=1, attributes=[{"attribute": a, "attribute_value": None} for a in attributes], **kw)


def variant(code, of="T", **kw):
    values = kw.pop("values", {"Colour": code, "Size": "10"})
    return item(code, variant_of=of, attributes=[
        {"attribute": a, "attribute_value": v} for a, v in values.items()], **kw)


class TestVariantAdoption(unittest.TestCase):
    def reasons(self, items, **kw):
        plan = adoption.plan_adoption(items, [], **kw)
        return {row["name"]: (row["cause"], row["reason"]) for row in plan["skipped"]}

    def test_a_template_comes_before_its_variants_and_keeps_the_setup(self):
        # "A" sorts before "T", but PLM needs the template first.
        plan = adoption.plan_adoption([variant("A"), template()], [bom("B1", "A", [("EXT", 1)])])
        first, second = plan["revisions"]
        self.assertEqual((first["name"], first["is_template"], first["attributes"]), ("T-A", 1, "Colour\nSize"))
        self.assertEqual((second["name"], second["variant_of"]), ("A-A", "T"))
        self.assertEqual(json.loads(second["attribute_values"]), {"Colour": "A", "Size": "10"})
        self.assertEqual([b["item_revision"] for b in plan["boms"]], ["A-A"])
        self.assertEqual(plan["skipped"], [])

    def test_what_is_adopted_passes_the_rules_for_its_next_revision(self):
        plan = adoption.plan_adoption([template(), variant("V1"), variant("V2")], [])
        views = [variant_view(dict(r)) for r in plan["revisions"]]
        self.assertEqual(variants.validate_template(views[0]), [])
        for view in views[1:]:
            self.assertEqual(variants.validate_variant(view, views[0], views[1:]), [])

    def test_a_variant_joins_a_template_that_plm_already_has(self):
        known = {"T": {"part_number": "PN-1", "state": "Released", "is_template": True, "attributes": ["Colour", "Size"]}}
        plan = adoption.plan_adoption([variant("V")], [], templates=known)
        self.assertEqual(plan["revisions"][0]["variant_of"], "PN-1")

    def test_a_variant_without_its_template_is_skipped_and_names_it(self):
        self.assertEqual(self.reasons([variant("V")]), {
            "V": ("no template", "its template T is not in this selection and not in PLM")})
        for broken in (template(item_group=None), template(attributes=())):
            self.assertEqual(self.reasons([broken, variant("V")])["V"],
                             ("no template", "its template T is skipped too"))
        self.assertEqual(self.reasons([template(disabled=1), variant("V")]), {
            "V": ("no template", "its template T is Obsolete in PLM")})

    def test_a_template_without_attributes_is_skipped(self):
        self.assertEqual(self.reasons([template(attributes=())])["T"][0], "no attributes")

    def test_a_variant_that_does_not_fit_its_template_is_skipped(self):
        cause, reason = self.reasons([template(), variant("V", values={"Colour": "Red"})])["V"]
        self.assertEqual((cause, reason), ("bad variant", "Missing attribute value(s): Size"))

    def test_the_variants_of_a_waiting_template_wait_too(self):
        items = [item("A"), template(), variant("V")]
        self.assertEqual({name: row[0] for name, row in self.reasons(items, limit=1).items()},
                         {"T": "limit", "V": "limit"})


class TestSkippedRecords(unittest.TestCase):
    def test_every_cause_says_what_to_correct(self):
        items = [item("A", plm_item_revision="A-A"), item("B"), template("C", ()), item("D", item_group=None),
                 item("E"), item("F")]
        boms = [bom("X-1", "E", [("RAW", 1)]), bom("X-2", "E", [("RAW", 1)]), bom("X-3", "E", [("E", 1)], docstatus=0),
                bom("X-4", "C", [("RAW", 1)])]
        plan = adoption.plan_adoption(items, boms, existing_parts=["B"], limit=1)
        causes = {row["name"]: row["cause"] for row in plan["skipped"]}
        self.assertEqual(causes, {"A": "managed", "B": "part exists", "C": "no attributes", "D": "incomplete", "F": "limit",
                                  "X-1": "other BOM", "X-3": "not submitted", "X-4": "no parent"})
        self.assertTrue(all(all(adoption.CAUSES[cause]) for cause in causes.values()))

    def test_causes_are_counted_the_most_frequent_first(self):
        rows = [adoption.skip("Item", n, cause, "") for n, cause in (("A", "managed"), ("B", "no template"), ("C", "no template"))]
        self.assertEqual(adoption.count_causes(rows), [{"reason": "Template not Released in PLM", "count": 2},
                                                       {"reason": "Already managed by PLM", "count": 1}])

    def test_one_frequent_cause_does_not_hide_the_others(self):
        rows = [adoption.skip("Item", "V%d" % n, "no template", "") for n in range(9)]
        rows += [adoption.skip("Item", "M", "managed", ""), adoption.skip("Item", "D", "incomplete", "")]
        self.assertEqual([row["name"] for row in adoption.examples(rows, 2)], ["V0", "V1", "D"])

    def test_the_table_starts_with_what_to_correct_and_holds_no_formula(self):
        rows = [adoption.skip("Item", "A", "managed", "already managed by PLM"),
                adoption.skip("Item", "=1+1", "refused", "@bad")]
        table = adoption.skipped_table(rows)
        self.assertEqual([row[1] for row in table], ["Name", "'=1+1", "A"])
        self.assertEqual(table[1][2], "'@bad")
