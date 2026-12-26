# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Document Controllers are told when suppliers hold an earlier revision of a released part."""
import unittest

from tests.fake_frappe import FrappeTest, Row


class TestReshareMail(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.get_url_to_report = lambda name: "https://site/" + name
        self.new = {"name": "P-B", "part_number": "P", "revision": "B", "state": "Released"}
        self.frappe.tables.update({
            "PLM Item Revision": [{"name": "P-A", "part_number": "P"}, self.new],
            "PLM Supplier Share": [{"user": "s1@example.com", "item_revision": "P-A"},
                                   {"user": "s2@example.com", "item_revision": "P-A"}],
            "Has Role": [{"role": "PLM Document Controller", "parenttype": "User",
                          "parent": "dc@example.com"}] + [
                {"role": "PLM Supplier", "parenttype": "User", "parent": u}
                for u in ("s1@example.com", "s2@example.com")],
            "User": [{"name": u, "enabled": 1}
                     for u in ("dc@example.com", "s1@example.com", "s2@example.com")]})
        self.notifications = self.load("chatnext_plm.notifications")

    def test_a_form_release_tells_controllers_once(self):
        doc = Row(self.new, get_doc_before_save=lambda: Row(state="In Review"))
        self.notifications.on_revision_update(doc)
        (mail,) = self.mail
        self.assertEqual(mail["recipients"], ["dc@example.com"])
        self.assertEqual(mail["subject"], "P revision B is released: 2 suppliers hold an earlier revision")
        doc["get_doc_before_save"] = lambda: Row(state="Released")
        self.notifications.on_revision_update(doc)
        self.assertEqual(len(self.mail), 1)

    def test_the_managers_are_asked_when_there_is_no_controller(self):
        self.frappe.tables["Has Role"].append({"role": "PLM Manager", "parenttype": "User", "parent": "m@example.com"})
        self.frappe.tables["User"].append({"name": "m@example.com", "enabled": 1})
        self.frappe.tables["PLM Supplier Share"].pop()
        self.notifications.tell_reshare("P-B")
        self.frappe.tables["User"][0]["enabled"] = 0  # the only controller left
        self.notifications.tell_reshare("P-B")
        self.assertEqual([m["recipients"] for m in self.mail], [["dc@example.com"], ["m@example.com"]])
        self.assertEqual(self.mail[0]["subject"], "P revision B is released: 1 supplier holds an earlier revision")

    def test_a_change_order_release_tells_controllers(self):
        eco = Row(affected_items=[Row(item_revision_to="P-B"), Row(item_revision_to=None)])
        self.notifications.tell_reshare_after_eco(eco)
        self.assertEqual(len(self.mail), 1)

    def test_silent_when_the_holders_can_no_longer_be_shared_with(self):
        self.frappe.tables["User"][1]["enabled"] = 0  # s1 is disabled, s2 lost the role
        self.frappe.tables["Has Role"].pop()
        self.notifications.tell_reshare_after_eco(Row(affected_items=[Row(item_revision_to="P-B")]))
        self.assertEqual(self.mail, [])

    def test_silent_when_every_supplier_has_it(self):
        self.frappe.tables["PLM Supplier Share"] += [
            {"user": u, "item_revision": "P-B"} for u in ("s1@example.com", "s2@example.com")]
        self.notifications.tell_reshare_after_eco(Row(affected_items=[Row(item_revision_to="P-B")]))
        self.assertEqual(self.mail, [])


if __name__ == "__main__":
    unittest.main()
