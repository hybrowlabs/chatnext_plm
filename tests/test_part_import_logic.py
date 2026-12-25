# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What a spreadsheet import creates, skips and refuses."""
import csv
import datetime
import io
import unittest

from chatnext_plm.logic import part_import as pi


def part(row, number, **values):
    return dict({"row": row, "part_number": number, "title": "Part", "description": "",
                 "item_group": "Products", "stock_uom": "Nos", "revision": ""}, **values)


def line(row, parent, component, qty=1, uom=""):
    return {"row": row, "parent": parent, "component": component, "qty": qty, "uom": uom}


def known(**values):
    return dict({"item_groups": {"products": "Products"}, "uoms": {"nos": "Nos", "kg": "Kg"},
                 "whole_uoms": {"Nos"}, "items": {}, "revisions": {}, "names": set(), "with_bom": set(),
                 "structure": {}, "convertible": lambda uom, stock, item: False}, **values)


def stored(number, state="Draft", revision="A"):
    return {"name": "%s-%s" % (number, revision), "part_number": number, "revision": revision,
            "state": state, "stock_uom": "Nos", "erpnext_item": None}


class TestPlan(unittest.TestCase):
    def plan(self, parts=(), lines=(), **values):
        return pi.plan_import(parts, lines, known(**values))

    def refused(self, *args, **values):
        return [(e["sheet"], e["row"], e["column"]) for e in self.plan(*args, **values)["errors"]]

    def test_a_three_level_bom(self):
        plan = self.plan([part(2, "TOP", item_group="products"), part(3, "SUB"), part(4, "RAW", stock_uom="kg")],
                         [line(2, "TOP", "SUB", 2.0), line(3, "SUB", "RAW", "0.5")])
        self.assertEqual(plan["errors"], [])
        self.assertEqual([p["name"] for p in plan["parts"]], ["TOP-A", "SUB-A", "RAW-A"])
        self.assertEqual((plan["parts"][0]["item_group"], plan["parts"][2]["stock_uom"]), ("Products", "Kg"))
        self.assertEqual([(b["item_revision"], b["lines"][0]["component"], b["lines"][0]["qty"],
                           b["lines"][0]["uom"]) for b in plan["boms"]],
                         [("TOP-A", "SUB-A", 2.0, "Nos"), ("SUB-A", "RAW-A", 0.5, "Kg")])

    def test_duplicates_ignore_case(self):
        self.assertEqual(self.refused([part(2, "P1"), part(5, "p1")]), [("Parts", 5, "Part number")])
        self.assertEqual(self.refused([part(2, "P"), part(3, "Q")], [line(2, "P", "Q"), line(3, "p", "q")]),
                         [("BOM lines", 3, "Component part number")])

    def test_unknown_group_unit_and_empty_cells(self):
        self.assertEqual(self.refused([part(2, "P", item_group="No", stock_uom="Box"), part(3, "", title="")]),
                         [("Parts", 2, "Item group"), ("Parts", 2, "UOM"),
                          ("Parts", 3, "Part number"), ("Parts", 3, "Title")])

    def test_names(self):
        for bad in (part(2, "A<b"), part(2, "P" * 131)):
            self.assertEqual(self.refused([bad]), [("Parts", 2, "Part number")])
        self.assertEqual(self.refused([part(2, "P", revision="A1")]), [("Parts", 2, "Revision")])
        # The name of a Cancelled revision stays taken.
        self.assertEqual(self.refused([part(2, "X")], names={"x-a"}), [("Parts", 2, "Revision")])

    def test_an_unmanaged_item_is_refused_and_a_managed_one_is_not(self):
        self.assertEqual(self.refused([part(2, "P")], items={"p": {"name": "P"}}), [("Parts", 2, "Part number")])
        self.assertEqual(self.refused([part(2, "P")], items={"p": {"name": "P", "plm_item_revision": "P-A"}}), [])

    def test_components(self):
        items = {"bolt": {"name": "Bolt", "stock_uom": "Nos"}, "old": {"name": "OLD", "disabled": 1}}
        self.assertEqual(self.refused([part(2, "P")], [line(2, "P", "GONE"), line(3, "P", "old")], items=items),
                         [("BOM lines", 2, "Component part number"), ("BOM lines", 3, "Component part number")])
        made = self.plan([part(2, "P")], [line(2, "P", "BOLT")], items=items)["boms"][0]["lines"][0]
        self.assertEqual((made["component_type"], made["component"]), ("Item", "Bolt"))
        revisions = {"q": [stored("Q", "Released"), stored("Q", "Draft", "B")]}
        made = self.plan([part(2, "P")], [line(2, "P", "Q")], revisions=revisions)["boms"][0]["lines"][0]
        self.assertEqual(made["component"], "Q-A")
        self.assertEqual(self.refused([part(2, "P")], [line(2, "P", "Q")],
                                      revisions={"q": [stored("Q", "Obsolete")]}),
                         [("BOM lines", 2, "Component part number")])

    def test_loops(self):
        parts = [part(2, "P"), part(3, "Q")]
        self.assertEqual(self.refused(parts, [line(2, "P", "P")]), [("BOM lines", 2, "Component part number")])
        self.assertEqual(self.refused(parts, [line(2, "P", "Q"), line(3, "Q", "P")]),
                         [("BOM lines", 2, "Component part number")])
        # Through a BOM that is in PLM already.
        self.assertEqual(self.refused([], [line(4, "S", "T")], revisions={"s": [stored("S")], "t": [stored("T")]},
                                      with_bom={"T-A"}, structure={"T-A": [{"component": "S-A"}]}),
                         [("BOM lines", 4, "Component part number")])

    def test_quantity_and_unit(self):
        parts = [part(2, "P"), part(3, "Q")]
        for bad in (0, -1, "two", True, float("nan"), 1.5):
            self.assertEqual(self.refused(parts, [line(2, "P", "Q", bad)]), [("BOM lines", 2, "Quantity")], bad)
        self.assertEqual(self.refused(parts, [line(2, "P", "Q", None)]), [("BOM lines", 2, "Quantity")])
        self.assertEqual(self.refused(parts, [line(2, "P", "Q", 1, "Box")]), [("BOM lines", 2, "UOM")])
        self.assertEqual(self.refused(parts, [line(2, "P", "Q", 1.5, "kg")]), [("BOM lines", 2, "UOM")])
        self.assertEqual(self.refused(parts, [line(2, "P", "Q", 1.5, "kg")], convertible=lambda *a: True), [])

    def test_the_same_file_again_creates_nothing_and_has_no_errors(self):
        plan = self.plan([part(2, "P", title="Changed", item_group="Gone")], [line(2, "P", "Gone"), line(3, "P", "X")],
                         revisions={"p": [stored("P", "Released")]}, with_bom={"P-A"})
        self.assertEqual((plan["parts"], plan["boms"], plan["errors"]), ([], [], []))
        self.assertEqual([(s["sheet"], s["name"]) for s in plan["skipped"]], [("Parts", "P"), ("BOM lines", "P")])

    def test_a_bom_is_added_to_a_draft_but_not_to_a_released_part(self):
        q = {"q": [stored("Q")]}
        plan = self.plan([], [line(2, "P", "Q")], revisions=dict(q, p=[stored("P")]))
        self.assertEqual(plan["boms"][0]["item_revision"], "P-A")
        self.assertEqual(self.refused([], [line(2, "P", "Q")], revisions=dict(q, p=[stored("P", "Released")])),
                         [("BOM lines", 2, "Parent part number")])


