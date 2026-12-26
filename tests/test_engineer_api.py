# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The reads and writes behind the design engineer screens."""
import json
import sys
import types
import unittest

from tests.fake_frappe import Doc as Document
from tests.fake_frappe import FrappeTest, Row


class Doc(Row):
    def __init__(self, frappe, doctype, values=()):
        super().__init__(values)
        self.__dict__["_frappe"], self.__dict__["_doctype"] = frappe, doctype

    def apply_fieldlevel_read_permissions(self):
        pass

    def set(self, field, value):
        self[field] = value

    def append(self, field, row):
        self.setdefault(field, []).append(Row(row))

    def check_permission(self, ptype):
        self._frappe.has_permission(self._doctype, ptype, self.name, throw=True)

    def insert(self):
        self._frappe.has_permission(self._doctype, "create", throw=True)
        self["name"] = self.name or "NEW-" + self._doctype
        self._frappe.written.append(("insert", self))

    def save(self):
        self.check_permission("write")
        self._frappe.written.append(("save", self))


class TestEngineerApi(FrappeTest):
    def setUp(self):
        super().setUp()
        frappe = self.frappe
        frappe.roles = ["PLM Engineer"]
        frappe.written, self.actions = [], []
        frappe.new_doc = lambda doctype: Doc(frappe, doctype)
        frappe.get_doc = lambda doctype, name: Doc(frappe, doctype, frappe._select(doctype, name)[0])
        frappe.utils.cint = lambda value: int(value or 0)
        workflow = types.ModuleType("frappe.model.workflow")
        workflow.apply_workflow = lambda doc, action: self.actions.append((doc.name, action)) or doc
        workflow.get_transitions = lambda doc: []
        workflow.has_approval_access = lambda user, doc, transition: True
        sys.modules.update({"frappe.model": types.ModuleType("frappe.model"), "frappe.model.workflow": workflow})
        frappe.tables.update({
            "PLM Item Revision": [
                {"name": "P-A", "part_number": "P", "revision": "A", "title": "Plate", "state": "Released"},
                {"name": "P-B", "part_number": "P", "revision": "B", "title": "Plate", "state": "Draft",
                 "previous_revision": "P-A", "documents": [Row(document="D1", usage="Primary")]},
                {"name": "Q-A", "part_number": "Q", "revision": "A", "title": "Pin", "state": "Released"},
                {"name": "R-A", "part_number": "R", "revision": "A", "title": "Old", "state": "Obsolete"}],
            "PLM Document": [{"name": "D1", "title": "Drawing", "state": "Draft", "version": 2}],
            "PLM BOM": [], "PLM BOM Line": [], "PLM ECO": [], "PLM ECO Approval": [], "Item": [],
            "PLM ECO Item": [], "PLM ECO Type": [{"name": "Change"}, {"name": "Deviation"}]})
        self.api = self.load("api.engineer")

    def test_parts_search_includes_drafts(self):
        self.assertEqual([r.name for r in self.api.search_parts("Plate")], ["P-A", "P-B"])

    def test_part_shows_its_documents_history_and_bom(self):
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "item_revision": "P-B", "state": "Draft"}]
        part = self.api.get_part("P-B")
        self.assertEqual(part["part"]["title"], "Plate")
        self.assertEqual([(d["name"], d["usage"], d["version"]) for d in part["documents"]], [("D1", "Primary", 2)])
        self.assertEqual([r["name"] for r in part["history"]], ["P-B", "P-A"])
        self.assertEqual(part["bom"], "BOM-P-B")

    def test_save_part_writes_only_the_editable_fields(self):
        name = self.api.save_part({"title": "New pin", "stock_uom": "Nos", "state": "Released", "eco": "E9"})
        kind, doc = self.frappe.written[0]
        self.assertEqual((kind, doc.name, doc.title), ("insert", name, "New pin"))
        self.assertIsNone(doc.state)
        self.assertIsNone(doc.eco)
        self.api.save_part({"title": "Thick plate", "part_number": "Z"}, name="P-B")
        kind, doc = self.frappe.written[1]
        self.assertEqual((kind, doc.title, doc.part_number), ("save", "Thick plate", "P"))

    def test_a_part_someone_else_saved_meanwhile_is_not_overwritten(self):
        part = next(r for r in self.frappe.tables["PLM Item Revision"] if r["name"] == "P-B")
        part["modified"] = "t1"
        opened = self.api.get_part("P-B")["part"]["modified"]
        part["modified"] = "t2"
        with self.assertRaisesRegex(Exception, "changed"):
            self.api.save_part({"title": "Mine"}, name="P-B", modified=opened)
        self.assertEqual(self.frappe.written, [])
        self.api.save_part({"title": "Mine"}, name="P-B", modified="t2")
        self.assertEqual(self.frappe.written[0][1].title, "Mine")

    def test_a_part_can_lose_its_class(self):
        # The form sends "" for no class, and the JSON column refuses it.
        self.api.save_part({"part_class": "", "class_attributes": ""}, name="P-B")
        self.assertIsNone(self.frappe.written[0][1].class_attributes)

    def test_save_part_needs_write_access(self):
        self.frappe.denied.add(("PLM Item Revision", "write"))
        with self.assertRaises(self.frappe.PermissionError):
            self.api.save_part({"title": "x"}, name="P-B")
        self.assertEqual(self.frappe.written, [])

    def test_save_bom_creates_then_replaces_the_lines(self):
        line = {"component_type": "PLM Item Revision", "component": "Q-A", "qty": 2, "parent": "other"}
        self.api.save_bom("P-B", [line])
        kind, doc = self.frappe.written[0]
        self.assertEqual((kind, doc.item_revision, len(doc.lines)), ("insert", "P-B", 1))
        self.assertIsNone(doc.lines[0].parent)
        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-P-B", "item_revision": "P-B", "lines": [Row(line), Row(line)]}]
        self.api.save_bom("P-B", [dict(line, qty=5)], quantity=10)
        kind, doc = self.frappe.written[1]
        self.assertEqual((kind, doc.quantity, [l.qty for l in doc.lines]), ("save", 10, [5]))

    def test_a_wrongly_shaped_save_is_refused_and_writes_nothing(self):
        self.frappe.parse_json = lambda value: json.loads(value) if isinstance(value, str) else value
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "item_revision": "P-B", "lines": []}]
        for call, wrong in ((lambda v: self.api.save_bom("P-B", v), ("{}", "null", "no", '["Q-A"]', {}, None)),
                            (lambda v: self.api.save_part(v, name="P-B"), ("[]", "null", "no", [], None))):
            for value in wrong:
                with self.subTest(value=value), \
                        self.assertRaisesRegex(self.frappe.ValidationError, "Expected a JSON"):
                    call(value)
        self.assertEqual(self.frappe.written, [])
        self.api.save_bom("P-B", "[]")  # no lines clears the BOM
        self.api.save_part('{"title": "New"}', name="P-B")
        self.assertEqual([kind for kind, _ in self.frappe.written], ["save", "save"])

    def test_a_save_from_a_stale_screen_is_refused(self):
        line = {"component_type": "PLM Item Revision", "component": "Q-A", "qty": 2}
        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-P-B", "item_revision": "P-B", "lines": [Row(line)], "modified": "t2"}]
        for stale in ("t1", ""):
            with self.assertRaisesRegex(Exception, "changed"):
                self.api.save_bom("P-B", [line], modified=stale)
        self.assertEqual(self.frappe.written, [])
        self.api.save_bom("P-B", [line], modified="t2")
        self.assertEqual(self.frappe.written[0][0], "save")

    def cancelled_bom(self, bom_type):
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B-X", "item_revision": "P-B", "state": "Cancelled",
                                          "bom_type": bom_type}]
        return [{"component_type": "PLM Item Revision", "component": "Q-A", "qty": 2}]

    def test_a_cancelled_bom_in_the_way_is_named_with_what_to_do(self):
        lines = self.cancelled_bom("Manufacturing")
        with self.assertRaisesRegex(Exception, "BOM-P-B-X.*PLM Manager.*delete"):
            self.api.save_bom("P-B", lines)
        self.assertEqual(self.frappe.written, [])

    def test_a_cancelled_engineering_bom_does_not_block_a_manufacturing_one(self):
        self.api.save_bom("P-B", self.cancelled_bom("Engineering"))
        kind, doc = self.frappe.written[0]
        self.assertEqual((kind, doc.item_revision, len(doc.lines)), ("insert", "P-B", 1))

    def test_saving_what_the_screen_read_keeps_find_number_and_line_id(self):
        line = Row(component_type="PLM Item Revision", component="Q-A", qty=2, find_number="10",
                   bom_line_id="abc")
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "item_revision": "P-B", "lines": [line],
                                          "state": "Draft", "quantity": 1, "bom_type": "Manufacturing"}]
        self.api.save_bom("P-B", self.api.get_bom("P-B")["lines"])
        (saved,) = self.frappe.written[0][1].lines
        self.assertEqual((saved.find_number, saved.bom_line_id), ("10", "abc"))

    def two_revisions(self):
        # As on a site: a child row is a Document, which cannot be subscripted.
        def line(component, qty, kind="PLM Item Revision"):
            return Document(self.frappe, "PLM BOM Line",
                            dict(component_type=kind, component=component, qty=qty))

        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-P-A", "item_revision": "P-A", "state": "Released",
             "lines": [line("Q-A", 4), line("R-A", 1), line("BOLT", 2, "Item")]},
            {"name": "BOM-P-B", "item_revision": "P-B", "state": "Draft",
             "lines": [line("Q-A", 6), line("BOLT", 2, "Item"), line("NUT", 1, "Item")]}]
        self.frappe.tables["PLM BOM Line"] = [
            dict(row, parent=bom["name"], parenttype="PLM BOM")
            for bom in self.frappe.tables["PLM BOM"] for row in bom["lines"]]
        self.frappe.tables["Item"] = [{"name": "BOLT", "item_name": "Bolt"}]

    def test_the_bom_says_what_changed_since_the_previous_revision(self):
        self.two_revisions()
        found = self.api.get_bom("P-B")
        self.assertEqual([(l["component"], l["compared"]) for l in found["lines"]],
                         [("Q-A", "Quantity"), ("BOLT", "Same"), ("NUT", "Added")])
        self.assertEqual((found["previous_revision"], found["removed"]), ("A", ["Old"]))

    def left_behind(self, part="In Review", bom="Draft", roles=("PLM Engineer",)):
        self.frappe.tables["PLM Item Revision"][1]["state"] = part
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "item_revision": "P-B", "state": bom, "lines": []}]
        self.frappe.roles = list(roles)
        found = self.api.get_bom("P-B")
        return found["left_behind"], found["actions"]

    def test_a_bom_that_did_not_go_along_with_its_part_can_follow(self):
        manager = ["PLM Manager"]
        for part, bom, roles, expected in (
                ("Draft", "Draft", ["PLM Engineer"], (False, [])),
                # The part was returned; its BOM cannot be edited until it is returned too.
                ("Draft", "In Review", ["PLM Engineer"], (True, [])),
                ("Draft", "In Review", manager, (True, ["Return to Draft"])),
                ("Cancelled", "In Review", manager, (False, [])),
                ("In Review", "Draft", ["PLM Engineer"], (True, ["Submit for Review"])),
                ("Released", "Draft", ["PLM Engineer"], (True, ["Submit for Review"])),
                ("Released", "In Review", ["PLM Engineer"], (True, [])),
                ("Released", "In Review", manager, (True, ["Return to Draft", "Release"])),
                # Its Item does not exist yet, so the sync of the BOM would fail.
                ("In Review", "In Review", manager, (True, ["Return to Draft"])),
                ("Released", "Released", manager, (False, []))):
            with self.subTest(part=part, bom=bom, roles=roles):
                self.assertEqual(self.left_behind(part, bom, roles), expected)

    def test_a_reader_is_told_but_offered_nothing(self):
        self.frappe.denied.add(("PLM BOM", "write"))
        self.assertEqual(self.left_behind(roles=["PLM Viewer"]), (True, []))

    def test_a_bom_on_an_open_change_is_released_with_it(self):
        self.frappe.tables["PLM ECO"] = [{"name": "ECO-1", "state": "In Approval"}]
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": "ECO-1", "parenttype": "PLM ECO", "item_revision_to": "P-B"}]
        self.assertEqual(self.left_behind(), (False, []))

    def test_a_bom_action_saves_the_new_state(self):
        self.left_behind()
        self.api.apply_bom_action("BOM-P-B", "Submit for Review")
        ((how, doc),) = self.frappe.written
        self.assertEqual((how, doc.name, doc.state), ("save", "BOM-P-B", "In Review"))

    def test_a_bom_action_the_role_or_the_state_does_not_allow_is_refused(self):
        self.left_behind(bom="In Review")
        for action in ("Release", "Submit for Review", "Cancel BOM"):
            with self.subTest(action=action), self.assertRaises(Exception):
                self.api.apply_bom_action("BOM-P-B", action)
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.apply_bom_action("BOM-P-B", "Submit for Review")
        self.assertEqual(self.frappe.written, [])

    def three_levels(self, bolt_bom="Released"):
        def line(parent, component, qty, kind="PLM Item Revision", **more):
            return dict(more, parent=parent, parenttype="PLM BOM", component=component,
                        component_type=kind, qty=qty, uom="Nos")

        lines = [line("BOM-P-B", "Q-A", 4), line("BOM-P-B", "NUT", 1, "Item"),
                 line("BOM-Q-A", "R-A", 3, is_phantom=1), line("BOM-Q-A", "BOLT", 1, "Item", scrap_percent=10)]
        self.frappe.tables["PLM BOM Line"] = lines
        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-P-B", "item_revision": "P-B", "state": "Draft", "quantity": 2,
             "lines": [Document(self.frappe, "PLM BOM Line", row) for row in lines[:2]]},
            {"name": "BOM-Q-A", "item_revision": "Q-A", "state": bolt_bom, "quantity": 1, "lines": []}]
        self.frappe.tables["Item"] = [{"name": "BOLT", "item_name": "Bolt"}]

    def test_all_levels_have_names_and_totals_for_one_unit(self):
        self.three_levels()
        self.assertEqual(
            [(r["level"], r["component"], r["title"], r["qty"], r["uom"], r["is_phantom"])
             for r in self.api.get_bom_levels("P-B")["rows"]],
            [(1, "Q-A", "Pin", 2, "Nos", False), (2, "R-A", "Old", 6, "Nos", True),
             (2, "BOLT", "Bolt", 2.2, "Nos", False), (1, "NUT", None, 0.5, "Nos", False)])

    def test_the_page_says_which_levels_it_leaves_out(self):
        self.three_levels()
        self.assertEqual(self.api.get_bom_levels("P-B")["note"], "")
        self.api.MAX_LEVEL_ROWS = 3
        found = self.api.get_bom_levels("P-B")
        self.assertEqual([r["component"] for r in found["rows"]], ["Q-A", "NUT"])
        self.assertIn("stops at level 1", found["note"])

    def test_each_row_has_its_own_key(self):
        self.three_levels()
        self.frappe.tables["PLM BOM Line"].append(dict(self.frappe.tables["PLM BOM Line"][2]))
        keys = [r["key"] for r in self.api.get_bom_levels("P-B")["rows"]]
        self.assertEqual(len(set(keys)), 5)

    def test_more_levels_are_offered_only_where_the_caller_can_see_them(self):
        self.three_levels()
        self.assertTrue(self.api.get_bom("P-B")["deeper"])
        self.assertFalse(self.api.get_bom("Q-A")["deeper"])
        self.three_levels(bolt_bom="Obsolete")
        self.assertFalse(self.api.get_bom("P-B")["deeper"])
        self.assertEqual([r["component"] for r in self.api.get_bom_levels("P-B")["rows"]], ["Q-A", "NUT"])

    def test_every_level_titles_an_item_and_a_revision_of_the_same_name_apart(self):
        self.three_levels()
        self.frappe.tables["Item"] = [{"name": "Q-A", "item_name": "Washer"}]
        for table in (self.frappe.tables["PLM BOM Line"], self.frappe._select("PLM BOM", "BOM-P-B")[0]["lines"]):
            for row in table:
                if row.get("component") == "NUT":
                    row.update(component="Q-A")
        self.assertEqual([(r["component"], r["title"]) for r in self.api.get_bom_levels("P-B")["rows"]
                          if r["level"] == 1], [("Q-A", "Pin"), ("Q-A", "Washer")])

    def test_no_levels_without_a_revision_a_bom_or_access(self):
        self.assertEqual(self.api.get_bom_levels(), {"rows": [], "note": ""})
        self.assertEqual(self.api.get_bom_levels("P-B"), {"rows": [], "note": ""})
        self.three_levels()
        self.frappe.denied.add(("PLM Item Revision", "read"))
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_bom_levels("P-B")
        self.frappe.roles = ["PLM Supplier"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_bom_levels()

    def test_a_first_bom_is_compared_with_nothing(self):
        self.two_revisions()
        found = self.api.get_bom("P-A")
        self.assertEqual({l["compared"] for l in found["lines"]}, {None})
        self.assertEqual((found["previous_revision"], found["removed"]), (None, []))

    def test_compare_lists_every_component_of_both_revisions(self):
        self.two_revisions()
        found = self.api.get_compare("P-B")
        self.assertEqual(
            [(r["component"], r["title"], r["before"], r["after"], r["status"]) for r in found["rows"]],
            [("BOLT", "Bolt", "2", "2", "Same"), ("NUT", None, "", "1", "Added"),
             ("Q-A", "Pin", "4", "6", "Changed"), ("R-A", "Old", "1", "", "Removed")])
        self.assertEqual({r["component"]: (r["names"], r["groups"]) for r in found["rows"]}, {
            "BOLT": (["BOLT", "Bolt"], ["Rev A", "Rev B"]), "NUT": (["NUT"], ["Rev B"]),
            "Q-A": (["Q-A", "Q", "Pin"], ["Rev A", "Rev B"]), "R-A": (["R-A", "R", "Old"], ["Rev A"])})
        self.assertEqual(found["heading"], "P rev A with rev B")
        self.assertEqual(found["missing"], "")

    def test_an_item_and_a_revision_of_the_same_name_stay_apart(self):
        self.two_revisions()
        self.frappe.tables["Item"].append({"name": "Q-A", "item_name": "Washer"})
        for name, item, revision in (("BOM-P-A", 2, 3), ("BOM-P-B", 3, 2)):
            bom = self.frappe._select("PLM BOM", name)[0]
            bom["lines"] = [Row(component="Q-A", component_type=kind, qty=qty)
                            for kind, qty in (("Item", item), ("PLM Item Revision", revision))]
        self.frappe.tables["PLM BOM Line"] = [
            dict(row, parent=bom["name"], parenttype="PLM BOM")
            for bom in self.frappe.tables["PLM BOM"] for row in bom["lines"]]
        self.assertEqual([(r["component"], r["title"], r["before"], r["after"], r["status"], r["names"])
                          for r in self.api.get_compare("P-B")["rows"]],
                         [("Q-A", "Pin", "3", "2", "Changed", ["Q-A", "Q", "Pin"]),
                          ("Q-A (Item)", "Washer", "2", "3", "Changed", ["Q-A (Item)", "Q-A", "Washer"])])
        found = self.api.get_bom("P-B")
        self.assertEqual([(l["component"], l["title"], l["compared"]) for l in found["lines"]],
                         [("Q-A", "Washer", "Quantity"), ("Q-A", "Pin", "Quantity")])
        self.assertEqual(found["changes"], ["Changed Q-A: qty per unit 3 → 2",
                                            "Changed Q-A (Item): qty per unit 2 → 3"])
        self.frappe._select("PLM BOM", "BOM-P-B")[0]["lines"].pop(0)
        self.frappe.tables["PLM BOM Line"] = [
            r for r in self.frappe.tables["PLM BOM Line"] if (r["parent"], r["component_type"]) != ("BOM-P-B", "Item")]
        self.assertEqual(self.api.get_bom("P-B")["removed"], ["Washer"])

    def test_compare_shows_the_documents_of_both_revisions(self):
        self.two_revisions()
        self.frappe.tables["PLM Item Revision"][0]["documents"] = [Row(document="D0", usage="Primary")]
        self.frappe.tables["PLM Document"].append({"name": "D0", "title": "Drawing", "file": "/a.stl"})
        self.assertEqual([(d["group"], d["title"]) for d in self.api.get_compare("P-B")["documents"]],
                         [("Rev A", "Drawing"), ("Rev B", "Drawing")])

    def test_compare_says_why_there_is_nothing_to_compare(self):
        self.assertIn("previous revision", self.api.get_compare("Q-A")["missing"])
        self.assertIn("no BOM", self.api.get_compare("P-B")["missing"])
        self.two_revisions()
        self.frappe.denied.add(("PLM BOM", "read"))
        found = self.api.get_compare("P-B")
        self.assertEqual(found["rows"], [])
        self.assertIn("no BOM", found["missing"])

    def test_bom_is_compared_with_the_previous_revision(self):
        def line(parent, qty):
            return {"parent": parent, "parenttype": "PLM BOM", "component": "Q-A", "qty": qty,
                    "component_type": "PLM Item Revision"}

        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-P-" + r, "item_revision": "P-" + r, "state": "Draft",
             "lines": [Row(line("BOM-P-" + r, q))]} for r, q in (("A", 1), ("B", 4))]
        self.frappe.tables["PLM BOM Line"] = [line("BOM-P-A", 1), line("BOM-P-B", 4)]
        bom = self.api.get_bom("P-B")
        self.assertEqual(bom["previous"], "BOM-P-A")
        self.assertEqual([(l["component"], l["qty"], l["title"]) for l in bom["lines"]], [("Q-A", 4, "Pin")])
        self.assertIn("Q-A", " ".join(bom["changes"]))

    def test_item_lines_show_the_item_name_without_item_permission(self):
        line = {"parent": "BOM-P-B", "parenttype": "PLM BOM", "component": "SCREW-1", "qty": 4,
                "component_type": "Item"}
        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-P-B", "item_revision": "P-B", "state": "Draft", "lines": [Row(line)]}]
        self.frappe.tables["Item"] = [{"name": "SCREW-1", "item_name": "M4 screw"}]
        self.frappe.denied.add(("Item", "read"))
        self.assertEqual([l["title"] for l in self.api.get_bom("P-B")["lines"]], ["M4 screw"])

    def test_component_search_leaves_out_dead_revisions_and_the_part_itself(self):
        self.assertEqual([r["name"] for r in self.api.search_components("", item_revision="P-B")], ["Q-A"])

    def test_change_is_raised_from_the_draft_and_submitted_through_the_workflow(self):
        name = self.api.create_change("P-B", "Thicker", "Change", "cracks", submit="1")
        kind, doc = self.frappe.written[0]
        self.assertEqual((kind, doc.requested_by, doc.eco_type), ("insert", "me@example.com", "Change"))
        row = doc.affected_items[0]
        self.assertEqual((row.item_revision_from, row.item_revision_to), ("P-A", "P-B"))
        self.assertEqual(self.actions, [(name, "Submit for Approval")])

    def test_a_change_can_stay_a_draft(self):
        self.api.create_change("P-B", "Thicker", "Change", "cracks")
        self.assertEqual(self.actions, [])

    def test_a_draft_change_is_submitted_through_the_workflow(self):
        self.open_change("Draft")
        self.assertEqual(self.api.submit_change("E1"), "E1")
        self.assertEqual(self.actions, [("E1", "Submit for Approval")])

    def test_only_an_engineer_who_can_read_the_change_submits_it(self):
        self.open_change("Draft")
        self.frappe.denied.add(("PLM ECO", "read"))
        with self.assertRaises(self.frappe.PermissionError):
            self.api.submit_change("E1")
        self.frappe.denied.clear()
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.submit_change("E1")
        self.assertEqual(self.actions, [])

    def test_a_change_does_not_replace_a_revision_that_is_not_released(self):
        self.frappe.db.set_value("PLM Item Revision", "P-A", "state", "Obsolete")
        self.api.create_change("P-B", "Thicker", "Change", "cracks")
        row = self.frappe.written[0][1].affected_items[0]
        self.assertEqual((row.item_revision_from, row.item_revision_to), (None, "P-B"))

    def test_change_status_says_who_decided_what(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "title": "t", "state": "Rejected", "requested_by": "me@example.com",
             "affected_items": []}]
        self.frappe.tables["PLM ECO Approval"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "approver_role": "PLM Approver", "decision": "Rejected",
             "user": "ann@example.com", "comment": "too thin"}]
        change = self.api.get_change("E1")
        self.assertEqual(change["approvals"][0]["comment"], "too thin")
        self.assertEqual(change["rejection"], "ann@example.com: too thin")
        self.assertEqual(self.api.get_workbench()["ecos"][0]["rejection"], "ann@example.com: too thin")

    def test_sample_data_is_marked_on_the_part_the_bom_and_the_change(self):
        self.frappe.tables["PLM BOM"] = [
            {"name": "B1", "item_revision": "P-B", "state": "Draft", "quantity": 1, "lines": [], "is_sample": 1}]
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "title": "t", "state": "Draft", "affected_items": [], "is_sample": 1}]
        self.frappe.db.set_value("PLM Item Revision", "P-B", "is_sample", 1)
        self.assertEqual((self.api.get_part("P-B")["part"]["is_sample"], self.api.get_bom("P-B")["is_sample"],
                          self.api.get_change("E1")["eco"]["is_sample"]), (1, 1, 1))
        self.assertFalse(self.api.get_part("P-A")["part"]["is_sample"])
        self.assertFalse(self.api.get_bom("P-A")["is_sample"], "it has no BOM")

    def test_every_reader_role_opens_the_part_but_cannot_write(self):
        for role in ("PLM Approver", "PLM Viewer", "PLM Planner", "PLM Quality Manager",
                     "PLM Document Controller"):
            self.frappe.roles = [role]
            self.assertEqual(self.api.get_part("P-B")["part"]["name"], "P-B", role)
            self.assertIsNone(self.api.get_bom("P-B")["name"], role)
            for call in (lambda: self.api.save_part({"title": "x"}), lambda: self.api.save_bom("P-B", []),
                         self.api.search_components,
                         lambda: self.api.create_change("P-B", "t", "Change", "r")):
                with self.assertRaises(self.frappe.PermissionError, msg=role):
                    call()
        self.assertEqual(self.frappe.written, [])

    def test_a_reader_without_bom_access_gets_no_bom(self):
        self.frappe.roles = ["PLM Document Controller"]
        self.frappe.denied.add(("PLM BOM", "read"))
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "item_revision": "P-B", "state": "Draft"}]
        part = self.api.get_part("P-B")
        self.assertIsNone(part["bom"])
        self.assertIsNone(part["where_used"])
        self.assertEqual(self.api.get_bom("P-B")["lines"], [])

    def test_a_bom_the_reader_may_not_list_is_not_named(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "item_revision": "P-B", "state": "Draft"}]
        listed = self.frappe.get_list
        self.frappe.get_list = lambda doctype, **kw: [] if doctype == "PLM BOM" else listed(doctype, **kw)
        self.assertIsNone(self.api.get_part("P-B")["bom"])
        self.assertIsNone(self.api.get_bom("P-B")["name"])

    def test_part_says_where_it_is_used(self):
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "item_revision": "P-B", "state": "Draft"}]
        self.frappe.tables["PLM BOM Line"] = [
            {"parent": "BOM-P-B", "parenttype": "PLM BOM", "component": "Q-A",
             "component_type": "PLM Item Revision", "qty": 1}]
        self.assertEqual(self.api.get_part("Q-A")["where_used"],
                         [{"parent": "P-B", "title": "Plate", "state": "Draft", "level": 1}])

    def test_an_assembly_reached_by_two_routes_is_listed_once(self):
        parts = self.frappe.tables["PLM Item Revision"]
        parts += [dict(parts[0], name=name, title=name) for name in ("LEFT", "RIGHT", "WHOLE")]
        uses = {"LEFT": ["Q-A"], "RIGHT": ["Q-A"], "WHOLE": ["LEFT", "RIGHT"]}
        self.frappe.tables["PLM BOM"] = [{"name": "B-" + p, "item_revision": p, "state": "Draft"} for p in uses]
        self.frappe.tables["PLM BOM Line"] = [
            {"parent": "B-" + parent, "parenttype": "PLM BOM", "component": c,
             "component_type": "PLM Item Revision", "qty": 1} for parent, below in uses.items() for c in below]
        self.assertEqual([(r["parent"], r["level"]) for r in self.api.get_part("Q-A")["where_used"]],
                         [("LEFT", 1), ("RIGHT", 1), ("WHOLE", 2)])

    def test_every_role_that_opens_a_part_may_search_them(self):
        for role in self.api.READERS:
            self.frappe.roles = [role]
            self.assertIn("P-B", [r.name for r in self.api.search_parts("Plate")], role)

    def test_other_roles_are_refused(self):
        self.frappe.roles = ["PLM Supplier"]
        for call in (self.api.search_parts, lambda: self.api.get_part("P-B"),
                     lambda: self.api.save_part({"title": "x"}), lambda: self.api.get_bom("P-B"),
                     lambda: self.api.save_bom("P-B", []), self.api.search_components,
                     lambda: self.api.create_change("P-B", "t", "Change", "r"),
                     lambda: self.api.get_change("E1")):
            with self.assertRaises(self.frappe.PermissionError):
                call()


    def open_change(self, state):
        self.frappe.tables["PLM ECO"] = [{"name": "E1", "title": "t", "state": state, "affected_items": []}]
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "item_revision_to": "P-B"}]

    def test_a_draft_part_can_be_raised_with_one_of_the_change_types(self):
        options = self.api.get_change_options("P-B")
        self.assertTrue(options["can_raise"])
        self.assertIsNone(options["open_change"])
        self.assertEqual(options["types"], [{"label": "Change", "value": "Change"},
                                            {"label": "Deviation", "value": "Deviation"}])
        self.assertEqual(options["part"]["part_number"], "P")

    def test_a_type_that_nobody_else_can_approve_says_so_and_comes_last(self):
        self.frappe.session.user = "ann@x.com"
        self.frappe.tables.update({
            "PLM ECO Type Role": [{"parent": "Change", "parenttype": "PLM ECO Type", "role": "PLM Approver"},
                                  {"parent": "Deviation", "parenttype": "PLM ECO Type", "role": "PLM Manager"}],
            "Has Role": [{"role": role, "parent": user, "parenttype": "User"} for role, user in (
                ("PLM Approver", "ann@x.com"), ("PLM Manager", "bo@x.com"))],
            "User": [{"name": "ann@x.com", "enabled": 1}, {"name": "bo@x.com", "enabled": 1}]})
        self.assertEqual(self.api.get_change_options("P-B")["types"], [
            {"value": "Deviation", "label": "Deviation"},
            {"value": "Change", "label": "Change (nobody else can approve it yet: PLM Approver)"}])

    def test_in_practice_mode_the_author_counts_for_a_sample_part_only(self):
        self.frappe.session.user = "ann@x.com"
        self.frappe.tables.update({
            "PLM ECO Type Role": [{"parent": "Change", "parenttype": "PLM ECO Type", "role": "PLM Approver"}],
            "Has Role": [{"role": "PLM Approver", "parent": "ann@x.com", "parenttype": "User"}],
            "User": [{"name": "ann@x.com", "enabled": 1}]})
        revisions = [r for r in self.frappe.tables["PLM Item Revision"] if r["part_number"] == "P"]
        for on, sample, warned in ((1, 1, False), (0, 1, True), (1, 0, True)):
            self.frappe.singles[("PLM Settings", "practice_mode")] = on
            for revision in revisions:
                revision["is_sample"] = sample
            with self.subTest(practice=on, sample=sample):
                labels = {t["value"]: t["label"] for t in self.api.get_change_options("P-B")["types"]}
                self.assertEqual("nobody else" in labels["Change"], warned)

    def test_a_released_part_cannot_be_raised(self):
        self.assertFalse(self.api.get_change_options("P-A")["can_raise"])

    def test_a_part_already_on_an_open_change_points_to_it(self):
        self.open_change("In Approval")
        options = self.api.get_change_options("P-B")
        self.assertEqual((options["can_raise"], options["open_change"]), (False, "E1"))
        with self.assertRaises(self.frappe.ValidationError):
            self.api.create_change("P-B", "Again", "Change", "cracks")
        self.assertEqual(self.frappe.written, [])

    def test_a_rejected_or_cancelled_change_does_not_block_a_new_one(self):
        for state in ("Rejected", "Cancelled"):
            self.open_change(state)
            self.assertTrue(self.api.get_change_options("P-B")["can_raise"], state)

    def test_only_a_draft_change_offers_submission(self):
        for state, offered in (("Draft", True), ("In Approval", False)):
            self.open_change(state)
            self.assertEqual(self.api.get_change("E1")["can_submit"], offered, state)

    def test_a_draft_part_says_what_comes_next_to_an_engineer(self):
        self.assertEqual(self.api.get_part("P-B")["next_step"], "Add a BOM")
        self.assertIsNone(self.api.get_part("P-A")["next_step"])
        self.frappe.roles = ["PLM Viewer"]
        self.assertIsNone(self.api.get_part("P-B")["next_step"])

    def test_the_part_page_offers_a_change_to_an_engineer_on_a_draft_only(self):
        self.assertTrue(self.api.get_part("P-B")["can_raise_change"])
        self.assertFalse(self.api.get_part("P-A")["can_raise_change"])
        self.frappe.roles = ["PLM Viewer"]
        self.assertFalse(self.api.get_part("P-B")["can_raise_change"])

    def test_the_part_page_offers_no_edit_while_a_submitted_change_releases_the_part(self):
        for state, offered in (("Draft", True), ("In Approval", False), ("Approved", False), ("Rejected", True)):
            self.open_change(state)
            part = self.api.get_part("P-B")
            self.assertEqual(part["can_raise_change"], offered, state)
            self.assertTrue(part["next_step"], state)


if __name__ == "__main__":
    unittest.main()
