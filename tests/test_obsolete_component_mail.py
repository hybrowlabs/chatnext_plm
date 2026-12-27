# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The owners of assemblies hear that a part they use became obsolete (#999)."""
from tests.test_notification_rules import GONE, MANAGER, ME, SECOND, NotificationCase, record

REVISION, BOM = "PLM Item Revision", "PLM BOM"


class TestObsoleteComponent(NotificationCase):
    def setUp(self):
        super().setUp()
        self.give("PLM Manager", MANAGER)
        self.frappe.session.user = MANAGER
        self.lines = self.frappe.tables["PLM BOM Line"] = []
        self.revision("P-A", "Obsolete")
        self.revision("P-B", "Obsolete")

    def revision(self, name, state="Released"):
        self.frappe.tables[REVISION].append(
            {"name": name, "part_number": name[0], "title": "Lid <b>", "state": state, "owner": ME})

    def assembly(self, name, component="P-B", state="Released", owner=ME, revision_state="Released"):
        self.revision(name, revision_state)
        self.frappe.tables[BOM].append(
            {"name": "BOM-" + name, "item_revision": name, "state": state, "owner": owner})
        self.lines.append({"parent": "BOM-" + name, "parenttype": BOM,
                           "component_type": REVISION, "component": component})

    def retire(self, before="Released"):
        self.api.on_revision_update(record(REVISION, "Obsolete", before, name="P-B", part_number="P", owner=ME))
        self.sent = {m["recipients"][0]: m for m in self.mail}
        return self.told()

    def test_each_owner_gets_one_mail_with_their_boms(self):
        self.assembly("Q-A")
        self.assembly("R-A", "P-A", "Draft")
        self.assembly("S-A", state="In Review", owner=SECOND)
        self.assertEqual(self.retire(), [[ME], [SECOND]])
        mail = self.sent[ME]
        self.assertEqual(mail["subject"], "P-B is obsolete and 2 BOMs still use it")
        self.assertEqual((mail["reference_doctype"], mail["reference_name"]), (REVISION, "P-B"))
        for text in ("Lid &lt;b&gt; (Released)", "Lid &lt;b&gt; (Draft)", "https://site/BOM-Q-A", "https://site/P-B"):
            self.assertIn(text, mail["message"])
        self.assertNotIn("BOM-S-A", mail["message"])
        self.assertEqual(self.sent[SECOND]["subject"], "P-B is obsolete and 1 BOM still uses it")

    def test_a_bom_that_names_the_part_twice_is_listed_once(self):
        self.assembly("Q-A")
        self.lines.append(dict(self.lines[0]))
        self.assertEqual(self.retire(), [[ME]])
        self.assertIn("1 BOM still uses", self.sent[ME]["subject"])

    def test_no_mail_about_dead_boms_or_assemblies_or_other_parts(self):
        self.assembly("Q-A", state="Obsolete")
        self.assembly("R-A", state="Cancelled")
        self.assembly("S-A", revision_state="Obsolete")
        self.assembly("T-A", "Z-A")
        self.assertEqual(self.retire(), [])

    def test_only_the_change_to_obsolete_sends_it_and_never_to_who_made_it(self):
        self.assembly("Q-A")
        self.assembly("R-A", owner=MANAGER)
        self.assertEqual(self.retire("Obsolete"), [])
        self.assertEqual(self.retire(), [[ME]])

    def test_the_managers_hear_of_the_boms_of_a_person_who_cannot_act(self):
        self.frappe.session.user = "other@example.com"
        self.assembly("Q-A", owner=GONE)
        self.assembly("R-A", owner=SECOND)
        self.frappe.denied = {(BOM, "read", SECOND)}
        self.assertEqual(self.retire(), [[MANAGER]])
        self.assertIn("2 BOMs", self.sent[MANAGER]["subject"])