class TestSheets(unittest.TestCase):
    def test_rows_keep_their_number_and_blank_ones_are_left_out(self):
        rows = [("part NUMBER", "Title", "Item group", "UOM", "Colour"), (None,) * 5, (1001.0, " Pump ", "G", "Nos")]
        records, problems, ignored = pi.read_table(pi.PARTS, rows)
        self.assertEqual((problems, ignored), ([], ["Colour"]))
        self.assertEqual(records, [{"row": 3, "part_number": "1001", "title": "Pump", "item_group": "G",
                                    "stock_uom": "Nos"}])

    def test_missing_and_repeated_columns(self):
        _records, problems, _ignored = pi.read_table(pi.PARTS, [("Part number", "Title", "Title", "UOM")])
        self.assertEqual([p["column"] for p in problems], ["Title", "Item group"])
        self.assertEqual(len(pi.read_table(pi.LINES, [])[1]), 3)

    def test_dates_and_formula_errors(self):
        head = ("Part number", "Title", "Item group", "UOM")
        problems = pi.read_table(pi.PARTS, [head, (datetime.datetime(2026, 1, 2), "#REF!", "G", "Nos")])[1]
        self.assertEqual([p["column"] for p in problems], ["Part number", "Title"])


class TestCsv(unittest.TestCase):
    def test_formulas_are_escaped(self):
        text = pi.csv_text([pi.problem(pi.PARTS, 2, "title", "=1+1, \"x\"")])
        self.assertEqual(list(csv.reader(io.StringIO(text)))[1], ["Parts", "2", "Title", "'=1+1, \"x\""])
