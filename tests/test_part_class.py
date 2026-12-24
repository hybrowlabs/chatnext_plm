# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import json
import sys
import types
import unittest

from chatnext_plm.logic import part_class as logic
from tests.fake_frappe import FrappeTest


def attr(name, kind="Data", **extra):
    return {"attribute_name": name, "attribute_type": kind, **extra}


class TestSchema(unittest.TestCase):
    def test_a_child_class_adds_to_and_replaces_inherited_attributes(self):
        root = [attr("grade"), attr("length", "Float")]
        child = [attr("length", "Int"), attr("thread")]
        schema = logic.inherited_schema([root, child])
        self.assertEqual([(a["attribute_name"], a["attribute_type"]) for a in schema],
                         [("grade", "Data"), ("length", "Int"), ("thread", "Data")])

    def test_duplicate_names_and_empty_select_are_errors(self):
        rows = [attr("a"), attr("a"), attr("b", "Select", options=" ")]
        self.assertEqual([name for _message, name in logic.schema_errors(rows)], ["a", "b"])

    def test_values_must_be_known_and_of_the_type(self):
        schema = [attr("n", "Int"), attr("f", "Float"), attr("c", "Check"),
                  attr("s", "Select", options="M6\nM8"), attr("d")]
        self.assertEqual(logic.value_errors(schema, {"n": 2, "f": 1, "c": 0, "s": "M8", "d": ""}), [])
        bad = logic.value_errors(schema, {"n": 1.5, "f": "1", "c": 2, "s": "M9", "d": 3, "x": 1})
        self.assertEqual([name for _message, name in bad], ["n", "f", "c", "s", "d", "x"])

    def test_required_values(self):
        schema = [attr("a", reqd=1), attr("b", "Check", reqd=1), attr("c")]
        self.assertEqual(logic.missing_required(schema, {"b": 0}), ["a"])

    def test_json_must_be_an_object(self):
        self.assertEqual(logic.parse_object(None), {})
        self.assertEqual(logic.parse_object('{"a": 1}'), {"a": 1})
        for bad in ("[1]", "not json"):
            with self.assertRaises(ValueError):
                logic.parse_object(bad)


class TestParts(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables = {
            "PLM Part Class": [{"name": "Hardware"},
                               {"name": "Screw", "parent_plm_part_class": "Hardware"}],
            "PLM Part Class Attribute": [
                {"parenttype": "PLM Part Class", "parent": "Hardware", "idx": 1, **attr("grade", reqd=1)},
                {"parenttype": "PLM Part Class", "parent": "Screw", "idx": 1, **attr("length", "Int")}]}
        self.frappe.utils.escape_html = lambda s: s
        self.api = self.load("chatnext_plm.part_classes")

    def part(self, **values):
        doc = types.SimpleNamespace(doctype="PLM Item Revision", name="PN-1-A",
                                    meta=types.SimpleNamespace(get_label=str), **values)
        doc.get = lambda key: getattr(doc, key, None)
        return doc

    def test_inherited_attributes_are_accepted_and_unknown_ones_refused(self):
        self.api.validate_part(self.part(part_class="Screw",
                                         class_attributes=json.dumps({"grade": "8.8", "length": 20})))
        for values in ({"part_class": "Screw", "class_attributes": {"pitch": 1}},
                       {"class_attributes": {"grade": "x"}}, {"mass_kg": -1},
                       {"metadata_json": "[]"}):
            with self.assertRaises(self.frappe.ValidationError, msg=values):
                self.api.validate_part(self.part(**values))

    def test_a_next_revision_drops_values_the_class_no_longer_has(self):
        self.frappe.as_json = json.dumps
        kept = self.api.carried_values(self.part(part_class="Screw",
                                                 class_attributes={"grade": "8.8", "pitch": 1}))
        self.assertEqual(json.loads(kept), {"grade": "8.8"})

    def test_release_needs_the_required_attributes(self):
        self.assertIn("grade", self.api.release_guard(self.part(part_class="Screw")))
        self.assertIsNone(self.api.release_guard(
            self.part(part_class="Screw", class_attributes={"grade": "8.8"})))
        self.assertIsNone(self.api.release_guard(self.part()))


if __name__ == "__main__":
    unittest.main()
