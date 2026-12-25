# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Pages with many records run as many database queries as pages with a few (#662)."""
from tests.fake_frappe import FrappeTest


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
