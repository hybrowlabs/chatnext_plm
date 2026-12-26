# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""What a release queues for ERPNext, and in which order the batch runs."""

from unittest import mock

from tests.fake_frappe import FrappeTest, Row

REVISION, BOM = "PLM Item Revision", "PLM BOM"


class Saved(Row):
    def __init__(self, doctype, before, **values):
        super().__init__(values)
        self.__dict__["doctype"] = doctype
        self.__dict__["before"] = before

    def get_doc_before_save(self):
        return Row(state=self.__dict__["before"])


class TestReleaseTriggers(FrappeTest):
    def setUp(self):
        super().setUp()
        self.setting = None
        self.frappe.db.get_single_value = lambda doctype, field: self.setting
        self.frappe.set_user = lambda user: None
        self.frappe.tables = {
            REVISION: [{"name": "P-A", "state": "Released"}, {"name": "D-A", "state": "Draft"}],
            BOM: [{"name": "B-TOP", "item_revision": "P-A", "lines": [{"component": "S-A"}]},
                  {"name": "B-SUB", "item_revision": "S-A", "lines": [{"component": "R-A"}]}],
        }
        sys_modules_name = "chatnext_plm.integration.triggers"
        import sys
        sys.modules.pop(sys_modules_name, None)
        self.triggers = self.load("integration.triggers")

    def queued(self):
        return [{k: job[k] for k in ("items", "boms", "obsolete")} for job in self.frappe.enqueued]

    def status(self, doctype, name):
        return self.frappe.db.get_value(doctype, name, "sync_status")

    def test_releasing_a_revision_queues_it_after_commit(self):
        self.triggers.on_state_change(Saved(REVISION, "In Review", name="P-A", state="Released"))
        self.assertEqual(self.queued(), [{"items": ["P-A"], "boms": [], "obsolete": []}])
        self.assertTrue(self.frappe.enqueued[0]["enqueue_after_commit"])
        self.assertEqual(self.status(REVISION, "P-A"), "Queued")

    def test_releasing_a_bom_also_queues_its_released_unsynced_parent(self):
        self.triggers.on_state_change(Saved(BOM, "In Review", name="B-TOP", item_revision="P-A", state="Released"))
        self.assertEqual(self.queued(), [{"items": ["P-A"], "boms": ["B-TOP"], "obsolete": []}])

    def test_releasing_a_bom_leaves_an_unreleased_parent_alone(self):
        self.triggers.on_state_change(Saved(BOM, "In Review", name="B-TOP", item_revision="D-A", state="Released"))
        self.assertEqual(self.queued(), [{"items": [], "boms": ["B-TOP"], "obsolete": []}])
        self.assertIsNone(self.status(REVISION, "D-A"))

    def test_releasing_a_revision_takes_its_waiting_boms_along(self):
        self.frappe.tables[BOM] += [
            {"name": "B-WAITS", "item_revision": "P-A", "state": "Released", "sync_status": "Failed",
             "sync_attempts": 5, "sync_error": "no Item"},
            {"name": "B-DONE", "item_revision": "P-A", "state": "Released", "sync_status": "Synced"},
            {"name": "B-OFF", "item_revision": "P-A", "state": "Released", "sync_status": "Not Synced"},
            {"name": "B-DRAFT", "item_revision": "P-A", "state": "Draft", "sync_status": "Failed"},
            {"name": "B-OTHER", "item_revision": "S-A", "state": "Released", "sync_status": "Failed"}]
        self.triggers.on_state_change(Saved(REVISION, "In Review", name="P-A", state="Released"))
        self.assertEqual(self.queued(), [{"items": ["P-A"], "boms": ["B-WAITS"], "obsolete": []}])
        self.assertEqual(self.status(BOM, "B-WAITS"), "Queued")

    def test_a_waiting_bom_that_is_released_too_is_queued_once(self):
        self.frappe.tables[BOM][0].update(state="Released", sync_status="Queued")
        self.triggers.queue_release_sync(items=["P-A"], boms=["B-TOP"])
        self.assertEqual(self.queued()[0]["boms"], ["B-TOP"])

    def test_a_retired_record_gets_all_its_retries_again(self):
        from chatnext_plm.logic import sync_queue
        self.frappe.tables[REVISION][0].update(sync_status="Failed", sync_attempts=5)
        self.frappe.tables[BOM][0].update(erpnext_bom="BOM-1", sync_status="Failed", sync_attempts=5)
        self.triggers.on_state_change(Saved(REVISION, "Released", name="P-A", state="Obsolete"))
        self.triggers.on_state_change(
            Saved(BOM, "Released", name="B-TOP", item_revision="P-A", state="Obsolete", erpnext_bom="BOM-1"))
        for record in (self.frappe.tables[REVISION][0], self.frappe.tables[BOM][0]):
            self.assertTrue(sync_queue.is_due(record["sync_status"], record["sync_attempts"], None, None))

    def test_an_eco_queues_a_retired_bom_but_not_a_draft_one(self):
        self.frappe.tables[BOM] += [{"name": "B-OLD", "state": "Obsolete"}, {"name": "B-DRAFT", "state": "Draft"}]
        rows = [{"bom_from": "B-OLD"}, {"bom_from": "B-DRAFT"}]
        self.triggers.on_eco_release(Row(affected_items=[Row(as_dict=lambda row=row: row) for row in rows]))
        self.assertEqual(self.queued(), [{"items": [], "boms": ["B-OLD"], "obsolete": []}])

    def test_an_eco_queues_the_bom_it_releases(self):
        self.frappe.tables[BOM] += [{"name": "B-NEW", "state": "Released"}, {"name": "B-OLD", "state": "Obsolete"}]
        row = {"item_revision_from": "P-0", "item_revision_to": "P-A", "bom_from": "B-OLD", "bom_to": "B-NEW"}
        self.triggers.on_eco_release(Row(affected_items=[Row(as_dict=lambda: row)]))
        self.assertEqual(self.queued(), [{"items": ["P-A"], "boms": ["B-NEW"], "obsolete": ["P-0"]}])

    def test_a_retired_revision_is_queued_by_itself(self):
        self.triggers.on_state_change(Saved(REVISION, "Released", name="P-A", state="Obsolete"))
        self.assertEqual(self.queued(), [{"items": [], "boms": [], "obsolete": ["P-A"]}])

    def test_releasing_a_bom_leaves_a_parent_that_has_its_item_alone(self):
        self.frappe.tables[REVISION][0].update(erpnext_item="P", sync_status="Synced")
        self.triggers.on_state_change(Saved(BOM, "In Review", name="B-TOP", item_revision="P-A", state="Released"))
        self.assertEqual(self.queued(), [{"items": [], "boms": ["B-TOP"], "obsolete": []}])
        self.assertEqual(self.status(REVISION, "P-A"), "Synced")

    def test_adopting_existing_records_queues_nothing(self):
        self.frappe.flags["plm_adopting"] = True
        self.triggers.on_state_change(Saved(REVISION, "In Review", name="P-A", state="Released"))
        self.assertEqual(self.frappe.enqueued, [])

    def test_the_switch_in_settings_stops_queueing(self):
        self.setting = 0
        self.triggers.queue_release_sync(items=["P-A"])
        self.assertEqual(self.frappe.enqueued, [])
        self.assertIsNone(self.status(REVISION, "P-A"))

    def test_sync_writes_do_not_retrigger(self):
        self.frappe.flags["in_plm_sync"] = True
        self.triggers.on_state_change(Saved(REVISION, "In Review", name="P-A", state="Released"))
        self.assertEqual(self.frappe.enqueued, [])

    def test_batch_runs_items_then_sub_assemblies_then_obsoletions(self):
        ran = []
        self.frappe.tables[REVISION].append({"name": "O-A", "state": "Obsolete"})
        jobs = self.load("sync_jobs")
        self.frappe.utils.now_datetime = lambda: None
        self.frappe.get_doc = lambda doctype, name: Row(
            as_dict=lambda: next(dict(r) for r in self.frappe.tables[BOM] if r["name"] == name))
        with mock.patch.object(jobs, "run_one", lambda doctype, name: ran.append(name)):
            # GONE stands for sample data removed while the job was waiting.
            self.triggers.run_release_batch(items=["P-A", "GONE"], boms=["B-TOP", "GONE", "B-SUB"],
                                            obsolete=["O-A"])
        self.assertEqual(ran, ["P-A", "B-SUB", "B-TOP", "O-A"])

    def test_retired_boms_come_last_from_the_top_down_and_lose_their_default_first(self):
        self.frappe.tables[BOM] += [
            {"name": "O-TOP", "item_revision": "T-0", "state": "Obsolete", "erpnext_bom": "ERP-T",
             "lines": [{"component": "S-0"}]},
            {"name": "O-SUB", "item_revision": "S-0", "state": "Obsolete", "erpnext_bom": "ERP-S", "lines": []},
            {"name": "O-NONE", "item_revision": "N-0", "state": "Obsolete", "lines": []}]
        self.frappe.tables["BOM"] = [{"name": "ERP-T", "item": "T", "docstatus": 1, "is_default": 1},
                                     {"name": "ERP-S", "item": "S", "docstatus": 1, "is_default": 1}]
        self.frappe.tables["Item"] = [{"name": "T", "default_bom": "ERP-T"}, {"name": "S", "default_bom": "ERP-S"}]
        self.frappe.get_doc = lambda doctype, name: Row(
            as_dict=lambda: next(dict(r) for r in self.frappe.tables[BOM] if r["name"] == name))
        ran = []

        def run(doctype, name):
            ran.append(name)
            self.assertEqual([item["default_bom"] for item in self.frappe.tables["Item"]], [None, None])

        with mock.patch.object(self.load("sync_jobs"), "run_one", run):
            self.triggers.run_release_batch(boms=["O-SUB", "O-TOP", "O-NONE", "B-TOP", "B-SUB"])
        self.assertEqual(ran[:2], ["B-SUB", "B-TOP"])
        self.assertLess(ran.index("O-TOP"), ran.index("O-SUB"))
        self.assertEqual(sorted(ran[2:]), ["O-NONE", "O-SUB", "O-TOP"])

    def test_templates_sync_before_their_variants(self):
        self.frappe.tables[REVISION] = [{"name": "T-R-A", "variant_of": "T"},
                                        {"name": "T-A", "variant_of": None}]
        from chatnext_plm import sync_jobs
        with mock.patch.object(sync_jobs, "run_one") as run:
            self.triggers.run_release_batch(items=["T-R-A", "T-A"])
        self.assertEqual([c.args[1] for c in run.call_args_list], ["T-A", "T-R-A"])
