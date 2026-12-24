# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The whitelisted persona APIs, run against tests/fake_frappe.py."""

import unittest
from datetime import datetime

from tests.fake_frappe import NOW, FrappeTest, Row

OLD = "2026-01-01 00:00:00"


class TestAdminApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Administrator"]
        self.bom = {"name": "B1", "sync_status": "Failed", "sync_attempts": 5, "sync_error": "boom"}
        self.frappe.tables["PLM BOM"] = [self.bom]
        self.api = self.load("api.admin")

    def test_health_counts_failures(self):
        self.assertEqual(self.api.get_health()["failed_bom_syncs"], 1)

    def test_health_lists_each_still_failed_record_once(self):
        def log(name, doctype, source, result="Failed"):
            return {"name": name, "source_doctype": doctype, "source": source, "result": result}

        self.frappe.tables["PLM Item Revision"] = [{"name": "B1", "sync_status": "Synced"}]
        self.frappe.tables["PLM Sync Log"] = [  # newest first
            log("L3", "PLM BOM", "B1"), log("L2", "PLM Item Revision", "B1"),
            log("L1", "PLM BOM", "B1"), log("L0", "PLM BOM", "gone")]
        self.assertEqual([r["name"] for r in self.api.get_health()["sync_failures"]], ["L3"])

    def test_retry_of_an_exhausted_object_runs_again(self):
        self.api.retry_sync("PLM BOM", "B1")
        self.assertEqual((self.bom["sync_status"], self.bom["sync_attempts"]), ("Queued", 0))
        self.assertEqual(self.frappe.enqueued[0]["name"], "B1")

    def test_retry_refuses_an_object_that_did_not_fail(self):
        self.bom["sync_status"] = "Synced"
        with self.assertRaises(ValueError):
            self.api.retry_sync("PLM BOM", "B1")

    def test_only_administrators_and_managers(self):
        self.frappe.roles = ["PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_health()


class TestPersonaApis(FrappeTest):
    def test_home_route_follows_role(self):
        self.frappe.roles = ["PLM Viewer"]
        self.assertEqual(self.load("api.common").get_my_home(), "/plm/viewer")

    def test_engineer_sees_only_own_work(self):
        self.frappe.roles = ["PLM Engineer"]
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "mine", "owner": "me@example.com", "state": "Draft"},
            {"name": "theirs", "owner": "you@example.com", "state": "Draft"}]
        work = self.load("api.engineer").get_workbench()
        self.assertEqual([r.name for r in work["drafts"]], ["mine"])

    def test_engineer_sees_every_open_change_of_their_own(self):
        self.frappe.roles = ["PLM Engineer"]
        states = ["Draft", "Submitted", "In Approval", "Approved", "Rejected", "Released",
                  "Cancelled"]
        self.frappe.tables["PLM ECO"] = [
            {"name": s, "requested_by": "me@example.com", "state": s} for s in states]
        ecos = self.load("api.engineer").get_workbench()["ecos"]
        self.assertEqual(sorted(e.name for e in ecos),
                         sorted(["Draft", "Submitted", "In Approval", "Approved", "Rejected"]))

    def test_viewer_search_returns_released_matches_only(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "a", "part_number": "PN-1", "state": "Released"},
            {"name": "b", "part_number": "PN-1", "state": "Draft"},
            {"name": "c", "part_number": "PN-2", "state": "Released"}]
        self.assertEqual([r.name for r in self.load("api.viewer").search_parts("pn-1")], ["a"])

    def test_viewer_finds_released_parts_by_title_too(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "a", "part_number": "PN-1", "title": "Alloy Gasket", "state": "Released"},
            {"name": "b", "part_number": "PN-2", "title": "Old Gasket", "state": "Obsolete"},
            {"name": "c", "part_number": "PN-3", "title": "Plate", "state": "Released"}]
        self.assertEqual([r.name for r in self.load("api.viewer").search_parts("gasket")], ["a"])

    def test_quality_counts_open_quality_ecos(self):
        self.frappe.roles = ["PLM Quality Manager"]
        self.frappe.tables["PLM ECO"] = [
            {"name": "1", "state": "Submitted", "eco_type": "Safety"},
            {"name": "2", "state": "Released", "eco_type": "Safety"},
            {"name": "3", "state": "Submitted", "eco_type": "Design"}]
        api = self.load("api.quality")
        self.assertEqual(api.card_open_quality_ecos()["value"], 1)
        self.assertEqual([e.name for e in api.get_summary()["open_ecos"]], ["1"])

    def test_quality_includes_types_the_quality_manager_approves(self):
        self.frappe.roles = ["PLM Quality Manager"]
        self.frappe.tables["PLM ECO Type Role"] = [
            {"parent": "Supplier Deviation", "parenttype": "PLM ECO Type", "role": "PLM Quality Manager"},
            {"parent": "Design", "parenttype": "PLM ECO Type", "role": "PLM Approver"}]
        self.frappe.tables["PLM ECO"] = [
            {"name": "1", "state": "In Approval", "eco_type": "Supplier Deviation"},
            {"name": "2", "state": "In Approval", "eco_type": "Design"}]
        api = self.load("api.quality")
        self.assertEqual(api.card_open_quality_ecos()["value"], 1)
        self.assertEqual([e.name for e in api.get_summary()["open_ecos"]], ["1"])


class TestDocControlApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Document Controller"]
        self.frappe.tables["PLM Document"] = [
            {"name": "D1", "checked_out_by": "you@example.com", "checked_out_on": OLD},
            {"name": "D2", "checked_out_by": None}]
        self.api = self.load("api.doccontrol")

    def test_lists_and_counts_stale_checkouts(self):
        self.assertEqual([d["name"] for d in self.api.get_checkouts()], ["D1"])
        self.assertEqual(self.api.card_stale_checkouts()["value"], 1)

    def test_stale_card_follows_the_setting(self):
        days = (NOW - datetime.fromisoformat(OLD)).days
        for setting, expected in ((days + 1, 0), (days - 1, 1), (0, 1), (None, 1)):
            self.frappe.singles["PLM Settings", "stale_checkout_days"] = setting
            self.assertEqual(self.api.card_stale_checkouts()["value"], expected, setting)

    def test_lists_current_documents_no_revision_links_to(self):
        self.frappe.tables["PLM Document"] = [
            {"name": "linked", "state": "Released"}, {"name": "loose", "state": "Draft"},
            {"name": "old", "state": "Obsolete"}]
        self.frappe.tables["PLM Document Link"] = [
            {"document": "linked", "parenttype": "PLM Item Revision"},
            {"document": "loose", "parenttype": "Another DocType"}]
        self.assertEqual([d["name"] for d in self.api.get_unlinked_documents()], ["loose"])
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_unlinked_documents()

    def test_force_release_records_who_held_the_lock(self):
        mail = []
        self.frappe.sendmail = lambda **message: mail.append(message)
        self.api.force_release_lock("D1")
        self.assertEqual([m["recipients"] for m in mail], [["you@example.com"]])
        self.assertIn("you@example.com", self.frappe.comments[0][1])
        self.assertEqual(self.frappe.saved, [("PLM Document", "D1")])

    def test_force_release_needs_a_lock_and_write_access(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.force_release_lock("D2")
        self.frappe.denied.add(("PLM Document", "write"))
        with self.assertRaises(self.frappe.PermissionError):
            self.api.force_release_lock("D1")


class TestManagerApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        self.row = Row(
            name="r1", decision="Pending", approver_role="PLM Approver", user=None)
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E1", "state": "In Approval", "modified": OLD, "approvals": [self.row]}],
            "roles": {"good@example.com": ["PLM Approver"], "bad@example.com": ["PLM Viewer"]}})
        self.api = self.load("api.manager")

    def test_stuck_ecos_are_aged(self):
        self.assertEqual(self.api.get_stuck_ecos()[0]["days_waiting"], (NOW.day - 1))
        self.assertEqual(self.api.card_aging_ecos()["value"], 1)

    def test_stuck_list_says_whom_each_change_waits_on(self):
        def row(parent, role, user=None, decision="Pending"):
            return {"parent": parent, "parenttype": "PLM ECO", "approver_role": role,
                    "user": user, "decision": decision}

        self.frappe.tables["PLM ECO"] = [
            {"name": n, "state": state, "modified": OLD}
            for n, state in (("E1", "In Approval"), ("E2", "Approved"), ("E3", "Submitted"))]
        self.frappe.tables["PLM ECO Approval"] = [
            row("E1", "PLM Approver", "ann@example.com"), row("E1", "PLM Quality Manager"),
            row("E1", "PLM Manager", decision="Approved"), row("E2", "PLM Approver", decision="Approved")]
        waiting = {r["name"]: r["waiting_on"] for r in self.api.get_stuck_ecos()}
        self.assertEqual(waiting, {"E1": "ann@example.com, PLM Quality Manager", "E2": "release", "E3": ""})

    def test_release_lists_split_approved_from_waiting(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "ok", "state": "Approved"}, {"name": "sub", "state": "Submitted"},
            {"name": "review", "state": "In Approval"}, {"name": "draft", "state": "Draft"}]
        lists = self.api.get_release_lists()
        self.assertEqual([e.name for e in lists["ready"]], ["ok"])
        self.assertEqual([e.name for e in lists["in_review"]], ["sub", "review"])

    def test_release_preview_lists_effects_and_problems(self):
        eco = Row(name="E1", state="Approved", effective_date=None, impact_summary="2 orders",
                  affected_items=[Row(bom_from="B-A", bom_to="B-B"), Row(bom_from="B-C", bom_to="B-C"),
                                  Row(bom_from="B-D", bom_to=None)],
                  check_permission=lambda ptype: None,
                  release_check=lambda state=None: (
                      ["No"], {"revisions": {"P-B": "Released", "P-A": "Obsolete"}}))
        self.frappe.get_doc = lambda doctype, name: eco
        preview = self.api.get_release_preview("E1")
        self.assertEqual(preview["problems"], ["No"])
        self.assertEqual(preview["revisions"], [
            {"name": "P-B", "new_state": "Released"}, {"name": "P-A", "new_state": "Obsolete"}])
        self.assertEqual(preview["boms"], [{"release": "B-B", "replaces": "B-A"},
                                           {"release": "B-C", "replaces": None}])
        self.assertEqual(preview["impact_summary"], "2 orders")

    def test_eligible_approvers_are_those_who_could_decide(self):
        def has(user, role):
            return {"parent": user, "role": role, "parenttype": "User"}

        self.row.update(user="now@example.com", approver_role="Toolmaker")
        self.frappe.tables["PLM ECO"][0].update(owner="author@example.com")
        users = ("good", "now", "author", "off", "nodecide", "other")
        self.frappe.tables["User"] = [
            {"name": u + "@example.com", "enabled": u != "off", "full_name": u.title()} for u in users]
        self.frappe.tables["Has Role"] = [
            has(u + "@example.com", role) for u in users for role in ("Toolmaker", "PLM Approver")
            if not (u == "nodecide" and role == "PLM Approver") and not (u == "other" and role == "Toolmaker")]
        self.assertEqual(self.api.get_eligible_approvers("E1", "r1"),
                         [{"user": "good@example.com", "full_name": "Good"}])
        with self.assertRaises(self.frappe.ValidationError):
            self.api.get_eligible_approvers("E1", "nope")

    def test_schedule_runs_from_submission_to_release_or_effective_date(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "done", "creation": "2026-01-01 09:00:00", "submitted_on": "2026-01-02 09:00:00",
             "released_on": "2026-01-09 09:00:00", "effective_date": "2026-02-01"},
            {"name": "planned", "creation": "2026-01-03 09:00:00", "effective_date": "2026-02-01"},
            {"name": "open", "creation": "2026-01-04 09:00:00"}]
        dates = {e.name: (e.start, e.end) for e in self.api.get_schedule()}
        self.assertEqual(dates, {"done": ("2026-01-02", "2026-01-09"),
                                 "planned": ("2026-01-03", "2026-02-01"),
                                 "open": ("2026-01-04", None)})

    def test_release_sync_shows_each_released_record(self):
        self.frappe.tables["PLM ECO"][0]["affected_items"] = [
            Row(item_revision_to="P-B", bom_to="B-B"), Row(item_revision_to="Q-B", bom_to=None)]
        self.frappe.tables.update({
            "PLM Item Revision": [
                {"name": "P-B", "sync_status": "Synced", "erpnext_item": "P"},
                {"name": "Q-B", "sync_status": "Failed", "sync_error": "no group"}],
            "PLM BOM": [{"name": "B-B", "sync_status": "Queued"}]})
        rows = self.api.get_release_sync("E1")
        self.assertEqual([(r["name"], r["sync_status"], r["target"], r["can_retry"]) for r in rows], [
            ("P-B", "Synced", "P", False), ("Q-B", "Failed", None, True), ("B-B", "Queued", None, False)])

    def test_manager_screens_are_closed_to_others(self):
        self.frappe.roles = ["PLM Viewer"]
        for call in (self.api.get_release_lists, self.api.get_schedule,
                     lambda: self.api.get_release_preview("E1"),
                     lambda: self.api.get_eligible_approvers("E1", "r1"),
                     lambda: self.api.get_release_sync("E1")):
            with self.assertRaises(self.frappe.PermissionError):
                call()

    def test_reassigns_to_a_holder_of_the_role(self):
        self.api.reassign_approver("E1", "r1", "good@example.com")
        self.assertEqual(self.row.user, "good@example.com")
        self.assertFalse(self.frappe.flags.plm_approvals_by_server)

    def test_refuses_a_user_without_the_role(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.reassign_approver("E1", "r1", "bad@example.com")
        self.assertIsNone(self.row.user)

    def test_refuses_the_people_who_could_not_decide(self):
        eco = self.frappe.tables["PLM ECO"][0]
        for field in ("owner", "requested_by"):
            eco["owner"] = eco["requested_by"] = None
            eco[field] = "good@example.com"
            with self.assertRaises(self.frappe.ValidationError):
                self.api.reassign_approver("E1", "r1", "good@example.com")
            self.assertIsNone(self.row.user, field)


class TestPlannerApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Planner"]
        self.line = {"name": "L1", "parent": "E1", "parenttype": "PLM ECO",
                     "item_revision_from": "P-A", "disposition_of_stock": None}
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E1", "state": "Approved"}],
            "PLM ECO Item": [self.line],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P"}],
            "Work Order": [{"production_item": "P", "status": "In Process"},
                           {"production_item": "P", "status": "Completed"}],
            "Bin": [{"item_code": "P", "actual_qty": 4}]})
        self.api = self.load("api.planner")

    def test_impact_counts_open_work_orders_and_stock(self):
        row = self.api.get_impact_table()[0]
        self.assertEqual((row["row"], row["open_work_orders"], row["on_hand"]), ("L1", 1, 4.0))
        self.assertEqual(self.api.card_ecos_with_open_wos()["value"], 1)

    def test_upcoming_releases_are_open_dated_changes_earliest_first(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "late", "state": "Approved", "effective_date": "2026-03-01"},
            {"name": "soon", "state": "In Approval", "effective_date": "2026-02-01"},
            {"name": "undated", "state": "Approved", "effective_date": None},
            {"name": "done", "state": "Released", "effective_date": "2026-01-01"},
            {"name": "draft", "state": "Draft", "effective_date": "2026-01-01"}]
        self.assertEqual([e.name for e in self.api.get_upcoming_releases()], ["soon", "late"])
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_upcoming_releases()

    def test_sets_disposition_on_open_ecos_only(self):
        self.api.set_disposition("E1", "L1", "Scrap")
        self.assertEqual(self.line["disposition_of_stock"], "Scrap")
        self.frappe.tables["PLM ECO"][0]["state"] = "Released"
        with self.assertRaises(self.frappe.ValidationError):
            self.api.set_disposition("E1", "L1", "Rework")

    def test_records_each_disposition_change_on_the_eco(self):
        self.api.set_disposition("E1", "L1", "Scrap")
        self.api.set_disposition("E1", "L1", "Scrap")
        self.api.set_disposition("E1", "L1", "Rework")
        self.assertEqual(self.frappe.comments, [
            ("E1", "Stock disposition of P changed from not set to Scrap"),
            ("E1", "Stock disposition of P changed from Scrap to Rework")])

    def test_rejects_unknown_line_and_value(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.set_disposition("E1", "other", "Scrap")
        with self.assertRaises(ValueError):
            self.api.set_disposition("E1", "L1", "Burn")


class TestSupplierApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Supplier"]
        self.share = {"name": "S1", "user": "me@example.com", "item_revision": "A", "acknowledged": 0}
        self.frappe.tables.update({
            "PLM Supplier Share": [self.share, {"name": "S2", "user": "other@example.com",
                                                "item_revision": "B", "acknowledged": 0}],
            "PLM Item Revision": [{"name": "A", "state": "Released"}, {"name": "B", "state": "Released"}],
            "PLM Document Link": [{"parent": "A", "parenttype": "PLM Item Revision", "document": d}
                                  for d in ("open", "internal", "draft")],
            "PLM Document": [{"name": "open", "state": "Released", "external_visible": 1},
                             {"name": "internal", "state": "Released", "external_visible": 0},
                             {"name": "draft", "state": "Draft", "external_visible": 1}]})
        self.api = self.load("api.supplier")

    def test_sees_own_shares_and_external_released_documents(self):
        parts = self.api.get_shared_parts()
        self.assertEqual([p.name for p in parts], ["A"])
        self.assertEqual([d["document"] for d in parts[0]["documents"]], ["open"])
        self.assertEqual((parts[0]["share"], parts[0]["acknowledged"]), ("S1", 0))

    def test_acknowledges_own_share_once(self):
        self.api.acknowledge("S1")
        self.assertEqual(self.share["acknowledged"], 1)
        for share in ("S1", "S2"):
            with self.assertRaises(self.frappe.PermissionError):
                self.api.acknowledge(share)


if __name__ == "__main__":
    unittest.main()


class AppScreenTest(FrappeTest):
    """The v16 apps screen entry is a Desk entry; portal users must not be sent there."""

    def allowed(self, user_type):
        self.frappe.tables["User"] = [{"name": "me@example.com", "user_type": user_type}]
        return self.load("api.common").has_desk_app_permission()

    def test_desk_users_see_the_app(self):
        self.assertTrue(self.allowed("System User"))

    def test_portal_users_do_not(self):
        # With no app offered, Frappe falls back to role_home_page after login.
        self.assertFalse(self.allowed("Website User"))
