# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The daily drift check compares each synced ERPNext BOM with what the sync writes."""

from tests.fake_frappe import NOW, FrappeTest, Row

BOM = "PLM BOM"


class TestBomDriftJob(FrappeTest):
    def setUp(self):
        super().setUp()
        self.logs = []
        self.settings = {"scrap_sync_mode": "Reference Only", "float_precision": 3}
        self.frappe.utils.now_datetime = lambda: NOW
        self.frappe.db.get_single_value = lambda doctype, field: self.settings.get(field)

        self.plm = Row(name="BOM-P-A", item_revision="P-A", bom_type="Manufacturing", quantity=2,
                       creation="2025-12-31",
                       state="Released", sync_status="Synced", erpnext_bom="BOM-P-001",
                       lines=[{"component": "C-A", "qty": 3, "uom": "Nos", "scrap_percent": 10,
                               "reference_designator": "R1", "is_phantom": 0, "sequence": 10}])
        self.line = {"parent": "BOM-P-001", "item_code": "C", "qty": 3.0, "uom": "Nos",
                     "plm_scrap_percent": 10.0, "plm_reference_designator": "R1", "plm_is_phantom": 0}
        self.erp = {"name": "BOM-P-001", "item": "P", "plm_bom": "BOM-P-A", "docstatus": 1,
                    "creation": "2026-01-01", "quantity": 2.0, "uom": "Nos", "is_active": 1,
                    "is_default": 1, "plm_revision_label": "A"}
        self.frappe.tables = {
            "PLM Item Revision": [
                {"name": "P-A", "part_number": "P", "revision": "A", "stock_uom": "Nos",
                 "erpnext_item": "P"},
                {"name": "C-A", "part_number": "C", "revision": "A", "erpnext_item": "C"}],
            BOM: [self.plm], "BOM": [self.erp], "BOM Item": [self.line]}
        self.frappe.get_doc = self.get_doc
        self.frappe.db.rollback = lambda: None
        self.jobs = self.load("sync_jobs")

    def get_doc(self, doctype, name=None):
        if isinstance(doctype, dict):
            return Row(insert=lambda **kw: self.logs.append(doctype))
        row = next(r for r in self.frappe.tables[doctype] if r["name"] == name)
        return Row(row, as_dict=lambda: Row(row))

    def check(self):
        self.jobs.daily_drift_check()
        return "; ".join(log["message"] for log in self.logs)

    def test_a_bom_as_synced_is_not_drift(self):
        self.assertEqual(self.check(), "")
        self.assertEqual(self.plm["sync_status"], "Synced")

    def test_every_compared_field_is_reported(self):
        for where, field, value in [
                (self.erp, "quantity", 1), (self.erp, "uom", "Kg"), (self.erp, "is_active", 0),
                (self.erp, "is_default", 0), (self.erp, "plm_revision_label", "B"),
                (self.line, "qty", 4), (self.line, "uom", "Kg"), (self.line, "plm_scrap_percent", 0),
                (self.line, "plm_reference_designator", "R2"), (self.line, "plm_is_phantom", 1)]:
            saved, where[field] = where[field], value
            self.logs.clear()
            self.plm["sync_status"] = "Synced"
            self.assertIn(field, self.check(), field)
            self.assertEqual(self.plm["sync_status"], "Failed", field)
            where[field] = saved

    def test_it_is_left_for_a_person_because_a_retry_cannot_repair_it(self):
        self.erp["is_active"] = 0
        self.check()
        self.assertEqual(self.plm["sync_attempts"], 5)

    def retry(self):
        result = self.load("integration.service").sync_bom("BOM-P-A")
        return result["action"], self.plm["sync_status"], self.plm["sync_error"]

    def test_a_retry_leaves_a_bom_failed_until_erpnext_is_corrected(self):
        self.line["qty"] = 9.0
        self.check()
        action, status, error = self.retry()
        self.assertEqual((action, status), ("blocked", "Failed"))
        self.assertIn("BOM-P-001 differs from PLM: C qty: PLM=3.0 ERPNext=9.0. Correct it in ERPNext", error)
        self.line["plm_reference_designator"] = "R" * 2000
        self.assertTrue(self.retry()[2].endswith("or cancel it there, then retry."))
        self.line.update(qty=3.0, plm_reference_designator="R1")
        self.assertEqual(self.retry(), ("noop", "Synced", ""))

    def test_a_missing_or_extra_line_and_a_missing_bom_are_reported(self):
        self.frappe.tables["BOM Item"] = [dict(self.line, item_code="X")]
        message = self.check()
        self.assertIn("missing C", message)
        self.assertIn("extra X", message)
        self.frappe.tables["BOM"] = []
        self.plm["sync_status"] = "Synced"
        self.logs.clear()
        self.assertIn("no longer exists", self.check())

    def test_a_quantity_from_either_scrap_setting_is_accepted(self):
        for qty, mode in [(3.0, "Adjust Qty"), (3.3, "Reference Only")]:
            self.line["qty"], self.settings["scrap_sync_mode"] = qty, mode
            self.assertEqual(self.check(), "", mode)

    def test_erpnext_rounding_is_not_drift(self):
        self.plm["lines"][0]["qty"] = 1 / 3
        self.line["qty"] = 0.333
        self.assertEqual(self.check(), "")

    def test_a_replaced_bom_may_lose_its_flags(self):
        self.erp.update(is_active=0, is_default=0)
        self.frappe.tables["BOM"].append(dict(self.erp, name="BOM-P-002", plm_bom="BOM-P-B",
                                              creation="2026-02-01"))
        self.frappe.tables[BOM].append(Row(self.plm, name="BOM-P-B", state="Obsolete",
                                           erpnext_bom="BOM-P-002"))
        self.assertEqual(self.check(), "")

    def test_a_later_bom_of_another_plant_replaces_nothing(self):
        self.erp["is_default"] = 0
        self.frappe.tables["BOM"].append(dict(self.erp, name="BOM-P-002", plm_bom="BOM-P-A-Stores",
                                              creation="2026-02-01"))
        self.frappe.tables[BOM].append(Row(self.plm, name="BOM-P-A-Stores", plant="Stores",
                                           state="Draft", erpnext_bom="BOM-P-002"))
        self.assertIn("is_default", self.check())

    def test_only_a_later_submitted_bom_of_the_same_item_takes_over_the_flags(self):
        self.erp["is_default"] = 0
        self.frappe.tables[BOM].append(Row(self.plm, name="BOM-P-B", state="Draft", erpnext_bom=None))
        later = dict(self.erp, name="BOM-P-002", plm_bom="BOM-P-B", creation="2026-02-01")
        for changed in ({"docstatus": 0}, {"docstatus": 2}, {"item": "Q"}):
            self.frappe.tables["BOM"][1:] = [dict(later, **changed)]
            self.plm["sync_status"] = "Synced"
            self.logs.clear()
            self.assertIn("is_default", self.check(), changed)

    def test_a_replacement_excuses_the_flags_and_nothing_else(self):
        self.erp.update(is_default=0, quantity=1)
        self.frappe.tables[BOM].append(Row(self.plm, name="BOM-P-B", state="Obsolete"))
        self.frappe.tables["BOM"].append(dict(self.erp, name="BOM-P-002", plm_bom="BOM-P-B", creation="2026-02-01"))
        message = self.check()
        self.assertIn("quantity", message)
        self.assertNotIn("is_default", message)

    def test_a_cancelled_bom_counts_as_gone(self):
        self.erp["docstatus"] = 2
        self.assertIn("no longer exists", self.check())

    def test_the_lines_of_another_bom_are_not_compared(self):
        self.frappe.tables["BOM Item"].append(dict(self.line, parent="BOM-X", item_code="X"))
        self.assertEqual(self.check(), "")

    def test_a_bom_the_sync_could_not_build_is_left_alone(self):
        self.frappe.tables["PLM Item Revision"][1]["erpnext_item"] = None
        self.erp["quantity"] = 1
        self.assertEqual(self.check(), "")

    def test_unset_settings_mean_three_decimals_and_scrap_for_reference(self):
        self.settings.clear()
        self.line["qty"] = 3.0004
        self.assertEqual(self.check(), "")
        self.line["qty"] = 3.01
        self.assertIn("qty", self.check())

    def test_the_precision_of_the_site_decides_what_is_rounding(self):
        self.settings["float_precision"] = 5
        self.line["qty"] = 3.0004
        self.assertIn("qty", self.check())

    def test_an_adopted_bom_need_not_be_the_default(self):
        self.frappe.tables["PLM Item Revision"][0]["adopted"] = 1
        self.erp["is_default"] = 0
        self.assertEqual(self.check(), "")

    def test_a_line_counted_one_for_one_without_a_conversion_is_reported(self):
        module = self.load("integration.bom_drift")
        # PLM also makes BOMs for an adopted part, for example of a second type.
        self.frappe.tables["PLM Item Revision"][0]["adopted"] = 1
        for uom, used, real, made, wanted in [
                ("Nos", 1.0, None, "2026-01-01", "Drift: C: ERPNext counts 1 Nos as 1 Kg, but it has no conversion"),
                ("Nos", 1.0, 0.5, "2026-01-01", "Drift: C: ERPNext counts 1 Nos as 1 Kg, but it is 0.5"),
                ("Nos", 1.0, 1.0, "2026-01-01", ""),
                ("Nos", 12.0, 10.0, "2026-01-01", ""),  # changed on the Item since
                ("Nos", 1.0, None, "2025-12-30", ""),  # adopted: older than its PLM BOM
                (None, 1.0, None, "2026-01-01", "")]:
            with self.subTest(uom=uom, used=used, real=real, made=made):
                self.logs.clear()
                self.plm["sync_status"] = "Synced"
                self.plm["lines"][0]["uom"] = self.line["uom"] = uom
                self.line["conversion_factor"] = used
                self.erp["creation"] = made
                module.unit_conversion = lambda uom, code, real=real: (real, "Kg")
                self.assertEqual(self.check(), wanted)

    def test_a_replaced_bom_that_others_still_use_is_reported(self):
        self.frappe.tables[BOM].append(Row(name="BOM-P-0", state="Obsolete", bom_type="Manufacturing"))
        self.frappe.tables["BOM"].append(
            {"name": "BOM-P-000", "item": "P", "plm_bom": "BOM-P-0", "docstatus": 1, "creation": "2025-01-01"})
        self.assertEqual(self.check(), "")
        self.frappe.tables["BOM Item"].append(
            {"parent": "BOM-TOP", "parenttype": "BOM", "item_code": "P", "bom_no": "BOM-P-000", "docstatus": 1})
        self.assertIn("still use the replaced BOM-P-000", self.check())
        self.assertEqual(self.plm["sync_status"], "Failed")

        # A retry asks ERPNext to move them. Its queued job has not run when the retry ends.
        self.frappe.db.savepoint = lambda name: None
        asked = []
        self.frappe.get_doc = lambda doctype, name=None: (
            Row(insert=lambda **kw: None, submit=lambda: asked.append(doctype["current_bom"]))
            if isinstance(doctype, dict) and doctype["doctype"] == "BOM Update Log" else self.get_doc(doctype, name))
        self.assertEqual(self.retry(), ("noop", "Synced", ""))
        self.assertEqual(asked, ["BOM-P-000"])
        self.logs.clear()
        self.assertIn("still use the replaced BOM-P-000", self.check())

    def test_parts_and_units_shared_by_boms_are_looked_up_once(self):
        self.frappe.tables[BOM] = [Row(self.plm, name="BOM-P-A%d" % n) for n in range(5)]
        reads, get_value = [], self.frappe.db.get_value

        def counted(doctype, name, *args, **kwargs):
            reads.append((doctype, str(name), str(args)))
            return get_value(doctype, name, *args, **kwargs)

        self.frappe.db.get_value = counted
        self.check()
        for read in [("PLM Item Revision", "C-A"), ("UOM", "Nos")]:
            self.assertEqual(len([r for r in reads if r[:2] == read]), 1, read)

    def test_what_was_found_is_kept_when_the_run_is_cut_short(self):
        self.erp["is_active"] = 0
        self.frappe.tables[BOM].append(Row(self.plm, name="BOM-P-B", item_revision="cut short"))
        saved = []
        self.frappe.db.commit = lambda: saved.append((self.plm["sync_status"], len(self.logs)))
        with self.assertRaises(RuntimeError):
            self.jobs.daily_drift_check()
        self.assertEqual(saved[0], ("Failed", 1))

    def test_it_runs_in_the_queue_for_long_jobs(self):
        events = self.load("hooks").scheduler_events
        job = "chatnext_plm.sync_jobs.daily_drift_check"
        self.assertEqual([when for when, jobs in events.items() if job in jobs], ["daily_long"])

    def test_a_bom_released_during_the_run_does_not_make_the_old_one_drift(self):
        # BOM-P-0 has real drift; saving its flag shows what was released since the run began.
        self.frappe.tables[BOM].insert(0, Row(self.plm, name="BOM-P-0", erpnext_bom="gone"))
        newer = dict(self.erp, name="BOM-P-002", plm_bom="BOM-P-B", creation="2026-02-01")

        def commit():
            self.erp.update(is_active=0, is_default=0)
            self.frappe.tables["BOM"].append(newer)
            self.frappe.tables[BOM].append(Row(self.plm, name="BOM-P-B", erpnext_bom="BOM-P-002"))

        self.frappe.db.commit = commit
        self.assertEqual(self.check(), "Drift: Linked BOM no longer exists or is not submitted")

    def test_a_bom_replaced_or_deleted_during_the_run_is_skipped(self):
        for change in (lambda: self.plm.update(state="Obsolete"),
                       lambda: self.plm.update(sync_status="Not Synced"),
                       lambda: self.plm.update(erpnext_bom=None),
                       lambda: self.frappe.tables[BOM].remove(self.plm)):
            self.plm.update(state="Released", sync_status="Synced", erpnext_bom="BOM-P-001")
            self.erp["is_active"] = 0
            self.frappe.tables[BOM] = [Row(self.plm, name="BOM-P-0", erpnext_bom="gone"), self.plm]
            steps = iter([change])  # with the first commit; the last one saves the messages
            self.frappe.db.commit = lambda steps=steps: next(steps, lambda: None)()
            self.logs.clear()
            self.assertEqual(self.check(), "Drift: Linked BOM no longer exists or is not submitted")
