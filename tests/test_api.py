# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The whitelisted persona APIs, run against tests/fake_frappe.py."""

import json
import unittest
from datetime import datetime

from chatnext_plm import hooks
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
        with self.assertRaisesRegex(self.frappe.ValidationError, "Only a failed sync"):
            self.api.retry_sync("PLM BOM", "B1")

    def test_retry_of_a_missing_record_says_so(self):
        with self.assertRaisesRegex(self.frappe.DoesNotExistError, "PLM BOM gone does not exist"):
            self.api.retry_sync("PLM BOM", "gone")
        with self.assertRaisesRegex(self.frappe.DoesNotExistError, "PLM BOM &lt;b&gt; does not exist"):
            self.api.retry_sync("PLM BOM", "<b>")
        self.assertEqual(self.frappe.enqueued, [])

    def test_a_release_made_while_sync_was_off_can_be_synced(self):
        self.bom.update(sync_status="Not Synced", sync_attempts=0, state="Released")
        self.api.retry_sync("PLM BOM", "B1")
        self.assertEqual(self.bom["sync_status"], "Queued")
        self.assertEqual(self.frappe.enqueued[0]["name"], "B1")

    def test_retry_takes_one_name_not_a_filter(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.retry_sync("PLM BOM", {"name": ["like", "%"]})
        self.assertEqual(self.bom["sync_status"], "Failed")

    def test_retry_takes_only_records_that_are_synced(self):
        with self.assertRaisesRegex(self.frappe.ValidationError, "Not a synced DocType"):
            self.api.retry_sync("User", "B1")
        self.assertEqual(self.frappe.enqueued, [])

    def test_only_administrators_and_managers(self):
        self.frappe.roles = ["PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_health()


class TestPersonaApis(FrappeTest):
    def test_home_route_follows_role(self):
        self.frappe.roles = ["PLM Viewer"]
        self.assertEqual(self.load("api.common").get_my_home(), "/plm/viewer")

    def test_home_page_hook_follows_the_priority_and_not_the_order_of_the_roles(self):
        module, name = hooks.get_website_user_home_page.removeprefix("chatnext_plm.").rsplit(".", 1)
        site_hooks = {}
        self.frappe.get_hooks = lambda hook: site_hooks.get(hook, [])
        home_page = getattr(self.load(module), name)
        for roles in (["PLM Viewer", "PLM Manager"], ["PLM Manager", "PLM Viewer"]):
            self.frappe.roles = roles
            self.assertEqual(home_page("me@example.com"), "/plm/manager")
        self.frappe.roles = ["Customer"]
        self.assertIsNone(home_page("me@example.com"))
        site_hooks["website_user_home_page"] = ["orders"]
        self.assertEqual(home_page("me@example.com"), "orders")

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

    def test_viewer_search_rows_carry_state_and_unit(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "a", "part_number": "PN-1", "state": "Released", "stock_uom": "Nos"}]
        row, = self.load("api.viewer").search_parts()
        self.assertEqual((row["state"], row["stock_uom"]), ("Released", "Nos"))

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
            "User": [{"name": "good@example.com", "enabled": 1}, {"name": "gone@example.com", "enabled": 0}],
            "roles": {"good@example.com": ["PLM Approver"], "bad@example.com": ["PLM Viewer"],
                      "gone@example.com": ["PLM Approver"], "plain@example.com": ["Finance"]}})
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

    def test_reassigns_to_a_holder_of_the_role(self):
        self.api.reassign_approver("E1", "r1", "good@example.com")
        self.assertEqual(self.row.user, "good@example.com")
        self.assertFalse(self.frappe.flags.plm_approvals_by_server)

    def test_refuses_a_user_without_the_role(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.reassign_approver("E1", "r1", "bad@example.com")
        self.assertIsNone(self.row.user)

    def test_refuses_a_disabled_user(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.reassign_approver("E1", "r1", "gone@example.com")
        self.assertIsNone(self.row.user)

    def test_refuses_a_user_who_is_never_offered_a_decision(self):
        self.row.approver_role = "Finance"
        self.frappe.tables["User"].append({"name": "plain@example.com", "enabled": 1})
        with self.assertRaisesRegex(self.frappe.ValidationError, "also needs one of these roles"):
            self.api.reassign_approver("E1", "r1", "plain@example.com")
        self.assertIsNone(self.row.user)

    def test_a_recorded_decision_is_not_given_to_someone_else(self):
        self.row.decision = "Approved"
        for row in ("r1", "r2"):
            with self.assertRaisesRegex(self.frappe.ValidationError, "No such pending"):
                self.api.reassign_approver("E1", row, "good@example.com")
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
        found = self.api.get_upcoming_releases()
        self.assertEqual([(e.name, e.lands_on) for e in found],
                         [("soon", "2026-02-01"), ("late", "2026-03-01")])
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

    def test_several_lines_are_saved_together(self):
        other = dict(self.line, name="L2")
        self.frappe.tables["PLM ECO Item"].append(other)
        self.api.save_dispositions("E1", [{"row": "L1", "disposition": "Scrap"},
                                          {"row": "L2", "disposition": "Rework"}])
        self.assertEqual([self.line["disposition_of_stock"], other["disposition_of_stock"]],
                         ["Scrap", "Rework"])
        self.assertEqual(len(self.frappe.comments), 2)

    def test_nothing_is_saved_when_one_line_is_wrong(self):
        good = {"row": "L1", "disposition": "Scrap"}
        for bad in ({"row": "other", "disposition": "Scrap"}, {"row": "L1x", "disposition": "Burn"},
                    {"row": ["like", "%"], "disposition": "Scrap"}, {"disposition": "Scrap"}, "L1"):
            with self.subTest(bad), self.assertRaises(self.frappe.ValidationError):
                self.api.save_dispositions("E1", [good, bad])
        for nothing in ([], {}, "L1", None):
            with self.subTest(nothing), self.assertRaises(self.frappe.ValidationError):
                self.api.save_dispositions("E1", nothing)
        self.frappe.parse_json = json.loads
        with self.assertRaisesRegex(self.frappe.ValidationError, "Choose a stock decision first"):
            self.api.save_dispositions("E1", "not JSON")
        self.assertIsNone(self.line["disposition_of_stock"])

    def test_several_lines_need_an_open_change_and_a_planner(self):
        decisions = [{"row": "L1", "disposition": "Scrap"}]
        self.frappe.tables["PLM ECO"][0]["state"] = "Released"
        with self.assertRaises(self.frappe.ValidationError):
            self.api.save_dispositions("E1", decisions)
        self.frappe.tables["PLM ECO"][0]["state"] = "Approved"
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.save_dispositions("E1", decisions)
        self.assertIsNone(self.line["disposition_of_stock"])

    def test_a_decision_makes_forms_opened_before_it_stale(self):
        eco = self.frappe.tables["PLM ECO"][0]
        eco["modified"] = "earlier"
        self.api.set_disposition("E1", "L1", "Scrap")
        stamp = eco["modified"]
        self.assertNotEqual(stamp, "earlier")
        eco["modified"] = "later"
        self.api.set_disposition("E1", "L1", "Scrap")
        self.assertEqual(eco["modified"], "later", "nothing was decided, so nothing is stale")

    def test_the_change_is_locked_before_its_state_is_judged(self):
        read, locks = self.frappe.db.get_value, []

        def get_value(doctype, name, field="name", **kwargs):
            if doctype == "PLM ECO" and field == "state":
                locks.append(kwargs.get("for_update"))
            return read(doctype, name, field, **kwargs)
        self.frappe.db.get_value = get_value
        self.api.set_disposition("E1", "L1", "Scrap")
        self.assertEqual(locks, [True])

    def test_a_filter_is_not_accepted_as_a_line_or_an_eco(self):
        anything = ["like", "%"]
        for eco, row in (("E1", anything), (anything, "L1")):
            with self.assertRaises(self.frappe.ValidationError):
                self.api.set_disposition(eco, row, "Scrap")
        self.assertIsNone(self.line["disposition_of_stock"])

    def test_rejects_unknown_line_and_value(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.set_disposition("E1", "other", "Scrap")
        # A Python error would reach the caller as a 500 without the reason.
        for bad in ("Burn", "", None, ["Scrap"]):
            with self.subTest(bad), self.assertRaisesRegex(self.frappe.ValidationError, "Use as is, Rework or Scrap"):
                self.api.set_disposition("E1", "L1", bad)
        self.assertIsNone(self.line["disposition_of_stock"])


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
            "PLM Document": [{"name": "open", "state": "Released", "external_visible": 1,
                              "file": "/private/files/a.pdf"},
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
        for share in ("S1", "S2", "gone"):
            with self.assertRaises(self.frappe.PermissionError):
                self.api.acknowledge(share)

    def test_a_filter_is_not_accepted_as_a_share(self):
        for share in ({"name": ["like", "%"]}, {"user": ["!=", ""]}, ["!=", ""], "", None):
            with self.assertRaises(self.frappe.ValidationError, msg=share):
                self.api.acknowledge(share)
        self.assertEqual([s["acknowledged"] for s in self.frappe.tables["PLM Supplier Share"]], [0, 0])

    def test_a_revision_with_no_file_asks_for_no_confirmation(self):
        self.frappe.tables["PLM Document"][0]["file"] = None
        self.assertEqual(self.api.get_shared_parts()[0]["to_confirm"], 0)
        with self.assertRaisesRegex(self.frappe.ValidationError, "no file to confirm"):
            self.api.acknowledge("S1")
        self.assertEqual(self.share["acknowledged"], 0)

    def test_a_shared_file_asks_for_confirmation_until_it_is_given(self):
        self.assertEqual(self.api.get_shared_parts()[0]["to_confirm"], 1)
        self.api.acknowledge("S1")
        self.assertEqual(self.api.get_shared_parts()[0]["to_confirm"], 0)

    def test_cannot_acknowledge_a_part_that_is_not_shown(self):
        for state in ("Draft", "Obsolete"):
            self.frappe.tables["PLM Item Revision"][0]["state"] = state
            with self.assertRaises(self.frappe.PermissionError):
                self.api.acknowledge("S1")
            self.assertEqual(self.share["acknowledged"], 0, state)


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
