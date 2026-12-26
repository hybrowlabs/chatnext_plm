# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""One background run adopts a whole catalogue in batches, and can be started again."""

import importlib
import json
import sys
import types
import unittest
from unittest import mock

from tests.test_adopt_api import Row, fake_frappe

RUN = "PLM Adoption Run"
JOB_ID = "plm_adopt_catalogue"
MODULES = ("adoption_run", "adopt", "guards")


class Run(Row):
    """A stored run; db_set also records what was saved."""

    def __deepcopy__(self, memo):
        return self  # its saves are committed, so a savepoint never takes them back

    def db_set(self, values, notify=False, commit=False):
        self.update(values)
        self.saves.append(dict(values))


def catalogue(items):
    return {
        "Item": [{"item_code": "I-%03d" % n, "name": "I-%03d" % n, "item_group": "Bought", "stock_uom": "Nos"}
                 for n in range(items)] + [{"item_code": "FG", "name": "FG", "item_group": "Made", "stock_uom": "Nos"}],
        "BOM": [{"name": "ERP-BOM-1", "item": "FG", "docstatus": 1, "is_active": 1, "is_default": 1, "quantity": 1}],
        "BOM Item": [{"parent": "ERP-BOM-1", "parenttype": "BOM", "item_code": "I-000", "qty": 2, "uom": "Nos"}],
        RUN: [],
    }


