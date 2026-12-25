# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Sample data: its mark, and a removal that leaves company records alone."""
import types
import sys
import unittest
from unittest import mock

from chatnext_plm.demo import synthetic
from chatnext_plm.logic import samples as logic
from tests.fake_frappe import FrappeTest, Row

PART, BOM, OWN = ("PLM Item Revision", "S-A"), ("PLM BOM", "BOM-S"), ("PLM BOM", "BOM-OWN")
ASSEMBLY, ITEM = ("PLM Item Revision", "S-B"), ("Item", "S")


class TestKept(unittest.TestCase):
    def test_samples_that_use_each_other_can_all_go(self):
        self.assertEqual(logic.kept({PART, BOM}, {PART: [BOM], BOM: [PART]}), {})

    def test_a_company_record_keeps_what_it_uses(self):
        self.assertEqual(logic.kept({PART, BOM}, {PART: [BOM, OWN]}), {PART: OWN})

    def test_a_kept_sample_keeps_what_it_uses_itself(self):
        # The company BOM uses the assembly, whose sample BOM uses the part.
        uses = {ASSEMBLY: [BOM, OWN], BOM: [ASSEMBLY], PART: [BOM]}
        self.assertEqual(logic.kept({PART, BOM, ASSEMBLY}, uses), {ASSEMBLY: OWN, BOM: ASSEMBLY, PART: BOM})

    def test_a_sample_that_holds_a_company_record_stays_with_all_it_uses(self):
        uses = {ASSEMBLY: [BOM], PART: [BOM]}
        self.assertEqual(logic.kept({PART, BOM, ASSEMBLY}, uses, {BOM: [OWN]}),
                         {BOM: OWN, ASSEMBLY: BOM, PART: BOM})


class TestRemovalOrder(unittest.TestCase):
    def test_users_go_before_what_they_use(self):
        order = logic.removal_order({PART, BOM, ASSEMBLY}, {PART: [BOM], BOM: [ASSEMBLY]})
        self.assertEqual(order, [ASSEMBLY, BOM, PART])

    def test_a_circle_does_not_stop_it(self):
        order = logic.removal_order({PART, BOM}, {PART: [BOM], BOM: [PART]})
        self.assertEqual(sorted(order), [BOM, PART])

    def test_a_kept_user_is_not_in_the_order(self):
        self.assertEqual(logic.removal_order({PART}, {PART: [OWN]}), [PART])


class SamplesTest(FrappeTest):
    def setUp(self):
        super().setUp()
        self.links, self.deleted, self.cancelled = {}, [], []
        self.metas = {}
        self.frappe.utils.cint = lambda value: int(value or 0)
        self.frappe.DoesNotExistError = type("DoesNotExistError", (Exception,), {})
        self.frappe.get_meta = lambda name: self.metas.get(name) or Row(issingle=0, istable=0)
        self.frappe.db.get_singles_dict = lambda name: self.frappe.singles.get(name, {})
        self.frappe.db.delete = self.delete_rows
        self.frappe.db.get_values = lambda *args, **options: []
        self.frappe.delete_doc = lambda doctype, name, **options: self.deleted.append((doctype, name, options))
        self.stub("frappe.model.rename_doc", get_link_fields=lambda doctype: [
            {"parent": parent, "fieldname": field} for parent, field in self.links.get(doctype, [])])
        self.stub("frappe.model.dynamic_links", get_dynamic_link_map=lambda: {})
        self.stub("frappe.workflow.doctype.workflow_action.workflow_action",
                  clear_workflow_actions=lambda doctype, name: None)
        self.samples = self.load("samples")

    def stub(self, path, **values):
        parts = path.split(".")
        for size in range(2, len(parts) + 1):
            name = ".".join(parts[:size])
            sys.modules.setdefault(name, types.ModuleType(name))
        vars(sys.modules[path]).update(values)

    def delete_rows(self, doctype, filters):
        gone = self.frappe._select(doctype, filters)
        self.frappe.tables[doctype] = [r for r in self.frappe.tables.get(doctype, []) if r not in gone]

    def part(self, name, **values):
        self.frappe.tables.setdefault("PLM Item Revision", []).append(
            {"name": name, "part_number": name[:-2], "is_sample": 1, **values})


