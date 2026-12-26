# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""A manager asks the planners for a missing stock decision before a release."""
import sys
import types
import copy
import unittest
from datetime import timedelta

from tests.fake_frappe import NOW, FrappeTest, Row

PLANNERS = ("p@example.com", "q@example.com")


class TestAskPlanners(FrappeTest):
    def setUp(self):
        super().setUp()
        assign_to = types.ModuleType("frappe.desk.form.assign_to")
        assign_to.add, assign_to.set_status = self.assign, self.set_status
        sys.modules.update({
            "frappe.desk.form": types.ModuleType("frappe.desk.form"),
            "frappe.desk.form.assign_to": assign_to})
        self.lines = [
            {"name": "L1", "parent": "E1", "parenttype": "PLM ECO", "item_revision_from": "P-A"},
            {"name": "L2", "parent": "E1", "parenttype": "PLM ECO", "item_revision_from": "Q-A"},
            # A new part has no old stock to decide on.
            {"name": "L3", "parent": "E1", "parenttype": "PLM ECO", "item_revision_from": None}]
        self.change = {"name": "E1", "state": "Approved", "title": "t", "eco_type": "Change",
                       "approvals": [], "affected_items": self.lines}
        self.frappe.tables = {
            "PLM ECO": [self.change], "PLM ECO Item": self.lines, "ToDo": [],
            "Has Role": [{"role": "PLM Planner", "parenttype": "User", "parent": u} for u in PLANNERS],
            "User": [{"name": u, "enabled": 1} for u in PLANNERS],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P"}, {"name": "Q-A", "part_number": "Q"}]}
        self.frappe.roles = ["PLM Manager"]
        self.manager, self.planner = self.load("api.manager"), self.load("api.planner")
        self.notifications = self.load("chatnext_plm.notifications")
        self.on_update = self.notifications.on_eco_update

    def assign(self, args):
        self.assertEqual((args["doctype"], args["name"]), ("PLM ECO", "E1"))
        # Like Frappe, skip a user who has any open assignment on the record.
        users = [u for u in args["assign_to"] if u not in self.asked()]
        self.frappe.tables["ToDo"] += [
            {"name": "T-" + u, "reference_type": "PLM ECO", "reference_name": "E1", "allocated_to": u,
             "status": "Open", "description": args["description"]} for u in users]

    def set_status(self, doctype, name, todo=None, assign_to=None, status=None, ignore_permissions=False):
        self.assertTrue(ignore_permissions)
        self.frappe.db.set_value("ToDo", todo, "status", status)

    def asked(self):
        return [t["allocated_to"] for t in self.frappe.tables["ToDo"] if t["status"] == "Open"]

    def test_every_planner_is_asked_once(self):
        self.manager.ask_planners("E1")
        self.manager.ask_planners("E1")
        self.assertEqual(self.asked(), list(PLANNERS))

    def test_a_planner_who_may_not_read_the_change_is_not_asked(self):
        self.frappe.denied.add(("PLM ECO", "read", PLANNERS[0]))
        self.manager.ask_planners("E1")
        self.assertEqual(self.asked(), [PLANNERS[1]])

    def test_says_so_when_there_is_nobody_to_ask(self):
        self.frappe.tables["Has Role"] = []
        with self.assertRaisesRegex(self.frappe.ValidationError, "no planner"):
            self.manager.ask_planners("E1")

    def assign_by_hand(self, *users):
        self.assign({"doctype": "PLM ECO", "name": "E1", "assign_to": users,
                     "description": "Please check the drawing"})

    def test_says_so_when_every_planner_has_another_assignment(self):
        self.assign_by_hand(*PLANNERS)
        with self.assertRaisesRegex(self.frappe.ValidationError, "another open assignment"):
            self.manager.ask_planners("E1")

    def test_a_planner_without_another_assignment_is_asked(self):
        self.assign_by_hand(PLANNERS[0])
        self.manager.ask_planners("E1")
        self.assertTrue(self.load("chatnext_plm.notifications").planners_asked("E1"))
        self.assertEqual(self.asked(), list(PLANNERS))

    def test_only_an_approved_change_without_a_decision_asks(self):
        self.change["state"] = "Released"
        with self.assertRaises(self.frappe.ValidationError):
            self.manager.ask_planners("E1")
        self.change["state"] = "Approved"
        for line in self.lines[:2]:
            line["disposition_of_stock"] = "Scrap"
        with self.assertRaises(self.frappe.ValidationError):
            self.manager.ask_planners("E1")
        self.assertEqual(self.asked(), [])

    def test_only_a_manager_who_may_read_the_change_asks(self):
        self.frappe.denied.add(("PLM ECO", "read"))
        with self.assertRaises(self.frappe.PermissionError):
            self.manager.ask_planners("E1")
        self.frappe.denied.clear()
        self.frappe.roles = ["PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.manager.ask_planners("E1")
        self.assertEqual(self.asked(), [])

    def test_a_filter_is_not_a_change(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.manager.ask_planners(["like", "%"])

    def test_the_last_decision_closes_the_question(self):
        self.manager.ask_planners("E1")
        self.frappe.roles = ["PLM Planner"]
        self.planner.set_disposition("E1", "L1", "Scrap")
        self.assertEqual(self.asked(), list(PLANNERS))
        self.planner.set_disposition("E1", "L2", "Rework")
        self.assertEqual(self.asked(), [])

    def test_deciding_every_part_at_once_closes_the_question(self):
        self.manager.ask_planners("E1")
        self.frappe.roles = ["PLM Planner"]
        self.planner.save_dispositions("E1", [{"row": r, "disposition": "Scrap"} for r in ("L1", "L2")])
        self.assertEqual(self.asked(), [])

    def test_a_later_change_of_mind_does_not_close_the_question_again(self):
        self.frappe.roles = ["PLM Planner"]
        for line in self.lines:
            line["disposition_of_stock"] = "Rework"
        closed = []
        self.planner.notifications.close_stock_question = closed.append
        self.planner.set_disposition("E1", "L1", "Scrap")
        self.assertEqual((self.lines[0]["disposition_of_stock"], closed), ("Scrap", []))

    def test_a_decision_made_while_waiting_for_the_lock_counts(self):
        """Only a locked read sees what another planner wrote after this request started."""
        self.manager.ask_planners("E1")
        self.frappe.roles = ["PLM Planner"]
        db, then = self.frappe.db, copy.deepcopy(self.frappe.tables)
        get_all, get_value = self.frappe.get_all, db.get_value

        def as_it_was(read):
            def stale(doctype, *args, for_update=False, **kwargs):
                if for_update or doctype != "PLM ECO Item":
                    return read(doctype, *args, **kwargs)
                now, self.frappe.tables = self.frappe.tables, then
                try:
                    return read(doctype, *args, **kwargs)
                finally:
                    self.frappe.tables = now
            return stale

        self.lines[1]["disposition_of_stock"] = "Scrap"  # by the other planner
        self.frappe.get_all, db.get_value = as_it_was(get_all), as_it_was(get_value)
        db.get_values = as_it_was(db.get_values)
        self.planner.set_disposition("E1", "L1", "Scrap")
        self.assertEqual(self.asked(), [])

    def test_a_released_change_no_longer_asks(self):
        self.manager.ask_planners("E1")
        before = Row(state="Approved", approvals=[])
        self.on_update(Row(self.change, state="Cancelled", doctype="PLM ECO",
                           get_doc_before_save=lambda: before))
        self.assertEqual(self.asked(), [])

    def test_an_assignment_made_by_hand_stays_open(self):
        self.assign_by_hand("p@example.com")
        self.assertFalse(self.load("chatnext_plm.notifications").planners_asked("E1"))
        before = Row(state="Approved", approvals=[])
        self.on_update(Row(self.change, state="Cancelled", doctype="PLM ECO",
                           get_doc_before_save=lambda: before))
        self.assertEqual(self.asked(), ["p@example.com"])

    def test_a_new_planner_can_be_asked_when_the_old_ones_left(self):
        self.manager.ask_planners("E1")
        users, roles = self.frappe.tables["User"], self.frappe.tables["Has Role"]
        users[0]["enabled"] = 0
        self.assertTrue(self.notifications.planners_asked("E1"))
        del roles[1]
        self.assertFalse(self.notifications.planners_asked("E1"))
        users.append({"name": "new@example.com", "enabled": 1})
        roles.append({"role": "PLM Planner", "parenttype": "User", "parent": "new@example.com"})
        self.manager.ask_planners("E1")
        self.assertIn("new@example.com", self.asked())
        self.assertTrue(self.notifications.planners_asked("E1"))

    def remind(self, days=4):
        """Run the daily job for a question asked so long ago; answers with {person: mail}."""
        sent = []
        self.notifications._send = lambda **mail: sent.append(mail)
        for todo in self.frappe.tables["ToDo"]:
            todo["creation"] = NOW - timedelta(days=days)
        self.notifications.remind_stock_questions()
        self.assertTrue(all(len(m["recipients"]) == 1 for m in sent))
        self.assertEqual(len({m["recipients"][0] for m in sent}), len(sent))
        return {m["recipients"][0]: m for m in sent}

    def test_each_planner_gets_one_reminder_after_three_days_or_as_set(self):
        self.assertEqual(self.remind(), {})
        self.manager.ask_planners("E1")
        self.change["title"] = "Lid <b>"
        mails = self.remind()
        self.assertEqual(list(mails), list(PLANNERS))
        mail = mails[PLANNERS[0]]
        self.assertEqual(mail["subject"], "Reminder: 1 change waits for a stock decision")
        self.assertIn("E1 - Lid &lt;b&gt;", mail["message"])
        self.assertIn("/plm/impact/E1", mail["message"])
        self.assertNotIn("No planner", mail["message"])
        for limit, age, count in ((3, 2, 0), (5, 6, 2), (5, 4, 0), (0, 90, 0)):
            with self.subTest(limit=limit, age=age):
                self.frappe.singles[("PLM Settings", "approval_reminder_days")] = limit
                self.assertEqual(len(self.remind(age)), count)

    def test_two_changes_come_in_one_mail(self):
        self.manager.ask_planners("E1")
        self.frappe.tables["PLM ECO"].append(dict(self.change, name="E2"))
        self.frappe.tables["ToDo"].append(dict(self.frappe.tables["ToDo"][0], name="T2", reference_name="E2"))
        mail = self.remind()[PLANNERS[0]]
        self.assertEqual(mail["subject"], "Reminder: 2 changes wait for a stock decision")
        self.assertEqual(mail["message"].count("<a "), 2)

    def test_an_answer_or_a_closed_change_ends_the_reminder(self):
        self.manager.ask_planners("E1")
        self.change["state"] = "Released"
        self.assertEqual(self.remind(), {})
        self.change["state"] = "Approved"
        for todo in self.frappe.tables["ToDo"]:
            todo["status"] = "Closed"
        self.assertEqual(self.remind(), {})
        self.assign_by_hand(*PLANNERS)
        self.assertEqual(self.remind(), {})

    def test_the_managers_hear_of_a_question_that_no_planner_can_answer(self):
        self.manager.ask_planners("E1")
        self.frappe.tables["User"] = [{"name": u, "enabled": 0} for u in PLANNERS]
        self.frappe.tables["User"].append({"name": "m@example.com", "enabled": 1})
        self.frappe.tables["Has Role"].append(
            {"role": "PLM Manager", "parenttype": "User", "parent": "m@example.com"})
        mails = self.remind()
        self.assertEqual(list(mails), ["m@example.com"])
        self.assertIn("No planner can answer", mails["m@example.com"]["message"])
        self.assertIn("/plm/release/E1", mails["m@example.com"]["message"])


if __name__ == "__main__":
    unittest.main()
