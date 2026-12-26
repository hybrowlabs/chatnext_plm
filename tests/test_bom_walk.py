# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""BOM questions read the BOMs around one part, not all of them, with the same answers (#652)."""
import json
import pathlib

from chatnext_plm.logic import bom as bom_logic
from tests.fake_frappe import FrappeTest

DOCTYPES = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/chatnext_plm/doctype"
ACTIVE = ("Draft", "In Review", "Released")
# BOM: revision, state, type, quantity made, components
BOMS = {
    "B-TOP": ("TOP", "Released", "Manufacturing", 1, ["MID", "SCREW"]),
    "B-MID": ("MID", "Draft", "Manufacturing", 2, ["LOW", "SCREW"]),
    "B-MID-E": ("MID", "Released", "Engineering", 1, ["EXTRA"]),
    "B-LOW": ("LOW", "Released", "Manufacturing", 1, ["SCREW"]),
    "B-SIDE": ("SIDE", "Released", "Manufacturing", 1, ["MID"]),
    "B-OLD": ("OLD", "Obsolete", "Manufacturing", 1, ["LOW"]),
    "B-FAR": ("FAR", "Released", "Manufacturing", 1, ["FAR-2"]),
    "B-FAR-2": ("FAR-2", "Released", "Manufacturing", 1, ["NUT"]),
}


