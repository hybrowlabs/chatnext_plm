# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The daily drift check agrees with what the sync writes to the Item."""

from tests.fake_frappe import NOW, FrappeTest, Row

REVISION = "PLM Item Revision"


class TestDriftJob(FrappeTest):
    def setUp(self):
        super().setUp()
        self.logs = []
        self.frappe.utils.now_datetime = lambda: NOW
        self.frappe.get_doc = lambda values: Row(insert=lambda **kw: self.logs.append(values))
        self.frappe.tables = {
            REVISION: [{"name": "P-A", "part_number": "P", "title": "Bracket", "description": None,
                        "item_group": "Products", "stock_uom": "Nos", "state": "Released",
                        "sync_status": "Synced", "erpnext_item": "P", "revision": "A"}],
            "Item": [{"name": "P", "item_name": "Bracket", "description": "Bracket", "item_group": "Products",
                      "stock_uom": "Nos", "disabled": 0, "plm_revision_label": "A",
                      "plm_lifecycle_state": "Released"}],
        }
        self.jobs = self.load("sync_jobs")

    def status(self):
        return self.frappe.tables[REVISION][0]["sync_status"]

    def test_the_title_written_for_an_empty_description_is_not_drift(self):
        self.jobs.daily_drift_check()
        self.assertEqual((self.status(), self.logs), ("Synced", []))

    def test_no_description_on_either_side_is_not_drift(self):
        # Adoption leaves such an Item as it is, so it has no copy of the title.
        self.frappe.tables["Item"][0]["description"] = None
        self.jobs.daily_drift_check()
        self.assertEqual((self.status(), self.logs), ("Synced", []))

    def test_a_removed_description_is_flagged(self):
        self.frappe.tables[REVISION][0]["description"] = "Steel, 3 mm"
        self.frappe.tables["Item"][0]["description"] = None
        self.jobs.daily_drift_check()
        self.assertIn("description", self.logs[0]["message"])

    def test_the_description_that_erpnext_cleaned_is_not_drift(self):
        rev, item = self.frappe.tables[REVISION][0], self.frappe.tables["Item"][0]
        rev["description"], item["description"] = "Nut & washer", "Nut &amp; washer"
        self.clean_descriptions()
        self.jobs.daily_drift_check()
        self.assertEqual((self.status(), self.logs), ("Synced", []))
        # An Item saved before the setting was on still holds the text as it is in PLM.
        item["description"] = "Nut & washer"
        self.jobs.daily_drift_check()
        self.assertEqual((self.status(), self.logs), ("Synced", []))
        item["description"] = "Nut &amp; bolt"
        self.jobs.daily_drift_check()
        self.assertIn("description", self.logs[0]["message"])

    def test_without_the_setting_the_description_is_compared_as_it_is(self):
        self.frappe.tables[REVISION][0]["description"] = "Nut & washer"
        self.frappe.tables["Item"][0]["description"] = "Nut &amp; washer"
        self.clean_descriptions(0)
        self.jobs.daily_drift_check()
        self.assertEqual(self.status(), "Failed")

    def test_an_edited_item_is_flagged(self):
        self.frappe.tables["Item"][0]["item_group"] = "Scrap"
        self.jobs.daily_drift_check()
        self.assertEqual(self.status(), "Failed")
        self.assertIn("item_group", self.logs[0]["message"])

    def test_the_weight_is_compared_if_the_part_has_a_mass(self):
        rev, item = self.frappe.tables[REVISION][0], self.frappe.tables["Item"][0]
        item.update(weight_per_unit=1.5, weight_uom="Kg")
        for mass in (None, 0, 1.5):  # without a mass the sync leaves the weight as it is
            rev["mass_kg"] = mass
            self.jobs.daily_drift_check()
            self.assertEqual((self.status(), self.logs), ("Synced", []), mass)
        for field, value in (("weight_per_unit", 1500), ("weight_uom", "Gram"), ("weight_per_unit", 0)):
            saved, item[field] = item[field], value
            rev["sync_status"] = "Synced"
            self.logs.clear()
            self.jobs.daily_drift_check()
            self.assertEqual(self.status(), "Failed")
            self.assertIn(field, self.logs[0]["message"])
            item[field] = saved

    def test_a_missing_item_is_flagged(self):
        self.frappe.tables["Item"] = []
        self.jobs.daily_drift_check()
        self.assertIn("no longer exists", self.logs[0]["message"])

    def test_the_name_revision_state_and_disabled_flag_are_compared(self):
        item = self.frappe.tables["Item"][0]
        for field, value in [("item_name", "Other"), ("disabled", 1), ("plm_revision_label", "B"),
                             ("plm_lifecycle_state", "Draft")]:
            saved, item[field] = item[field], value
            self.logs.clear()
            self.frappe.tables[REVISION][0]["sync_status"] = "Synced"
            self.jobs.daily_drift_check()
            self.assertIn(field, self.logs[0]["message"], field)
            item[field] = saved

    def test_a_revision_superseded_during_the_run_is_not_drift(self):
        old, item = self.frappe.tables[REVISION][0], self.frappe.tables["Item"][0]
        self.frappe.tables[REVISION].insert(0, dict(old, name="X-A", part_number="X", erpnext_item="gone"))

        def release_rev_b():
            old["state"], item["plm_revision_label"] = "Obsolete", "B"

        self.frappe.db.commit = release_rev_b
        self.jobs.daily_drift_check()
        self.assertEqual([log["source"] for log in self.logs], ["X-A"])

    def test_a_revision_deleted_or_queued_again_during_the_run_is_left_alone(self):
        rows = self.frappe.tables[REVISION]
        for change in (lambda rev: rev.update(sync_status="Queued"), rows.remove):
            rows[:] = [dict(rows[0], name=n, sync_status="Synced", erpnext_item="gone") for n in ("X-A", "P-A")]
            self.logs.clear()
            self.frappe.db.commit = lambda: change(rows[1]) if len(rows) == 2 else None
            self.jobs.daily_drift_check()
            self.assertEqual([log["source"] for log in self.logs], ["X-A"])
