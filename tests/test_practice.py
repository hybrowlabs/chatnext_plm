# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Practice mode lets the author decide on a change of sample records, and on nothing else (#793)."""

from tests.fake_frappe import Row
from tests.test_samples import SamplesTest

ME = "me@example.com"
REVISION, BOM, DOCUMENT = "PLM Item Revision", "PLM BOM", "PLM Document"


class PracticeTest(SamplesTest):
    def setUp(self):
        super().setUp()
        self.practice = self.load("chatnext_plm.practice")
        self.turn(1)
        self.frappe.tables.update({
            REVISION: [
                {"name": "S-1-A", "part_number": "S-1", "is_sample": 1, "erpnext_item": "S-1"},
                {"name": "S-1-B", "part_number": "S-1", "is_sample": 1, "previous_revision": "S-1-A"},
                {"name": "S-2-A", "part_number": "S-2", "is_sample": 1},
                {"name": "OWN-A", "part_number": "OWN", "is_sample": 0}],
            BOM: [{"name": "BOM-S", "item_revision": "S-1-B", "is_sample": 1, "erpnext_bom": "BOM-S-1-001"}],
            "PLM BOM Line": [self.line("BOM-S", "S-2-A")],
            DOCUMENT: [{"name": "S-DOC", "is_sample": 1}, {"name": "OWN-DOC", "is_sample": 0}],
            "PLM Document Link": [{"parent": "S-1-B", "parenttype": REVISION, "document": "S-DOC"}],
            "PLM ECO": [{"name": "ECO-1", "is_sample": 1, "owner": ME}],
            "PLM ECO Item": [self.row("S-1-A", "S-1-B")]})

    def turn(self, on):
        self.frappe.singles[("PLM Settings", "practice_mode")] = on

    def line(self, bom, component, kind=REVISION):
        return {"parent": bom, "parenttype": BOM, "component_type": kind, "component": component}

    def row(self, old, new, **boms):
        return {"parent": "ECO-1", "parenttype": "PLM ECO", "item_revision_from": old,
                "item_revision_to": new, **boms}

    def eco(self, **values):
        return Row(dict({"name": "ECO-1", "owner": ME, "is_sample": 1}, **values))


class TestDecision(PracticeTest):
    def refused(self, doc=None):
        with self.assertRaises(self.frappe.ValidationError):
            self.practice.check_decision(doc or self.eco())

    def test_the_author_decides_on_a_change_of_samples(self):
        self.assertIs(self.practice.check_decision(self.eco()), True)
        self.assertIs(self.practice.check_decision(self.eco(owner="x@example.com", requested_by=ME)), True)

    def test_somebody_else_decides_as_always(self):
        self.assertIs(self.practice.check_decision(self.eco(owner="x@example.com")), False)

    def test_it_is_off_by_default(self):
        for value in (0, None):
            self.turn(value)
            with self.subTest(value=value):
                self.refused()

    def test_administrator_keeps_the_exemption_and_practice_is_recorded(self):
        self.frappe.session.user = "Administrator"
        doc = self.eco(owner="Administrator")
        self.assertIs(self.practice.check_decision(doc), True)
        self.turn(0)
        self.assertIs(self.practice.check_decision(doc), False)

    def test_a_real_change_is_refused(self):
        tables = self.frappe.tables
        for name in ("PLM ECO", REVISION, BOM, DOCUMENT):
            for record in tables[name]:
                record["is_sample"] = 0
        self.refused()

    def test_the_mark_is_read_from_the_database(self):
        # A request can put any value in the document it sends.
        self.frappe.tables["PLM ECO"][0]["is_sample"] = 0
        self.refused(self.eco(is_sample=1))

    def test_one_real_record_makes_the_normal_rule_apply(self):
        t = self.frappe.tables
        own_bom = {"name": "BOM-OWN", "item_revision": "OWN-A", "is_sample": 0}
        cases = {
            "a real part on another row": lambda: t["PLM ECO Item"].append(self.row(None, "OWN-A")),
            "a real part it replaces": lambda: t["PLM ECO Item"].append(self.row("OWN-A", "S-2-A")),
            "a real BOM on the row": lambda: (t[BOM].append(own_bom), t["PLM ECO Item"].append(
                self.row(None, "S-2-A", bom_to="BOM-OWN"))),
            "a real BOM of the part": lambda: t[BOM].append(dict(own_bom, item_revision="S-1-A")),
            "a real revision of the part": lambda: t[REVISION].append({"name": "S-1-C", "part_number": "S-1"}),
            "a real component": lambda: t["PLM BOM Line"].append(self.line("BOM-S", "OWN-A")),
            "an ERPNext Item on a line": lambda: t["PLM BOM Line"].append(self.line("BOM-S", "BOLT", "Item")),
            "a real document": lambda: t["PLM Document Link"].append(
                {"parent": "S-1-B", "parenttype": REVISION, "document": "OWN-DOC"}),
            "a change request": lambda: t["PLM ECO"][0].update(source_ecr="ECR-1"),
            "a company BOM that uses the part": lambda: (
                t[BOM].append(own_bom), t["PLM BOM Line"].append(self.line("BOM-OWN", "S-1-A"))),
            "an ERPNext BOM that uses the Item": lambda: t.update({"BOM Item": [
                {"parent": "BOM-OWN-001", "parenttype": "BOM", "item_code": "S-1", "docstatus": 1}]}),
            "no parts at all": lambda: t.update({"PLM ECO Item": []}),
        }
        for case, change in cases.items():
            self.setUp()
            t = self.frappe.tables
            self.assertTrue(self.practice.allows("ECO-1"))
            change()
            with self.subTest(case):
                self.assertFalse(self.practice.allows("ECO-1"))
                self.refused()

    def test_a_new_change_is_judged_like_one_that_exists(self):
        self.assertTrue(self.practice.allows_new("S-1-B"))
        self.assertFalse(self.practice.allows_new("OWN-A"))
        self.frappe.tables[REVISION].append({"name": "S-1-C", "part_number": "S-1"})
        self.assertFalse(self.practice.allows_new("S-1-B"))
        self.frappe.tables[REVISION].pop()
        self.turn(0)
        self.assertFalse(self.practice.allows_new("S-1-B"))

    def test_a_cancelled_revision_does_not_stop_practice(self):
        # Somebody who started without practice mode cancels that revision and starts again.
        revisions = self.frappe.tables[REVISION]
        revisions.append({"name": "S-1-X", "part_number": "S-1", "state": "Cancelled", "is_sample": 0})
        self.assertTrue(self.practice.allows("ECO-1"))
        self.frappe.tables["PLM ECO Item"].append(self.row(None, "S-1-X"))
        self.assertFalse(self.practice.allows("ECO-1"))

    def test_the_erpnext_bom_of_a_sample_is_no_company_bom(self):
        self.frappe.tables["BOM Item"] = [
            {"parent": "BOM-S-1-001", "parenttype": "BOM", "item_code": "S-1", "docstatus": 1}]
        self.assertTrue(self.practice.allows("ECO-1"))

    def test_a_practice_change_that_names_a_company_part_survives_the_removal(self):
        self.frappe.tables["PLM ECO Item"].append(self.row("OWN-A", None))
        kept = {(row["doctype"], row["name"]): row["reason"] for row in self.samples.preview_removal()["kept"]}
        self.assertEqual(kept["PLM ECO", "ECO-1"], "It contains your record PLM Item Revision OWN-A")
        self.samples.remove()
        self.assertNotIn(("PLM ECO", "ECO-1"), [row[:2] for row in self.deleted])


