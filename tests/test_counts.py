# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The numbers beside the menu's pages: what waits for the caller (#505)."""
from datetime import timedelta

from chatnext_plm.logic import persona
from tests.fake_frappe import NOW, FrappeTest


class TestCounts(FrappeTest):
    def counts(self, *roles, **tables):
        self.frappe.roles = list(roles)
        self.frappe.tables.update({name.replace("_", " "): rows for name, rows in tables.items()})
        return self.load("api.counts").get_counts()

    def test_an_engineer_sees_the_changes_sent_back(self):
        me = self.frappe.session.user
        ecos = [{"name": "E1", "state": "Rejected", "requested_by": me},
                {"name": "E2", "state": "Draft", "requested_by": me},
                {"name": "E3", "state": "Rejected", "requested_by": "asha"}]
        self.assertEqual(self.counts("PLM Engineer", PLM_ECO=ecos), {"engineer": 1})

    def test_an_approver_sees_what_waits_for_their_decision(self):
        ecos = [{"name": n, "state": "In Approval", "owner": o, "requested_by": o, "modified": NOW}
                for n, o in (("E1", "asha"), ("E2", self.frappe.session.user), ("E3", "asha"))]
        rows = [{"parent": n, "parenttype": "PLM ECO", "approver_role": "PLM Approver", "user": None,
                 "decision": d, "stage": 1} for n, d in
                (("E1", "Pending"), ("E2", "Pending"), ("E3", "Approved"))]
        self.assertEqual(self.counts("PLM Approver", PLM_ECO=ecos, PLM_ECO_Approval=rows),
                         {"approver": 1})

    def test_a_manager_sees_ready_stuck_and_failed(self):
        old = NOW - timedelta(days=9)
        ecos = [{"name": "E1", "state": "Approved", "modified": NOW},
                {"name": "E2", "state": "In Approval", "modified": old, "submitted_on": old}]
        self.assertEqual(
            self.counts("PLM Manager", PLM_ECO=ecos,
                        PLM_Item_Revision=[{"name": "R", "sync_status": "Failed"}],
                        PLM_BOM=[{"name": "B", "sync_status": "Failed"}]),
            {"manager": 1, "stuck": 1, "sync": 2})

    def test_a_document_controller_sees_drafts_to_release_and_check_outs(self):
        documents = [{"name": "D1", "state": "Draft", "version": 1, "checked_out_by": None},
                     {"name": "D2", "state": "Draft", "version": 0, "checked_out_by": None},
                     {"name": "D3", "state": "Draft", "version": 2, "checked_out_by": "asha"}]
        self.assertEqual(self.counts("PLM Document Controller", PLM_Document=documents),
                         {"doccontrol": 1, "checkouts": 1})

    def test_a_planner_sees_changes_without_a_stock_decision(self):
        ecos = [{"name": "E1", "state": "In Approval"}, {"name": "E2", "state": "Approved"}]
        lines = [{"name": i, "parent": p, "parenttype": "PLM ECO", "item_revision_from": r,
                  "disposition_of_stock": d} for i, p, r, d in
                 ((1, "E1", "R1", ""), (2, "E1", "R2", None), (3, "E2", "R1", "Scrap"),
                  (4, "E2", None, None))]
        self.frappe.has_permission = lambda doctype, *a, **k: doctype != "Work Order"
        self.assertEqual(self.counts("PLM Planner", PLM_ECO=ecos, PLM_ECO_Item=lines),
                         {"planner": 1})

    def test_the_work_order_report_is_not_run_on_every_page(self):
        self.load("api.counts")
        # Per user, because the report shows only what its reader may read.
        self.assertEqual(self.cached, {"_on_old_bom": {"ttl": 60, "user": True}})

    def test_a_supplier_sees_the_parts_to_confirm(self):
        me = self.frappe.session.user
        shares = [{"name": n, "user": u, "item_revision": r, "acknowledged": a} for n, u, r, a in
                  (("S1", me, "R1", 0), ("S2", me, "R2", 1), ("S3", "other", "R3", 0),
                   ("S4", me, "R4", 0), ("S5", me, "R5", 0))]
        revisions = [{"name": r, "part_number": r, "revision": "A", "state": s} for r, s in
                     (("R1", "Released"), ("R2", "Released"), ("R3", "Released"), ("R4", "Draft"),
                      ("R5", "Released"))]
        # R5 has no file yet, so its page offers nothing to confirm.
        links = [{"parent": r, "parenttype": "PLM Item Revision", "document": "D-" + r}
                 for r in ("R1", "R2", "R3", "R4")]
        documents = [{"name": link["document"], "state": "Released", "external_visible": 1,
                      "file": "/private/files/drawing.pdf"} for link in links]
        self.assertEqual(self.counts("PLM Supplier", PLM_Supplier_Share=shares,
                                     PLM_Item_Revision=revisions, PLM_Document_Link=links,
                                     PLM_Document=documents), {"supplier": 1})

    def test_nobody_gets_a_count_for_a_page_of_another_role(self):
        self.assertEqual(self.counts("PLM Viewer", PLM_ECO=[{"name": "E", "state": "Approved"}]), {})
        self.assertEqual(self.counts(), {})

    def test_every_count_belongs_to_a_page_in_the_menu(self):
        keys = {p.key for p in persona.PERSONAS}
        keys |= {key for links in persona.NAV_PAGES.values() for key, _ in links}
        counted = self.load("api.counts").COUNTERS
        self.assertLessEqual({key for pages in counted.values() for key in pages}, keys)
        self.assertLessEqual(set(counted), {p.role for p in persona.PERSONAS})
