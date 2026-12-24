# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A supplier is mailed when a part is shared with them."""
import ast
import pathlib
import unittest

from tests.fake_frappe import FrappeTest, Row

HOOKS = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/hooks.py"


def share(user="sup@vendor.example", revision="P-1-B", before=None, notes="internal"):
    return Row(doctype="PLM Supplier Share", name="SH-1", user=user, item_revision=revision,
               notes=notes, get_doc_before_save=lambda: before)


class TestShareMail(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **k: self.mail.append(k)
        self.frappe.utils.get_url = lambda path: "https://site.example" + path
        self.frappe.tables = {
            "User": [{"name": "sup@vendor.example", "enabled": 1},
                     {"name": "gone@vendor.example", "enabled": 0}],
            "PLM Item Revision": [
                {"name": "P-1-B", "part_number": "P-1", "revision": "B", "state": "Released",
                 "title": "Bracket <b>"},
                {"name": "P-1-C", "part_number": "P-1", "revision": "C", "state": "Draft",
                 "title": "Bracket"}],
        }
        self.on_update = self.load("chatnext_plm.notifications").on_share_update

    def test_a_new_share_is_mailed_with_a_link(self):
        self.on_update(share())
        (mail,) = self.mail
        self.assertEqual(mail["recipients"], ["sup@vendor.example"])
        self.assertIn("P-1 revision B", mail["subject"])
        self.assertIn("Bracket &lt;b&gt;", mail["message"])
        self.assertIn('href="https://site.example/plm/supplier"', mail["message"])
        self.assertNotIn("internal", mail["message"])
        self.assertFalse(mail["now"])

    def test_an_edit_that_shares_nothing_new_is_silent(self):
        self.on_update(share(notes="changed", before=share()))
        self.assertEqual(self.mail, [])

    def test_pointing_it_elsewhere_mails_again(self):
        self.on_update(share(before=share(revision="P-1-A")))
        self.on_update(share(before=share(user="other@vendor.example")))
        self.assertEqual(len(self.mail), 2)

    def test_nothing_the_supplier_cannot_see(self):
        self.on_update(share(revision="P-1-C"))
        self.on_update(share(user="gone@vendor.example"))
        self.assertEqual(self.mail, [])

    def test_a_site_without_mail_still_saves_the_share(self):
        def broken(**k):
            raise OSError("no mail account")

        logged = []
        self.frappe.sendmail = broken
        self.frappe.clear_last_message = lambda: None
        self.frappe.log_error = lambda **k: logged.append(k)
        self.on_update(share())
        self.assertEqual(len(logged), 1)

    def test_hooked(self):
        events = next(ast.literal_eval(n.value) for n in ast.parse(HOOKS.read_text()).body
                      if isinstance(n, ast.Assign) and n.targets[0].id == "doc_events")
        self.assertEqual(events["PLM Supplier Share"]["on_update"],
                         "chatnext_plm.chatnext_plm.notifications.on_share_update")


if __name__ == "__main__":
    unittest.main()
