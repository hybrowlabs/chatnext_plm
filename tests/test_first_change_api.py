# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What the guide reads from the site, and who may switch practice mode (#793)."""
from tests.fake_frappe import Row
from tests.test_samples import SamplesTest

ANN, BO = "ann@example.com", "bo@example.com"
REVISION, PART = "PLM Item Revision", "SAMPLE-0002"


class TestFirstChangeApi(SamplesTest):
    def setUp(self):
        super().setUp()
        self.api = self.load("api.first_change")
        self.held = ["PLM Engineer"]
        self.api.require_roles = lambda *roles: self.held
        self.api.session_roles = lambda: self.held
        self.api.session_user = lambda: self.frappe.session.user
        self.api.require_setup_role = lambda: self.frappe.only_for(("PLM Administrator", "System Manager"))
        self.frappe.tables.update({
            REVISION: [{"name": PART + "-A", "part_number": PART, "state": "Released", "is_sample": 1,
                        "creation": 1, "sync_status": "Synced"}],
            "PLM ECO Type Role": [{"parent": "Sample change", "parenttype": "PLM ECO Type", "role": "PLM Approver"}],
            "Has Role": [{"role": role, "parent": user, "parenttype": "User"} for role, user in (
                ("PLM Engineer", ANN), ("PLM Approver", ANN), ("PLM Manager", ANN), ("PLM Approver", BO))],
            "User": [{"name": ANN, "full_name": "Ann Lee", "enabled": 1},
                     {"name": BO, "full_name": "", "enabled": 1}],
            "PLM ECO": [], "PLM ECO Item": []})
        self.frappe.session.user = ANN

    def practise(self, on):
        self.frappe.singles[("PLM Settings", "practice_mode")] = int(on)

    def start_change(self, marked):
        # The stand-in does not sort, so the newest one goes first.
        self.frappe.tables[REVISION].insert(0, {
            "name": PART + "-B", "part_number": PART, "state": "Draft", "is_sample": marked,
            "previous_revision": PART + "-A"})
        self.frappe.tables["PLM ECO"].append({
            "name": "ECO-1", "state": "In Approval", "eco_type": "Sample change", "owner": ANN,
            "requested_by": ANN, "is_sample": marked})
        self.frappe.tables["PLM ECO Item"].append({
            "parent": "ECO-1", "parenttype": "PLM ECO", "item_revision_from": PART + "-A",
            "item_revision_to": PART + "-B"})

    def test_without_samples_there_are_no_steps(self):
        self.frappe.tables[REVISION] = []
        guide = self.api.get_guide()
        self.assertEqual((guide["loaded"], guide["steps"], guide["practice"]), (False, [], False))

    def test_it_starts_at_the_sample_part(self):
        guide = self.api.get_guide()
        self.assertEqual(guide["now"]["page"], "/plm/part/SAMPLE-0002-A")
        self.assertTrue(guide["now"]["mine"])
        self.assertFalse(guide["can_set_up"])

    def test_the_home_pages_show_the_next_step_while_there_is_one_to_try(self):
        self.assertEqual(self.api.get_invitation(), {"title": "Create the next revision", "mine": True})
        self.start_change(marked=0)
        self.assertEqual(self.api.get_invitation(), {"title": "Approve the change", "mine": False})

    def test_the_home_pages_stop_showing_it(self):
        def released(marked):
            self.start_change(marked)
            self.frappe.tables[REVISION][0]["state"] = self.frappe.tables["PLM ECO"][0]["state"] = "Released"

        def own_change():
            self.frappe.tables["PLM ECO"].append({"name": "ECO-9", "state": "Released", "is_sample": 0})

        for name, step in {
            "samples removed": lambda: self.frappe.tables.update({REVISION: []}),
            "practice change released": lambda: released(1),
            "another change released": own_change,
            "setup dismissed": lambda: self.frappe.singles.update({("PLM Settings", "checklist_closed"): 1}),
        }.items():
            with self.subTest(name):
                self.setUp()
                self.assertIsNotNone(self.api.get_invitation())
                step()
                self.assertIsNone(self.api.get_invitation())

    def test_a_released_sample_change_does_not_count(self):
        self.frappe.tables["PLM ECO"].append({"name": "ECO-S", "state": "Released", "is_sample": 1})
        self.assertIsNotNone(self.api.get_invitation())

    def test_before_the_change_it_names_the_role_that_the_companys_own_type_asks(self):
        self.frappe.tables["PLM ECO Type"] = [{"name": "Sample change"}, {"name": "Design Change"}]
        self.frappe.tables["PLM ECO Type Role"].append(
            {"parent": "Design Change", "parenttype": "PLM ECO Type", "role": "PLM Manager"})
        self.assertEqual(self.api.get_guide()["steps"][3]["role"], "PLM Manager")
        self.frappe.tables["Has Role"] = [row for row in self.frappe.tables["Has Role"] if row["role"] != "PLM Manager"]
        self.assertEqual(self.api.get_guide()["steps"][3]["role"], "PLM Approver", "nobody holds PLM Manager")

    def test_the_author_waits_for_somebody_else(self):
        self.held = ["PLM Engineer", "PLM Approver", "PLM Manager"]
        self.start_change(marked=0)
        guide = self.api.get_guide()
        self.assertEqual((guide["now"]["number"], guide["now"]["mine"], guide["now"]["people"]), (4, False, BO))
        self.assertFalse(guide["needs_other"], "practice mode is off, so this is the normal rule")
        self.frappe.session.user = BO
        self.assertTrue(self.api.get_guide()["now"]["mine"])

    def test_alone_in_practice_mode_it_is_the_authors_turn(self):
        self.held = ["PLM Engineer", "PLM Approver", "PLM Manager"]
        self.practise(True)
        self.start_change(marked=1)
        guide = self.api.get_guide()
        self.assertTrue(guide["now"]["mine"])
        self.assertIn("You", guide["now"]["people"])
        self.assertFalse(guide["needs_other"])

    def test_a_change_started_before_practice_mode_says_why_it_waits(self):
        self.held = ["PLM Engineer", "PLM Approver", "PLM Manager"]
        self.practise(True)
        self.start_change(marked=0)
        guide = self.api.get_guide()
        self.assertTrue(guide["needs_other"])
        self.assertFalse(guide["now"]["mine"])

    def test_a_cancelled_change_and_revision_start_the_guide_again(self):
        self.start_change(marked=0)
        self.frappe.tables["PLM ECO"][0]["state"] = "Cancelled"
        self.assertEqual(self.api.get_guide()["now"]["number"], 2)
        self.frappe.tables[REVISION][0]["state"] = "Cancelled"
        self.assertEqual(self.api.get_guide()["now"]["number"], 1)

    def test_the_caller_comes_first_among_those_who_can_do_a_step(self):
        self.frappe.session.user = BO
        self.frappe.tables["Has Role"] += [
            {"role": "PLM Engineer", "parent": user, "parenttype": "User"} for user in (BO, "c@x.com", "d@x.com")]
        self.frappe.tables["User"] += [
            {"name": user, "full_name": name, "enabled": 1} for user, name in (("c@x.com", "Cy"), ("d@x.com", "Di"))]
        self.assertEqual(self.api.get_guide()["now"]["people"], "You, Ann Lee, Cy, others")

    def test_who_may_not_read_items_is_not_sent_to_one(self):
        self.frappe.has_permission = lambda doctype, *args, **kwargs: doctype != "Item"
        self.assertEqual(self.api.get_guide()["open_item"], "Open the part")

    def test_only_a_setup_role_switches_practice_mode(self):
        asked = []

        def only_for(roles):
            asked.append(roles)
            raise self.frappe.PermissionError

        self.frappe.only_for = only_for
        with self.assertRaises(self.frappe.PermissionError):
            self.api.set_practice_mode(True)
        self.assertEqual(asked, [("PLM Administrator", "System Manager")])

    def test_the_switch_is_saved(self):
        settings = Row(practice_mode=0)
        settings.__dict__.update(flags=Row(), save=lambda: self.practise(settings.practice_mode))
        self.frappe.only_for = lambda roles: None
        self.frappe.get_single = lambda doctype: settings
        self.assertEqual(self.api.set_practice_mode(True), {"practice": True})
        self.assertEqual(self.api.set_practice_mode(False), {"practice": False})


if __name__ == "__main__":
    import unittest

    unittest.main()