class TestMark(SamplesTest):
    def save(self, mark, before=None):
        doc = Row(is_sample=mark, get_doc_before_save=lambda: before)
        self.samples.protect_mark(doc)

    def test_nobody_marks_or_unmarks_a_record(self):
        for mark, before in ((1, None), (1, Row(is_sample=0)), (0, Row(is_sample=1))):
            with self.subTest(mark=mark, before=before), self.assertRaises(self.frappe.PermissionError):
                self.save(mark, before)

    def test_other_changes_pass(self):
        for mark, before in ((0, None), (None, None), (1, Row(is_sample=1)), (0, Row(is_sample=None))):
            with self.subTest(mark=mark, before=before):
                self.save(mark, before)

    def test_the_loader_marks_and_its_permission_ends_with_the_load(self):
        with synthetic._loading(self.frappe):
            self.save(1)
        with self.assertRaises(self.frappe.PermissionError):
            self.save(1)

    def test_every_doctype_of_the_loader_has_the_guard_and_the_field(self):
        import json
        import pathlib

        app = pathlib.Path(synthetic.__file__).resolve().parents[1]
        hooks = {}
        exec((app / "hooks.py").read_text(), hooks)
        self.assertEqual(set(self.samples.DOCTYPES), set(synthetic.build_dataset()))
        for doctype in self.samples.DOCTYPES:
            with self.subTest(doctype=doctype):
                self.assertIn("chatnext_plm.samples.protect_mark", hooks["doc_events"][doctype]["before_validate"])
                folder = doctype.lower().replace(" ", "_")
                path = app / "chatnext_plm" / "doctype" / folder / (folder + ".json")
                field, = [f for f in json.loads(path.read_text())["fields"] if f["fieldname"] == "is_sample"]
                self.assertTrue(field["read_only"] and field["no_copy"])


class TestLoad(SamplesTest):
    def test_the_status_counts_company_parts_once(self):
        for name in ("OWN-A", "OWN-B"):
            self.part(name, is_sample=0)
        self.part("SAMPLE-0001-A")
        self.assertEqual(self.samples.status(), {"sample_records": 1, "own_parts": 1})

    def refused(self):
        with mock.patch.object(synthetic, "load") as load, self.assertRaises(self.frappe.ValidationError):
            self.samples.load()
        load.assert_not_called()

    def test_a_company_record_with_a_sample_name_stops_the_load(self):
        self.part("SAMPLE-0001-A", is_sample=0)
        self.refused()

    def test_an_item_with_a_sample_number_stops_the_load(self):
        self.frappe.tables["Item"] = [{"name": "SAMPLE-0001"}]
        self.refused()

    def test_released_samples_go_to_erpnext_also_when_loaded_again(self):
        self.frappe.tables["Item"] = [{"name": "SAMPLE-0001"}]
        self.part("SAMPLE-0001-B", state="Released", sync_status="Synced", erpnext_item="SAMPLE-0001")
        self.part("SAMPLE-0002-A", state="Released", sync_status="Not Synced")
        self.part("SAMPLE-0001-C", state="Draft", sync_status="Not Synced")
        with mock.patch.object(synthetic, "load", return_value={}), \
                mock.patch.object(synthetic, "attach_models", return_value=0), \
                mock.patch.object(self.samples.triggers, "queue_release_sync") as queue:
            self.samples.load()
        queue.assert_called_once_with(items=["SAMPLE-0002-A"], boms=[])