class TestNewRecords(PracticeTest):
    def new(self, doctype, **values):
        doc = Row(dict({"doctype": doctype}, **values))
        doc.__dict__["get_doc_before_save"] = lambda: None
        doc.__dict__["set"] = lambda field, value: doc.update({field: value})
        self.samples.protect_mark(doc)
        return doc.get("is_sample") or 0

    def test_what_follows_from_a_sample_is_marked(self):
        lines = [Row(component_type=REVISION, component="S-2-A")]
        for on in (1, 0):
            self.turn(on)
            with self.subTest(on=on):
                self.assertEqual(self.new(REVISION, part_number="S-1", previous_revision="S-1-B"), on)
                self.assertEqual(self.new(BOM, item_revision="S-1-B", lines=lines), on)
                self.assertEqual(self.new("PLM ECO", affected_items=[Row(item_revision_to="S-1-B")]), on)

    def test_anything_with_a_real_record_is_not_marked(self):
        cases = (
            (REVISION, {"part_number": "OWN", "previous_revision": "S-1-A"}),
            (REVISION, {"part_number": "S-1"}),
            (BOM, {"item_revision": "OWN-A", "lines": [Row(component="S-2-A")]}),
            (BOM, {"item_revision": "S-1-B", "lines": [Row(component="OWN-A")]}),
            (BOM, {"item_revision": "S-1-B", "lines": []}),
            ("PLM ECO", {"affected_items": [Row(item_revision_from="OWN-A", item_revision_to="S-1-B")]}),
            ("PLM ECO", {"affected_items": []}),
            ("PLM ECO", {"affected_items": [Row(item_revision_to="S-1-B")], "source_ecr": "ECR-1"}),
            (DOCUMENT, {"title": "x"}), ("PLM ECO Type", {"type_name": "x"}))
        for doctype, values in cases:
            with self.subTest(doctype=doctype, values=values):
                self.assertEqual(self.new(doctype, **values), 0)

    def test_practice_mode_does_not_let_a_request_set_the_mark(self):
        for doctype in (REVISION, BOM, DOCUMENT, "PLM ECO"):
            with self.subTest(doctype), self.assertRaises(self.frappe.PermissionError):
                self.new(doctype, part_number="S-1", previous_revision="S-1-A", is_sample=1)


if __name__ == "__main__":
    import unittest

    unittest.main()