class TestBomWalk(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables = {
            "PLM BOM": [dict(name=n, item_revision=r, state=s, bom_type=t, plant=None, quantity=q)
                        for n, (r, s, t, q, _c) in BOMS.items()],
            "PLM BOM Line": [
                dict(parent=n, parenttype="PLM BOM", component=c, component_type="PLM Item Revision", qty=4)
                for n, (*_head, components) in BOMS.items() for c in components]}
        self.data = self.load("chatnext_plm.bom_data")
        self.read = set()
        select = self.frappe.get_all

        def get_all(doctype, **kwargs):
            rows = select(doctype, **kwargs)
            if doctype == "PLM BOM Line":
                self.read |= {r["parent"] for r in rows}
            return rows
        self.frappe.get_all = get_all

    def whole(self, states=ACTIVE):
        """Every BOM of every type, as the logic would want it."""
        structure = {}
        for revision, state, _type, made, components in BOMS.values():
            if state in states:
                structure.setdefault(revision, []).extend(
                    {"component": c, "qty": 4 / made} for c in components)
        return structure

    def test_where_used_is_the_same_as_over_all_boms(self):
        for states in (ACTIVE, ("Released",)):
            for part in ("SCREW", "LOW", "MID", "EXTRA", "NUT", "TOP", "UNKNOWN"):
                with self.subTest(part=part, states=states):
                    self.assertEqual(bom_logic.where_used(self.data.structure_above(part, states), part),
                                     bom_logic.where_used(self.whole(states), part))

    def test_everything_below_is_the_same_as_over_all_boms(self):
        whole = self.whole()
        for root in ("TOP", "SIDE", "FAR", "SCREW"):
            with self.subTest(root=root):
                below = self.data.structure_below([root], ACTIVE, every_type=True)
                self.assertEqual([(r["parent"], r["component"], r["qty"]) for r in bom_logic.explode(below, root)],
                                 [(r["parent"], r["component"], r["qty"]) for r in bom_logic.explode(whole, root)])

    def test_one_bom_stands_for_a_revision_unless_every_type_is_asked_for(self):
        below = self.data.structure_below(["MID"], ACTIVE)
        self.assertEqual([(l["component"], l["qty"]) for l in below["MID"]], [("LOW", 2), ("SCREW", 2)])

    def test_the_bom_being_saved_replaces_the_stored_one_and_is_followed(self):
        saved = {"LOW": [{"component": "TOP", "qty": 1}]}
        below = self.data.structure_below(["LOW"], ACTIVE, extra=saved, every_type=True)
        self.assertEqual(bom_logic.find_cycle(below, "LOW"), ["LOW", "TOP", "MID", "LOW"])
        self.assertNotIn("B-LOW", self.read)

    def test_a_line_without_a_component_is_left_to_the_mandatory_check(self):
        saved = {"LOW": [{"component": None, "qty": 1}, {"component": "MID", "qty": 1}]}
        below = self.data.structure_below(["LOW"], ACTIVE, extra=saved, every_type=True)
        self.assertEqual(bom_logic.find_cycle(below, "LOW"), ["LOW", "MID", "LOW"])

    def test_a_loop_already_stored_ends(self):
        self.frappe.tables["PLM BOM Line"].append(
            dict(parent="B-LOW", parenttype="PLM BOM", component="TOP", component_type="PLM Item Revision", qty=1))
        self.assertTrue(bom_logic.find_cycle(self.data.structure_below(["TOP"], ACTIVE), "TOP"))
        self.assertIn("LOW", self.data.structure_above("TOP", ACTIVE))

    def test_unrelated_boms_are_not_read(self):
        self.data.structure_above("LOW", ACTIVE)
        self.data.structure_below(["TOP"], ACTIVE, every_type=True)
        self.assertFalse({"B-FAR", "B-FAR-2"} & self.read)

    def test_no_bom_is_read_for_a_part_without_one(self):
        self.assertEqual(self.data.structure_below(["SCREW"], ACTIVE), {})
        self.assertEqual(self.read, set())


class TestAnItemWithTheNameOfARevision(FrappeTest):
    """TOP and OTHER hold the Item 1000-A; the part revision 1000-A is another record (#858)."""

    def setUp(self):
        super().setUp()
        revision, item = "PLM Item Revision", "Item"
        boms = {"TOP": [(item, "1000-A")], "1000-A": [(revision, "SCREW")], "BOX": [(revision, "1000-A")],
                "OTHER": [(item, "1000-A"), (revision, "1000-A")]}
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables = {
            "PLM BOM": [dict(name="B-" + r, item_revision=r, state="Released", quantity=1) for r in boms],
            "PLM BOM Line": [dict(parent="B-" + r, parenttype="PLM BOM", component_type=t, component=c, qty=2)
                             for r, lines in boms.items() for t, c in lines]}
        self.data = self.load("chatnext_plm.bom_data")

    def exploded(self, root):
        rows = bom_logic.explode(self.data.structure_below([root], ACTIVE), root)
        return [(r["level"], r["component_type"], r["component"], r["qty"]) for r in rows]

    def used(self, **filters):
        report = self.load("chatnext_plm.report.plm_where_used.plm_where_used")
        return {r["path"] for r in report.execute(dict(filters, multi_level=1))[1]}

    def test_the_item_ends_the_explosion(self):
        self.assertEqual(self.exploded("TOP"), [(1, "Item", "1000-A", 2)])
        self.assertNotIn("1000-A", self.data.structure_below(["TOP"], ACTIVE))
        self.assertEqual(self.exploded("OTHER"), [
            (1, "Item", "1000-A", 2), (1, "PLM Item Revision", "1000-A", 2), (2, "PLM Item Revision", "SCREW", 4)])

    def test_where_used_tells_them_apart(self):
        self.assertEqual(self.used(component="1000-A"), {"BOX > 1000-A", "OTHER > 1000-A"})
        self.assertEqual(self.used(item="1000-A"), {"TOP > 1000-A", "OTHER > 1000-A"})
        self.assertEqual(self.used(component="SCREW"),
                         {"1000-A > SCREW", "BOX > 1000-A > SCREW", "OTHER > 1000-A > SCREW"})

    def test_the_revision_may_hold_the_item(self):
        self.frappe.tables["PLM BOM Line"].append(
            dict(parent="B-1000-A", parenttype="PLM BOM", component_type="Item", component="1000-A", qty=1))
        below = self.data.structure_below(["BOX"], ACTIVE, every_type=True)
        self.assertIsNone(bom_logic.find_cycle(below))
        self.assertEqual(self.exploded("1000-A"), [(1, "PLM Item Revision", "SCREW", 2), (1, "Item", "1000-A", 1)])
        self.assertEqual(bom_logic.release_order(below, ["1000-A", "BOX"]), ["1000-A", "BOX"])
        self.assertLessEqual({"1000-A > 1000-A", "BOX > 1000-A > 1000-A"}, self.used(item="1000-A"))

    def test_the_item_counts_as_a_row_but_adds_no_level(self):
        below = {"TOP": [{"component": "1000-A", "component_type": "Item"}] * 3, "1000-A": [{"component": "SCREW"}]}
        self.assertIsNone(bom_logic.levels_within(below, "TOP", 3))
        self.assertIsNone(bom_logic.levels_within(below, "TOP", 2))
        below["TOP"].append({"component": "1000-A", "component_type": "PLM Item Revision"})
        self.assertEqual(bom_logic.levels_within(below, "TOP", 4), 1)
        self.assertIsNone(bom_logic.levels_within(below, "TOP", 5))

    def test_the_comparison_shows_that_one_replaced_the_other(self):
        old, new = ([{"component": "1000-A", "component_type": kind, "qty": 1}]
                    for kind in ("Item", "PLM Item Revision"))
        row, = bom_logic.comparison_rows(old, new)
        self.assertEqual((row["status"], row["detail"]), ("Changed", "component type Item → PLM Item Revision"))
        self.frappe.tables["PLM BOM Line"][0]["component_type"] = "Item"
        self.assertEqual(self.data.lines_of("B-TOP")[0]["component_type"], "Item")


class TestIndexes(FrappeTest):
    def test_the_columns_these_lookups_use_are_indexed(self):
        wanted = {
            "plm_bom": ["item_revision"], "plm_bom_line": ["component"], "plm_document_link": ["document"],
            "plm_eco_item": ["item_revision_to"], "plm_item_revision": ["part_number", "erpnext_item", "variant_of"],
            "plm_supplier_share": ["user", "item_revision"]}
        for doctype, fields in wanted.items():
            found = {f["fieldname"]: f for f in json.loads((DOCTYPES / doctype / (doctype + ".json")).read_text())["fields"]}
            for field in fields:
                with self.subTest(doctype=doctype, field=field):
                    self.assertTrue(found[field].get("search_index") or found[field].get("unique"))
