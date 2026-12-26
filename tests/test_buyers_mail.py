# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Who hears that an open order is for a replaced or obsolete part (#939)."""
from tests.fake_frappe import Row
from tests.test_notification_rules import GONE, MANAGER, ME, SECOND, NotificationCase, record

PO, SCO = "Purchase Order", "Subcontracting Order"


class TestBuyers(NotificationCase):
    def setUp(self):
        super().setUp()
        self.buyers = self.load("chatnext_plm.buyers")
        self.give("Purchase Manager", MANAGER)
        self.frappe.tables["User"].append({"name": "Administrator", "enabled": 1})
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "%s-%s" % (p, r), "part_number": p, "revision": r, "erpnext_item": p} for p in "PQ" for r in "AB"]
        self.frappe.tables.update({PO: [], SCO: [], PO + " Item": [], SCO + " Item": []})

    def order(self, name, owner=ME, doctype=PO, status=None, docstatus=1, **line):
        self.frappe.tables[doctype].append(
            {"name": name, "owner": owner, "status": status or ("To Receive" if doctype == PO else "Open")})
        line = {"item_code": "P", "qty": 5, "received_qty": 0, **line}
        self.frappe.tables[doctype + " Item"].append(dict(line, name=name + "-1", parent=name, docstatus=docstatus))

    def eco(self, *rows):
        self.buyers.tell_after_eco(Row(name="ECO-1", affected_items=[
            Row(item_revision_from=old, item_revision_to=new) for old, new in rows]))
        return self.messages()

    def form(self, state, before, **values):
        self.buyers.on_revision_update(record("PLM Item Revision", state, before, **values))
        return self.messages()

    def messages(self):
        mails = list(self.mail)
        self.told()
        return mails

    def test_one_mail_per_buyer_with_all_their_orders(self):
        self.order("PO-1", received_qty=2)
        self.order("PO-2", item_code="Q", qty=1500000)
        self.order("SC-1", doctype=SCO)
        self.order("PO-3", owner=SECOND)
        mails = {m["recipients"][0]: m for m in self.eco(("P-A", "P-B"), ("Q-A", "Q-B"))}
        self.assertEqual(set(mails), {ME, SECOND})
        self.assertEqual(mails[ME]["subject"], "2 ordered parts have changed: 3 open orders")
        self.assertEqual(mails[SECOND]["subject"], "P revision A is replaced by B: 1 open order")
        self.assertEqual(mails[ME]["message"].split("<br>")[1:], [
            "", "P revision A is replaced by B", '<a href="https://site/PO-1">PO-1</a>: 3 still to receive',
            '<a href="https://site/SC-1">SC-1</a>: 5 still to receive',
            "", "Q revision A is replaced by B", '<a href="https://site/PO-2">PO-2</a>: 1500000 still to receive'])
        self.assertEqual((mails[SECOND]["reference_doctype"], mails[SECOND]["reference_name"]), (PO, "PO-3"))

    def test_an_order_with_nothing_to_receive_is_left_out(self):
        self.order("PO-1", received_qty=5)
        for status in ("To Bill", "Completed", "Closed", "Cancelled", "Delivered"):
            self.order("PO-" + status, status=status)
        self.order("PO-2", docstatus=0)
        self.order("PO-3", item_code="Q")
        self.order("SC-1", doctype=SCO, status="Closed")
        self.assertEqual(self.eco(("P-A", "P-B")), [])

    def test_a_subcontracted_purchase_order_counts_until_subcontracting_orders_cover_it(self):
        self.order("PO-1", item_code="Coating", qty=1, fg_item="P", fg_item_qty=8)
        self.assertIn("PO-1</a>: 8 still", self.eco(("P-A", "P-B"))[0]["message"])
        self.order("SC-1", doctype=SCO, qty=8, purchase_order_item="PO-1-1")
        mail, = self.eco(("P-A", "P-B"))
        self.assertIn("SC-1</a>: 8 still", mail["message"])
        self.assertNotIn("PO-1<", mail["message"])

        self.frappe.tables[SCO + " Item"][0]["qty"] = 5
        self.frappe.tables[SCO][0]["status"] = "Completed"
        mail, = self.eco(("P-A", "P-B"))
        self.assertIn("PO-1</a>: 3 still", mail["message"])
        self.assertNotIn("SC-1<", mail["message"])
        self.frappe.tables[SCO + " Item"][0]["docstatus"] = 2
        self.assertIn("PO-1</a>: 8 still", self.eco(("P-A", "P-B"))[0]["message"])

    def test_a_rounding_remainder_is_not_an_open_quantity(self):
        self.order("PO-1", item_code="Coating", qty=1, received_qty=1, fg_item="P", fg_item_qty=1.1)
        for name, qty in (("SC-1", 1.0), ("SC-2", 0.1)):
            self.order(name, doctype=SCO, qty=qty, received_qty=qty, status="Completed", purchase_order_item="PO-1-1")
        self.assertEqual(self.eco(("P-A", "P-B")), [])

    def test_purchase_managers_hear_for_someone_who_cannot_act(self):
        for owner in (GONE, "Administrator", SECOND):
            self.order("PO-" + owner, owner=owner)
        self.frappe.denied.add((PO, "read", SECOND))
        mail, = self.eco(("P-A", "P-B"))
        self.assertEqual((mail["recipients"], mail["subject"]),
                         ([MANAGER], "P revision A is replaced by B: 3 open orders"))
        self.frappe.tables["Has Role"] = []
        self.assertEqual(self.eco(("P-A", "P-B")), [])

    def test_a_change_that_replaces_nothing_tells_nobody(self):
        self.order("PO-1")
        self.assertEqual(self.eco((None, "P-B"), ("P-A", "P-A"), ("P-A", None)), [])

    def test_a_line_without_the_old_revision_uses_the_one_before(self):
        self.order("PO-1")
        self.frappe.tables["PLM Item Revision"][1]["previous_revision"] = "P-A"
        self.assertEqual([m["subject"] for m in self.eco((None, "P-B"))],
                         ["P revision A is replaced by B: 1 open order"])

    def test_a_part_without_an_item_tells_nobody(self):
        self.order("PO-1", item_code=None)
        for row in self.frappe.tables["PLM Item Revision"]:
            row["erpnext_item"] = None
        self.assertEqual(self.eco(("P-A", "P-B")), [])

    def test_a_revision_that_is_not_synced_yet_uses_the_item_of_its_part(self):
        self.order("PO-1")
        self.frappe.tables["PLM Item Revision"][1]["erpnext_item"] = None
        self.assertEqual([m["subject"] for m in self.form("Obsolete", "Released", name="P-B")],
                         ["P revision B is obsolete: 1 open order"])

    def test_a_release_or_retirement_from_the_form_tells_once(self):
        self.order("PO-1")
        new = {"name": "P-B", "previous_revision": "P-A"}
        self.assertEqual([m["subject"] for m in self.form("Released", "In Review", **new)],
                         ["P revision A is replaced by B: 1 open order"])
        self.assertEqual([m["subject"] for m in self.form("Obsolete", "Released", **new)],
                         ["P revision B is obsolete: 1 open order"])
        for state, before, values in (
                ("Released", "Released", new), ("Released", None, new), ("In Review", "Draft", new),
                ("Obsolete", "Obsolete", new), ("Released", "In Review", {"name": "P-A"})):
            with self.subTest(state=state, before=before):
                self.assertEqual(self.form(state, before, **values), [])
