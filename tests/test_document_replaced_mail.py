# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The owners of parts hear that a document they use has a newer released one (#930)."""
from tests.test_notification_rules import GONE, MANAGER, ME, SECOND, NotificationCase

REVISION = "PLM Item Revision"


class TestDocumentReplaced(NotificationCase):
    def setUp(self):
        super().setUp()
        self.give("PLM Manager", MANAGER)
        self.frappe.tables["PLM Document"] = [
            {"name": "D1", "state": "Released"}, {"name": "D2", "state": "Released", "supersedes": "D1"},
            {"name": "D3", "state": "Released", "supersedes": "D2"}]
        self.links = self.frappe.tables["PLM Document Link"] = []

    def part(self, name, document, state="Released", owner=ME, title="Lid <b>"):
        self.frappe.tables[REVISION].append(
            {"name": name, "part_number": name[0], "title": title, "state": state, "owner": owner})
        self.links.append({"parent": name, "parenttype": REVISION, "document": document})

    def tell(self, document="D3"):
        self.api.tell_document_replaced(document)
        self.sent = {m["recipients"][0]: m for m in self.mail}
        return self.told()

    def test_each_owner_gets_one_mail_with_their_parts(self):
        self.part("P-A", "D1")
        self.part("Q-A", "D2", "Draft")
        self.part("R-A", "D2", "In Review", owner=SECOND)
        self.assertEqual(self.tell(), [[ME], [SECOND]])
        mail = self.sent[ME]
        self.assertEqual(mail["subject"], "D3 replaces a document that 2 part revisions still use")
        self.assertEqual((mail["reference_doctype"], mail["reference_name"]), ("PLM Document", "D3"))
        for text in ("Lid &lt;b&gt; (Released)", "Lid &lt;b&gt; (Draft)", "https://site/P-A", "https://site/D3"):
            self.assertIn(text, mail["message"])
        self.assertNotIn("R-A", mail["message"])
        self.assertEqual(self.sent[SECOND]["subject"], "D3 replaces a document that 1 part revision still uses")

    def test_no_mail_about_dead_revisions_or_later_documents(self):
        self.part("P-A", "D1", "Obsolete")
        self.part("Q-A", "D1", "Cancelled")
        self.part("R-A", "D3")
        self.assertEqual(self.tell(), [])
        self.assertEqual(self.tell("D2"), [])
        self.assertEqual(self.tell("D1"), [])

    def test_no_mail_about_a_part_whose_next_revision_has_the_new_document(self):
        self.part("P-A", "D2")
        self.part("P-B", "D3", "Draft")
        self.assertEqual(self.tell(), [])
        self.frappe.tables[REVISION][1]["state"] = "Cancelled"
        self.assertEqual(self.tell(), [[ME]])

    def test_the_managers_hear_of_the_parts_of_a_person_who_left(self):
        self.part("P-A", "D1", owner=GONE)
        self.part("Q-A", "D1", owner=SECOND)
        self.frappe.denied = {(REVISION, "read", SECOND)}
        self.assertEqual(self.tell(), [[MANAGER]])
        self.assertIn("2 part revisions", self.sent[MANAGER]["subject"])

    def test_documents_that_replace_each_other_do_not_hang_the_release(self):
        self.frappe.tables["PLM Document"][0]["supersedes"] = "D3"
        self.part("P-A", "D1")
        self.assertEqual(self.tell(), [[ME]])
