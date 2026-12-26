# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Every PLM BOM line field reaches ERPNext, and lines keep their identity (#323)."""

import json
import pathlib
import sys
import types

from chatnext_plm.logic import bom as bom_logic
from chatnext_plm.logic import custom_fields, sync
from tests.fake_frappe import FrappeTest, Row

APP = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm"
DOCTYPES = APP / "chatnext_plm" / "doctype"


def plan(lines, **kwargs):
    result = sync.plan_bom_sync({"state": "Released", "name": "B", "lines": lines},
                                lambda name, kind: name, "P", **kwargs)
    return result["payload"]["items"]


def line(component, **values):
    return dict({"component": component, "qty": 2}, **values)


class TestPayload(FrappeTest):
    def test_all_line_fields_are_sent(self):
        (row,) = plan([line("C", reference_designator="R1,R2", is_phantom=1, find_number="10",
                            notes="Glue", bom_line_id="abc")])
        self.assertEqual(
            {k: v for k, v in row.items() if k.startswith("plm_")},
            {"plm_scrap_percent": 0.0, "plm_reference_designator": "R1,R2", "plm_is_phantom": 1,
             "plm_find_number": "10", "plm_notes": "Glue", "plm_bom_line_id": "abc"})
        fields = {f["fieldname"]: f for f in custom_fields.custom_fields() if f["dt"] == "BOM Item"}
        self.assertTrue(set(k for k in row if k.startswith("plm_")) <= set(fields))
        self.assertTrue(all(f["read_only"] for f in fields.values()))

    def test_erpnext_uses_the_components_of_a_phantom_that_has_a_bom(self):
        rows = plan([line("KIT", is_phantom=1), line("NO-BOM", is_phantom=1), line("SUB")],
                    has_bom=lambda code: code != "NO-BOM")
        self.assertEqual([(r["plm_is_phantom"], r.get("is_phantom_item")) for r in rows],
                         [(1, 1), (1, None), (0, None)])
        # A line that ERPNext may not explode gets no BOM, which a phantom needs.
        self.assertEqual(rows[0]["do_not_explode"], 0)

    def test_sequence_drives_idx_and_unnumbered_lines_follow(self):
        rows = plan([line("last"), line("second", sequence=20), line("first", sequence=10),
                     line("after", sequence=0)])
        self.assertEqual([(r["item_code"], r["idx"]) for r in rows],
                         [("first", 1), ("second", 2), ("last", 3), ("after", 4)])

    def test_scrap_changes_the_quantity_only_in_adjust_mode(self):
        lines = [line("C", scrap_percent=5)]
        self.assertEqual(plan(lines)[0]["qty"], 2.0)
        self.assertEqual(plan(lines, scrap_sync_mode="Reference Only")[0]["qty"], 2.0)
        row = plan(lines, scrap_sync_mode="Adjust Qty")[0]
        self.assertEqual((row["qty"], row["plm_scrap_percent"]), (2.1, 5.0))

    def test_adjusted_quantity_rounds_up_when_the_unit_must_be_whole(self):
        def adjusted(**values):
            return plan([line("C", **values)], scrap_sync_mode="Adjust Qty",
                        whole_number=lambda uom, item_code: (uom, item_code) == ("Nos", "C"))[0]["qty"]

        self.assertEqual(adjusted(qty=4, uom="Nos", scrap_percent=10), 5.0)
        self.assertEqual(adjusted(qty=10, uom="Nos", scrap_percent=10), 11.0)
        self.assertEqual(adjusted(qty=4, uom="Kg", scrap_percent=10), 4.4)
        # A typed fraction is not rounded away: ERPNext refuses it as entered.
        self.assertEqual(adjusted(qty=1.5, uom="Nos", scrap_percent=10), 1.65)

    def test_the_setting_defaults_to_reference_only(self):
        meta = json.loads((DOCTYPES / "plm_settings" / "plm_settings.json").read_text())
        field = next(f for f in meta["fields"] if f["fieldname"] == "scrap_sync_mode")
        self.assertEqual((field["options"], field["default"]),
                         ("Reference Only\nAdjust Qty", "Reference Only"))
        self.assertIn("scrap_sync_mode", meta["field_order"])

    def test_comparison_shows_a_changed_find_number(self):
        diff = bom_logic.diff_lines([line("C", find_number="10")], [line("C", find_number="20")])
        self.assertEqual(diff["changed"][0]["changes"], {"find_number": {"from": "10", "to": "20"}})


class TestLineIdentity(FrappeTest):
    def setUp(self):
        super().setUp()
        hashes = iter("new%d" % i for i in range(9))
        self.frappe.generate_hash = lambda length=10: next(hashes)
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = object
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.controller = self.load("chatnext_plm.doctype.plm_bom.plm_bom")

    def assign(self, lines, before=()):
        self.controller.assign_line_ids(lines, before)
        return [l.bom_line_id for l in lines]

    def test_new_lines_get_an_id_and_copied_ids_are_kept(self):
        self.assertEqual(self.assign([Row(), Row(bom_line_id="kept")]), ["new0", "kept"])

    def test_a_stored_line_keeps_its_id_whatever_the_client_sends(self):
        before = [Row(name="r1", bom_line_id="one")]
        self.assertEqual(self.assign([Row(name="r1", bom_line_id="forged")], before), ["one"])
        self.assertEqual(self.assign([Row(name="r1")], before), ["one"])

    def test_two_lines_never_share_an_id(self):
        before = [Row(name="r1", bom_line_id="one")]
        lines = [Row(name="copy", bom_line_id="one"), Row(name="r1", bom_line_id="one")]
        self.assertEqual(self.assign(lines, before), ["new0", "one"])


class TestUpgrade(FrappeTest):
    def test_patch_adds_the_fields_and_backfills_line_ids(self):
        hashes = iter(("h1", "h2"))
        self.frappe.generate_hash = lambda length=10: next(hashes)
        self.frappe.tables["PLM BOM Line"] = [{"name": "a", "bom_line_id": None},
                                              {"name": "b", "bom_line_id": "old"}]
        called = []
        install = types.ModuleType("chatnext_plm.install")
        install.ensure_custom_fields = lambda: called.append(True)
        sys.modules["chatnext_plm.install"] = install
        sys.modules.pop("chatnext_plm.patches.add_bom_line_fields", None)
        self.load("patches.add_bom_line_fields").execute()
        self.assertEqual(called, [True])
        self.assertEqual([r["bom_line_id"] for r in self.frappe.tables["PLM BOM Line"]], ["h1", "old"])
        self.assertIn("chatnext_plm.patches.add_bom_line_fields", (APP / "patches.txt").read_text())
