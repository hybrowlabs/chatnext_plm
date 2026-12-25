# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Pages with many records run as many database queries as pages with a few (#662, #669)."""
from datetime import timedelta

from tests.fake_frappe import NOW, FrappeTest


class TestQueryCounts(FrappeTest):
    def queries(self, call):
        """How often ``call`` reads the database."""
        real, seen = self.frappe._select, []

        def counted(doctype, filters=None):
            seen.append(doctype)
            return real(doctype, filters)

        self.frappe._select = counted
        try:
            call()
        finally:
            self.frappe._select = real
        return len(seen)

    def assert_same_number(self, fill, call):
        fill(2)
        few = self.queries(call)
        fill(40)
        self.assertEqual(self.queries(call), few)

    def fill_shared_parts(self, count):
        me = self.frappe.session.user
        numbers = range(count)
        self.frappe.tables.update({
            "PLM Supplier Share": [{"name": "S%d" % i, "user": me, "item_revision": "R%d" % i,
                                    "acknowledged": 0} for i in numbers],
            "PLM Item Revision": [{"name": "R%d" % i, "part_number": "P%d" % i, "revision": "A",
                                   "title": "Plate", "state": "Released"} for i in numbers],
            "PLM Document Link": [{"parent": "R%d" % i, "parenttype": "PLM Item Revision",
                                   "document": "D%d" % i} for i in numbers],
            "PLM Document": [{"name": "D%d" % i, "title": "Drawing", "state": "Released",
                              "file": "/private/files/d%d.pdf" % i, "external_visible": 1,
                              "version": 1} for i in numbers],
            "File": [{"name": "F%d" % i, "file_url": "/private/files/d%d.pdf" % i,
                      "file_size": 1000 * (i + 1)} for i in numbers],
        })

    def fill_open_changes(self, count):
        numbers = range(count)
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E%d" % i, "title": "Change %d" % i, "state": "In Approval"}
                        for i in numbers],
            "PLM ECO Item": [{"name": "L%d-%d" % (i, n), "parent": "E%d" % i,
                              "parenttype": "PLM ECO", "item_revision_from": "R%d" % i,
                              "disposition_of_stock": None}
                             for n in range(2) for i in numbers],
            "PLM Item Revision": [{"name": "R%d" % i, "part_number": "P%d" % i} for i in numbers],
            "Item": [{"name": "P%d" % i, "stock_uom": "Nos"} for i in numbers],
        })
        self.frappe.denied.add(("Work Order", "read"))

    def fill_documents(self, count):
        numbers = range(count)
        ready = [{"name": "D%d" % i, "title": "Drawing", "state": "Draft", "version": 1,
                  "checked_out_by": None} for i in numbers]
        held = [{"name": "H%d" % i, "title": "Drawing", "state": "Draft", "version": 1,
                 "checked_out_by": "u%d@example.com" % i,
                 "checked_out_on": self.now} for i in numbers]
        self.frappe.tables.update({
            "PLM Document": ready + held,
            "PLM Document Version": [
                {"parent": "D%d" % i, "parenttype": "PLM Document", "version": 1,
                 "checked_in_by": "u%d@example.com" % i} for i in numbers],
            "User": [{"name": "u%d@example.com" % i, "full_name": "User %d" % i}
                     for i in numbers],
        })

    def test_the_documents_to_release_and_the_check_outs(self):
        self.frappe.roles = ["PLM Document Controller"]
        api = self.load("api.doccontrol")
        self.now = api.now()
        self.assert_same_number(self.fill_documents, api.get_documents_to_release)
        self.assert_same_number(self.fill_documents, api.get_checkouts)
        self.assertEqual([d["checked_in_by"] for d in api.get_documents_to_release()],
                         ["User %d" % i for i in range(40)])
        self.assertEqual({d["holder"] for d in api.get_checkouts()},
                         {"User %d" % i for i in range(40)})

    def test_a_suppliers_shared_parts(self):
        self.frappe.roles = ["PLM Supplier"]
        api = self.load("api.supplier")
        self.assert_same_number(self.fill_shared_parts, api.get_shared_parts)
        parts = api.get_shared_parts()
        self.assertEqual([(p["name"], [d["document"] for d in p["documents"]]) for p in parts],
                         [("R%d" % i, ["D%d" % i]) for i in range(40)])
        self.assertNotEqual(parts[0]["documents"][0]["info"], parts[39]["documents"][0]["info"])

    def test_the_file_of_the_last_shared_part(self):
        self.frappe.roles = ["PLM Supplier"]
        api = self.load("api.supplier")
        self.assert_same_number(
            self.fill_shared_parts,
            lambda: api._shared_document(self.frappe.tables["PLM Document"][-1]["name"]))
        self.assertEqual(api._shared_document("D39")[1], "S39")

    def test_the_menus_count_for_a_supplier(self):
        self.frappe.roles = ["PLM Supplier"]
        api = self.load("api.counts")
        self.assert_same_number(self.fill_shared_parts, api.get_counts)
        self.assertEqual(api.get_counts(), {"supplier": 40})

    def test_a_planners_home(self):
        self.frappe.roles = ["PLM Planner"]
        api = self.load("api.planner")
        self.assert_same_number(self.fill_open_changes, api.get_planner_home)
        # Lines stay together under their change, in the order of the changes.
        self.assertEqual([c["row"] for c in api.get_planner_home()["changes"]],
                         ["L%d-%d" % (i, n) for i in range(40) for n in range(2)])

    def fill_waiting_changes(self, count):
        """Each change waits for its own user; every user holds the approver role."""
        numbers, old = range(count), NOW - timedelta(days=30)
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E%d" % i, "title": "Change %d" % i, "state": "In Approval",
                         "owner": "asha", "requested_by": "asha", "submitted_on": old,
                         "modified": old} for i in numbers],
            "PLM ECO Approval": [{"name": "A%d" % i, "parent": "E%d" % i, "parenttype": "PLM ECO",
                                  "approver_role": "PLM Approver", "user": "u%d" % i, "stage": 1,
                                  "decision": "Pending"} for i in numbers],
            "PLM ECO Item": [{"name": "L%d" % i, "parent": "E%d" % i, "parenttype": "PLM ECO",
                              "bom_from": "B%d-A" % i, "bom_to": "B%d-B" % i} for i in numbers],
            "PLM BOM": [{"name": "B%d-%s" % (i, rev), "quantity": 2} for i in numbers for rev in "AB"],
            "PLM BOM Line": [{"parent": "B%d-%s" % (i, rev), "parenttype": "PLM BOM",
                              "component": "Screw", "qty": qty + i}
                             for i in numbers for rev, qty in (("A", 2), ("B", 4))],
            "Has Role": [{"role": "PLM Approver", "parent": "u%d" % i, "parenttype": "User"}
                         for i in numbers],
            "User": [{"name": "u%d" % i, "full_name": "User %02d" % i, "enabled": int(i != 1)}
                     for i in numbers],
        })

    def test_the_approvals_a_manager_can_move(self):
        self.frappe.roles = ["PLM Manager"]
        api = self.load("api.manager")
        self.assert_same_number(self.fill_waiting_changes, api.get_pending_approvals)
        row = next(r for r in api.get_pending_approvals() if r["eco"] == "E3")
        self.assertEqual(row["waiting_on"], "User 03")
        self.assertEqual([a["user"] for a in row["approvers"]],
                         ["u%d" % i for i in range(40) if i not in (1, 3)])

    def test_an_approvers_queue(self):
        self.frappe.roles = ["PLM Approver"]
        api = self.load("api.approver")

        def fill(count):
            self.fill_waiting_changes(count)
            for row in self.frappe.tables["PLM ECO Approval"]:
                row["user"] = None

        self.assert_same_number(fill, api.get_queue)
        changes = {row["name"]: row["changes"] for row in api.get_queue()}
        self.assertEqual(len(changes), 40)
        self.assertEqual(changes["E2"], "B2-A → B2-B\nChanged Screw: qty per unit 2 → 3")