class TestRemove(SamplesTest):
    def setUp(self):
        super().setUp()
        self.part("SAMPLE-0001-A", erpnext_item="SAMPLE-0001")
        self.part("OWN-A", is_sample=0, erpnext_item="OWN")
        self.frappe.tables["Item"] = [{"name": "SAMPLE-0001"}, {"name": "OWN"}]
        self.links = {"Item": [("PLM Item Revision", "erpnext_item")]}

    def kept(self):
        return {(row["doctype"], row["name"]): row["reason"] for row in self.samples.preview_removal()["kept"]}

    def test_only_marked_records_and_their_items_go(self):
        report = self.samples.remove()
        self.assertEqual(report, {"removed": {"PLM Item Revision": 1, "Item": 1}, "kept": []})
        self.assertEqual([row[:2] for row in self.deleted],
                         [("PLM Item Revision", "SAMPLE-0001-A"), ("Item", "SAMPLE-0001")])
        # ERPNext cleans up after its Item; the on_trash rules of PLM are for company records.
        self.assertEqual([row[2]["ignore_on_trash"] for row in self.deleted], [True, False])

    def test_a_removal_during_the_sync_waits_and_takes_what_the_sync_made(self):
        revision, order = self.frappe.tables["PLM Item Revision"][0], []
        self.frappe.tables["Item"], revision["erpnext_item"] = [], None
        self.frappe.db.commit = lambda: order.append("commit")

        def lock(doctype, filters, field, for_update=False):
            # The sync has this record: the lock is granted after it has made the Item.
            order.append((doctype, filters["name"][1], for_update))
            self.frappe.tables["Item"], revision["erpnext_item"] = [{"name": "SAMPLE-0001"}], "SAMPLE-0001"

        self.frappe.db.get_values = lock
        self.assertEqual(self.samples.remove()["removed"], {"PLM Item Revision": 1, "Item": 1})
        # Without the commit first, the reads after the lock would not see the new Item.
        self.assertEqual(order, ["commit", ("PLM Item Revision", ["SAMPLE-0001-A"], True)])

    def test_the_preview_changes_nothing(self):
        self.samples.preview_removal()
        self.assertEqual(self.deleted, [])

    def test_an_item_with_stock_stays_with_its_part(self):
        self.links["Item"].append(("Stock Ledger Entry", "item_code"))
        self.links["PLM Item Revision"] = [("Item", "plm_item_revision")]
        self.frappe.tables["Item"][0]["plm_item_revision"] = "SAMPLE-0001-A"
        self.frappe.tables["Stock Ledger Entry"] = [{"name": "SLE-1", "item_code": "SAMPLE-0001"}]
        self.assertEqual(self.kept(), {("Item", "SAMPLE-0001"): "Stock Ledger Entry SLE-1 uses it",
                                       ("PLM Item Revision", "SAMPLE-0001-A"): "Item SAMPLE-0001 uses it"})

    def test_a_line_names_the_record_it_is_in(self):
        self.metas["PLM BOM Line"] = Row(istable=1)
        self.links["PLM Item Revision"] = [("PLM BOM Line", "component")]
        self.frappe.tables["PLM BOM Line"] = [{"name": "x", "component": "SAMPLE-0001-A",
                                               "parenttype": "PLM BOM", "parent": "BOM-OWN"}]
        self.assertEqual(self.kept()["PLM Item Revision", "SAMPLE-0001-A"], "PLM BOM BOM-OWN uses it")

    def test_a_sample_with_a_company_record_in_it_stays(self):
        line = {"PLM ECO": "PLM ECO Item", "PLM BOM": "PLM BOM Line", "PLM Item Revision": "PLM Document Link"}
        cases = [
            ("PLM ECO", {"item_revision_to": "OWN-A"}, "PLM Item Revision OWN-A"),
            ("PLM ECO", {"item_revision_from": "OWN-A"}, "PLM Item Revision OWN-A"),
            ("PLM ECO", {"bom_to": "BOM-OWN"}, "PLM BOM BOM-OWN"),
            ("PLM BOM", {"component_type": "PLM Item Revision", "component": "OWN-A"}, "PLM Item Revision OWN-A"),
            ("PLM BOM", {"component_type": "Item", "component": "OWN"}, "Item OWN"),
            ("PLM Item Revision", {"document": "DOC-OWN"}, "PLM Document DOC-OWN")]
        for doctype, link, named in cases:
            with self.subTest(doctype=doctype, link=link):
                self.frappe.tables = {
                    doctype: [{"name": "S", "is_sample": 1}],
                    line[doctype]: [{"name": "x", "parenttype": doctype, "parent": "S", **link}]}
                self.assertEqual(self.kept(), {(doctype, "S"): "It contains your record %s" % named})
                self.samples.remove()
                self.assertEqual(self.deleted, [])

    def test_a_sample_that_follows_from_a_company_record_stays(self):
        for doctype, field, target in (("PLM ECO", "source_ecr", "PLM ECR"),
                                       ("PLM BOM", "item_revision", "PLM Item Revision"),
                                       ("PLM Document", "supersedes", "PLM Document")):
            with self.subTest(doctype=doctype):
                self.frappe.tables = {doctype: [{"name": "S", "is_sample": 1, field: "OWN-1"}]}
                self.assertEqual(self.kept(), {(doctype, "S"): "It contains your record %s OWN-1" % target})

    def test_samples_that_contain_only_samples_go(self):
        self.frappe.tables["PLM ECO"] = [{"name": "S", "is_sample": 1}]
        self.frappe.tables["PLM ECO Item"] = [{"name": "x", "parenttype": "PLM ECO", "parent": "S",
                                               "item_revision_to": "SAMPLE-0001-A", "bom_to": None}]
        self.frappe.tables["PLM BOM"] = [{"name": "B", "is_sample": 1, "item_revision": "SAMPLE-0001-A"}]
        self.frappe.tables["PLM BOM Line"] = [{"name": "y", "parenttype": "PLM BOM", "parent": "B",
                                               "component_type": "Item", "component": "SAMPLE-0001"}]
        self.assertEqual(self.kept(), {})

    def test_every_link_from_a_sample_to_a_company_record_is_checked(self):
        import json
        import pathlib

        root = pathlib.Path(synthetic.__file__).resolve().parents[1] / "chatnext_plm" / "doctype"
        company = {"PLM ECO", "PLM ECR", "PLM BOM", "PLM Item Revision", "PLM Document"}
        found = set()

        def walk(holder, doctype):
            folder = doctype.lower().replace(" ", "_")
            for field in json.loads((root / folder / (folder + ".json")).read_text())["fields"]:
                if field["fieldtype"] == "Table":
                    walk(holder, field["options"])
                elif field["fieldtype"] == "Dynamic Link" or (
                        field["fieldtype"] == "Link" and field["options"] in company):
                    found.add((holder, doctype, field["fieldname"]))

        for doctype in self.samples.DOCTYPES:
            walk(doctype, doctype)
        self.assertEqual(found, {(holder, table, field) for holder, table, field, target in self.samples.CONTENTS})

    def test_a_settings_page_keeps_what_it_names(self):
        self.metas["Shop Settings"] = Row(issingle=1)
        self.links["Item"].append(("Shop Settings", "default_item"))
        self.assertEqual(self.kept(), {})
        self.frappe.singles["Shop Settings"] = {"default_item": "SAMPLE-0001"}
        self.assertIn(("Item", "SAMPLE-0001"), self.kept())

    def test_a_file_a_person_added_keeps_the_record(self):
        file = {"attached_to_doctype": "PLM Item Revision", "attached_to_name": "SAMPLE-0001-A"}
        self.frappe.tables["File"] = [
            {**file, "name": "f1", "file_url": "/model.glb", "attached_to_field": synthetic.FILE_MARK},
            # Frappe attaches the same file again when it is checked in.
            {**file, "name": "f2", "file_url": "/model.glb", "attached_to_field": "file"}]
        self.assertEqual(self.kept(), {})
        self.frappe.tables["File"].append({**file, "name": "f3", "file_url": "/note.txt", "file_name": "note.txt"})
        self.assertEqual(self.kept()["PLM Item Revision", "SAMPLE-0001-A"], "A file was added to it: note.txt")

    def test_records_frappe_makes_itself_do_not_count(self):
        self.links["Item"].append(("Bin", "item_code"))
        self.frappe.tables["Bin"] = [{"name": "b", "item_code": "SAMPLE-0001"}]
        self.assertEqual(self.kept(), {})

    def test_the_item_guard_lets_only_this_removal_through(self):
        flags = []
        self.frappe.delete_doc = lambda *args, **options: flags.append(self.frappe.flags.get("in_plm_sync"))
        self.samples.remove()
        self.assertEqual(flags, [True, True])
        self.assertFalse(self.frappe.flags.get("in_plm_sync"))


class TestApi(FrappeTest):
    def test_only_setup_roles_get_through(self):
        asked = []

        def only_for(roles):
            asked.append(tuple(roles))
            raise self.frappe.PermissionError

        self.frappe.only_for = only_for
        self.frappe.utils.cint = int
        api = self.load("api.samples")
        for method in (api.get_sample_status, api.load_sample_data, api.preview_removal, api.remove_sample_data):
            with self.subTest(method=method.__name__), self.assertRaises(self.frappe.PermissionError):
                method()
        self.assertEqual(set(asked), {("PLM Administrator", "System Manager")})


if __name__ == "__main__":
    unittest.main()
