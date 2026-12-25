# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Someone who has left gets no more messages, and a manager hears about their open work."""

from datetime import timedelta

from tests.fake_frappe import NOW, FrappeTest, Row

GONE, HERE, MANAGER = "gone@example.com", "here@example.com", "m@example.com"


class TestDisabledRecipients(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **message: self.mail.append(message)
        self.frappe.singles = {("PLM Settings", "stale_checkout_days"): 7}
        self.frappe.tables = {
            "User": [{"name": GONE, "enabled": 0}, {"name": HERE, "enabled": 1},
                     {"name": MANAGER, "enabled": 1}],
            "Has Role": [{"role": "PLM Manager", "parenttype": "User", "parent": MANAGER}],
        }
        self.notifications = self.load("chatnext_plm.notifications")

    def remind(self, holder):
        self.frappe.tables["PLM Document"] = [{
            "name": "DOC-1", "title": "Bracket", "checked_out_by": holder,
            "checked_out_on": NOW - timedelta(days=10)}]
        self.notifications.remind_stale_checkouts()
        return [(m["recipients"], m["cc"]) for m in self.mail]

    def test_stale_checkout_of_someone_who_left_goes_to_the_managers(self):
        self.assertEqual(self.remind(GONE), [([MANAGER], [])])

    def test_stale_checkout_that_administrator_holds_goes_to_the_managers(self):
        self.frappe.tables["User"].append({"name": "Administrator", "enabled": 1})
        self.assertEqual(self.remind("Administrator"), [([MANAGER], [])])

    def test_stale_checkout_goes_to_its_holder(self):
        self.assertEqual(self.remind(HERE), [([HERE], [])])

    def test_managers_get_one_copy_when_they_are_also_copied(self):
        self.frappe.singles["PLM Settings", "notify_manager_on_stale"] = 1
        self.assertEqual(self.remind(GONE), [([MANAGER], [])])

    def test_requester_who_left_is_not_told_the_decision(self):
        def eco(state, before=None):
            return Row(doctype="PLM ECO", name="ECO-1", title="Bracket", state=state, approvals=[],
                       requested_by=GONE, get_doc_before_save=lambda: before)

        self.notifications.on_eco_update(eco("Rejected", eco("Draft")))
        self.assertEqual((self.mail, self.listed), ([], []))

    def test_holder_who_left_is_not_told_their_checkout_ended(self):
        self.notifications.tell_holder("DOC-1", "Bracket", GONE)
        self.assertEqual((self.mail, self.listed), ([], []))

    def test_only_the_disabled_account_is_dropped(self):
        self.notifications._send(recipients=[GONE, HERE], cc=[GONE], subject="s", message="m")
        self.assertEqual([(m["recipients"], m["cc"]) for m in self.mail], [([HERE], [])])