class TestAdoptionRun(unittest.TestCase):
    def setUp(self):
        self.tables = catalogue(5)
        self.frappe = fake_frappe(self.tables)
        self.files, self.enqueued, self.csv = [], [], []
        self._extend(self.frappe)
        csvutils = types.ModuleType("frappe.utils.csvutils")
        csvutils.to_csv = lambda rows: rows
        csvutils.build_csv_response = lambda rows, name: self.csv.append(rows)
        modules = {"frappe": self.frappe, "frappe.utils.background_jobs": self.frappe.background,
                   "frappe.utils.csvutils": csvutils}
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        for name in MODULES:
            sys.modules.pop("chatnext_plm.integration." + name, None)
        self.api = importlib.import_module("chatnext_plm.integration.adoption_run")
        self.api.BATCH = 2

    def _extend(self, frappe):
        plain = frappe.get_doc

        def get_doc(data, name=None, for_update=False):
            if name:
                return next(run for run in self.tables[RUN] if run["name"] == name)
            if data["doctype"] == RUN:
                run = Run(data, name="ADOPT-%d" % (len(self.tables[RUN]) + 1), saves=[])
                run.saves = run["saves"]
                self.tables[RUN].append(run)
                return types.SimpleNamespace(insert=lambda **kw: run)
            if data["doctype"] == "File":
                self.files.append(data)
                return types.SimpleNamespace(insert=lambda **kw: Row(file_url="/private/files/x.csv"))
            return plain(data)

        def throw(message, exc=None):
            raise (exc or frappe.ValidationError)(message)

        def enqueue(method, job_id, name, **kw):
            self.enqueued.append((method, name, kw))
            frappe.jobs.add(job_id)

        frappe.get_doc, frappe.throw, frappe.enqueue = get_doc, throw, enqueue
        frappe.parse_json = lambda value: json.loads(value) if isinstance(value, str) else value
        frappe.log_error = lambda **kw: None
        frappe.db.get_descendants = lambda doctype, name: {"All": ["Bought", "Made"]}.get(name, [])

    def run_job(self, **selection):
        name = self.api.start(**selection)
        try:
            self.api.execute(name)
        finally:
            self.frappe.jobs.clear()
        return next(run for run in self.tables[RUN] if run["name"] == name)

    def adopted(self):
        return sorted(row["name"] for row in self.tables.get("PLM Item Revision", []))

    def test_one_run_adopts_everything_in_batches(self):
        run = self.run_job()
        self.assertEqual((run["status"], run["parts_adopted"], run["boms_adopted"]), ("Completed", 6, 1))
        self.assertEqual([save["parts_adopted"] for save in run["saves"] if "parts_adopted" in save], [2, 4, 6])
        progress = [save["progress"] for save in run["saves"] if "progress" in save]
        self.assertEqual(progress, sorted(progress))
        self.assertEqual((progress[-1], len(self.adopted())), (100, 6))

    def test_it_waits_on_the_long_queue_once(self):
        self.api.start()
        method, name, options = self.enqueued[0]
        self.assertEqual((method, name), ("chatnext_plm.integration.adoption_run.execute", "ADOPT-1"))
        self.assertEqual(options["queue"], "long")
        self.assertTrue(options["deduplicate"] and options["enqueue_after_commit"])

    def test_a_second_run_cannot_start_while_one_is_active(self):
        self.api.start()
        with self.assertRaisesRegex(self.frappe.ValidationError, "still running"):
            self.api.start()
        self.assertEqual(len(self.tables[RUN]), 1)

    def test_a_job_that_is_delivered_twice_runs_once(self):
        run = self.run_job()
        saves = len(run["saves"])
        self.api.execute(run["name"])
        self.assertEqual(len(run["saves"]), saves)

    def test_a_stopped_run_keeps_its_batches_and_the_next_one_does_the_rest(self):
        self.frappe.refuse = {"I-003-A": RuntimeError("Lost connection")}
        with self.assertRaises(RuntimeError):
            self.run_job()
        run = self.tables[RUN][0]
        self.assertEqual((run["status"], run["message"]), ("Stopped", "Lost connection"))
        self.assertFalse(any(self.frappe.flags.values()))
        kept = self.adopted()
        self.assertIn("I-001-A", kept)
        self.frappe.refuse = {}
        self.assertEqual(self.run_job()["status"], "Completed")
        self.assertEqual(self.adopted(), ["FG-A"] + ["I-%03d-A" % n for n in range(5)])

    def test_a_run_whose_worker_was_killed_does_not_block_the_next(self):
        self.api.start()
        self.frappe.jobs.clear()
        self.api.start()
        self.assertEqual([run["status"] for run in self.tables[RUN]], ["Stopped", "Queued"])

    def test_a_refused_record_is_skipped_and_listed(self):
        self.frappe.refuse = {"I-003-A": self.frappe.ValidationError("Too long")}
        run = self.run_job()
        self.assertEqual((run["status"], run["parts_adopted"], run["skipped"]), ("Completed", 5, 1))
        self.assertEqual(run["skipped_file"], "/private/files/x.csv")
        self.assertEqual((self.files[0]["is_private"], self.files[0]["attached_to_name"]), (1, run["name"]))
        self.assertEqual(self.files[0]["content"][1][:3], ["Item", "I-003", "Too long"])

    def test_a_wrongly_shaped_selection_is_refused_before_anything_starts(self):
        for method in (self.api.preview, self.api.download_skipped, self.api.start):
            for wrong in ({"item_groups": "Bought"}, {"item_groups": '""'}, {"item_groups": '{"Bought": 1}'},
                          {"item_groups": "[1]"}, {"include_subgroups": "all"}):
                with self.subTest(method.__name__, **wrong), self.assertRaisesRegex(Exception, "Expected a "):
                    method(**wrong)
        self.assertEqual((self.tables[RUN], self.enqueued, self.csv), ([], [], []))

    def test_groups_can_include_those_below_them(self):
        self.assertEqual(self.api.preview('["All"]')["revisions"], 0)
        self.assertEqual(self.api.preview('["All"]', 1)["revisions"], 6)
        self.assertEqual(self.api.preview(["Bought"])["revisions"], 5)
        run = self.run_job(item_groups='["Bought", "Made"]')
        self.assertEqual((run["item_groups"], run["parts_adopted"]), ("Bought\nMade", 6))

    def test_the_job_adopts_only_the_selected_groups(self):
        run = self.run_job(item_groups=["Made"])
        self.assertEqual((run["parts_total"], self.adopted()), (1, ["FG-A"]))

    def test_the_run_is_shown_as_running_before_the_first_batch(self):
        run = self.run_job()
        self.assertEqual(run["saves"][0], {"status": "Running", "started_on": "2026-01-01 00:00:00"})

    def test_a_failure_undoes_the_batch_and_is_logged(self):
        steps = []
        self.frappe.db.rollback = lambda save_point=None: steps.append("rollback")
        self.frappe.log_error = lambda **kw: steps.append(kw["reference_name"])
        self.api.adopt.make_plan = lambda groups: 1 / 0
        with self.assertRaises(ZeroDivisionError):
            self.run_job()
        self.assertEqual(steps, ["rollback", "ADOPT-1"])
        self.assertEqual(self.tables[RUN][0]["status"], "Stopped")

    def test_a_new_run_leaves_finished_runs_as_they_were(self):
        self.run_job()
        self.run_job()
        self.assertEqual([run["status"] for run in self.tables[RUN]], ["Completed", "Completed"])

    def test_a_run_that_skipped_nothing_has_no_file(self):
        self.assertIsNone(self.run_job()["skipped_file"])
        self.assertEqual(self.files, [])

    def test_the_preview_counts_each_reason_and_writes_nothing(self):
        self.tables["Item"][0]["has_variants"] = 1
        self.tables["Item"][1]["item_group"] = None
        self.tables["Item"][2].update(plm_item_revision="I-002-A")
        found = self.api.preview()
        self.assertEqual((found["revisions"], found["boms"], found["skipped"]), (3, 1, 3))
        self.assertEqual({row["reason"]: row["count"] for row in found["reasons"]}, {
            "Template has no attributes": 1, "Item Group or unit missing": 1, "Already managed by PLM": 1})
        self.assertEqual([row["name"] for row in found["skipped_rows"]], ["I-000", "I-001"])
        self.assertEqual((self.frappe.inserted, self.tables[RUN]), ([], []))

    def test_the_download_has_every_skipped_record(self):
        for item in self.tables["Item"]:
            item["has_variants"] = 1
        self.api.download_skipped()
        self.assertEqual(self.csv[0][0], ["Type", "Name", "Reason", "What to correct"])
        self.assertEqual(len(self.csv[0]), 1 + 6 + 1)  # the BOM of a skipped Item too

    def test_other_roles_are_refused(self):
        self.frappe.get_roles = lambda: ["PLM Engineer"]
        for method in (self.api.preview, self.api.download_skipped, self.api.start):
            with self.assertRaises(PermissionError):
                method()


class TestRunForm(unittest.TestCase):
    def test_only_a_run_without_a_job_can_be_started_again(self):
        frappe = fake_frappe({})
        document = types.ModuleType("frappe.model.document")
        document.Document = type("Document", (), {"set_onload": lambda self, key, value: setattr(self, key, value)})
        path = "chatnext_plm.chatnext_plm.doctype.plm_adoption_run.plm_adoption_run"
        modules = {"frappe": frappe, "frappe.model.document": document,
                   "frappe.utils.background_jobs": frappe.background}
        with mock.patch.dict(sys.modules, modules):
            for name in (path, "chatnext_plm.integration.adopt", "chatnext_plm.integration.guards"):
                sys.modules.pop(name, None)
            run = importlib.import_module(path).PLMAdoptionRun()
        for status, jobs, expected in (("Running", {JOB_ID}, False), ("Running", set(), True),
                                       ("Queued", set(), True), ("Stopped", set(), True), ("Completed", set(), False)):
            with self.subTest(status=status, jobs=jobs):
                run.status = status
                frappe.jobs.clear()
                frappe.jobs.update(jobs)
                run.onload()
                self.assertEqual(run.can_start_again, expected)


if __name__ == "__main__":
    unittest.main()
