# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A change request tells its deciders when submitted, and its author when decided."""
import unittest

from tests.fake_frappe import FrappeTest, Row

USERS = ("boss@example.com", "qa@example.com", "gone@example.com", "eng@example.com")
ROLES = {"boss@example.com": "PLM Manager", "qa@example.com": "PLM Quality Manager",
         "gone@example.com": "PLM Manager", "eng@example.com": "PLM Engineer"}


def request(state, before, owner="eng@example.com"):
    old = None if before is None else Row(state=before)
    return Row(doctype="PLM ECR", name="ECR-1", title="Cracked <bracket>", state=state, owner=owner,
               get_doc_before_save=lambda: old)


class TestChangeRequestMail(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.now_datetime = lambda: None
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/" + name
        self.frappe.session.user = "eng@example.com"
        self.frappe.tables = {
            "Has Role": [{"role": r, "parenttype": "User", "parent": u} for u, r in ROLES.items()],
            "User": [{"name": u, "enabled": int(u != "gone@example.com")} for u in USERS],
        }
        self.on_update = self.load("chatnext_plm.notifications").on_ecr_update

    def test_submitting_tells_those_who_decide(self):
        self.on_update(request("Submitted", "Draft"))
        self.assertEqual(sorted(self.mail[0]["recipients"]), ["boss@example.com", "qa@example.com"])
        self.assertIn("ECR-1", self.mail[0]["subject"])
        self.assertNotIn("<bracket>", self.mail[0]["message"])

    def test_the_author_hears_the_decision(self):
        self.frappe.session.user = "boss@example.com"
        for state in ("Approved", "Rejected"):
            self.mail.clear()
            self.on_update(request(state, "Submitted"))
            self.assertEqual(self.mail[0]["recipients"], ["eng@example.com"])
            self.assertEqual(self.mail[0]["subject"], "ECR-1 is now " + state)

    def test_a_rejection_mail_says_why(self):
        self.frappe.session.user = "boss@example.com"
        self.frappe.flags.plm_ecr_reason = "No <drawing>\nSend one"
        self.on_update(request("Rejected", "Submitted"))
        self.assertIn("No &lt;drawing&gt;<br>Send one", self.mail[0]["message"])
        self.on_update(request("Approved", "Submitted"))
        self.assertNotIn("drawing", self.mail[1]["message"])

    def test_no_mail_without_a_change_of_state_or_to_oneself(self):
        self.on_update(request("Submitted", "Submitted"))
        self.on_update(request("Draft", None))
        self.on_update(request("Cancelled", "Draft"))
        self.on_update(request("Approved", "Submitted"))
        self.on_update(request("Rejected", "Submitted", owner="gone@example.com"))
        self.assertEqual(self.mail, [])


if __name__ == "__main__":
    unittest.main()
