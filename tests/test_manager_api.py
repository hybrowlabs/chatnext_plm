# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The reads behind the PLM Manager screens."""
import datetime
import unittest

from tests.fake_frappe import NOW
from tests.test_eco_release_controller import ECOControllerCase


class TestManagerApi(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        self.api = self.load("api.manager")
        self.frappe.tables.update({
            "User": [{"name": u, "full_name": u.title(), "enabled": 1} for u in ("asha", "kiran", "meera")],
            "PLM ECO": [], "PLM ECO Item": [], "PLM ECO Approval": [], "PLM BOM": [], "PLM BOM Line": [],
        })
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))

    def preview(self, effective_date=None, **values):
        doc = self.eco(**values)
        doc.effective_date = effective_date
        doc.check_permission = lambda ptype: None
        doc.title = "Thicker plate"
        self.frappe.get_doc = lambda doctype, name: doc
        return self.api.get_release_preview(doc.name)

    def test_preview_lists_what_release_will_change(self):
        result = self.preview(state="Approved")
        self.assertEqual([(c["name"], c["now"], c["after"]) for c in result["changes"]],
                         [("P-B", "Draft", "Released"), ("P-A", "Released", "Obsolete")])
        self.assertTrue(result["can_release"], result["blockers"])

    def test_a_released_change_keeps_what_it_changed_and_shows_the_sync(self):
        doc = self.eco(state="Approved")
        doc.state = "Released"
        doc.save()
        doc.check_permission, doc.title = (lambda ptype: None), "t"
        self.frappe.tables["PLM Item Revision"][1].update(sync_status="Failed", sync_error="No UOM")
        result = self.api.get_release_preview(doc.name)
        self.assertEqual(
            [(c["name"], c["now"], c["after"], c["sync_status"]) for c in result["changes"]],
            [("P-B", "Draft", "Released", "Failed"), ("P-A", "Released", "Obsolete", None)])
        self.assertEqual(result["changes"][0]["sync_error"], "No UOM")

    def test_a_change_released_without_a_record_still_lists_its_records(self):
        self.revisions(("P-A", "Obsolete"), ("P-B", "Released"))
        self.frappe.tables["PLM Item Revision"][1]["eco"] = "ECO-1"
        result = self.preview(state="Released")
        self.assertEqual([(c["name"], c["now"], c["after"]) for c in result["changes"]],
                         [("P-B", "", "Released"), ("P-A", "", "Obsolete")])

    def test_preview_flags_a_release_before_the_effective_date(self):
        self.assertEqual(self.preview(effective_date="2099-01-04")["early_for"], "2099-01-04")
        for date in (None, "2000-01-04"):
            self.assertIsNone(self.preview(effective_date=date)["early_for"])

    def test_preview_says_what_stops_the_release(self):
        result = self.preview(state="In Approval", decision="Pending")
        self.assertFalse(result["can_release"])
        self.assertIn({"check": "approvals", "ok": False}, result["checks"])

    def test_preview_offers_to_ask_the_planner_once(self):
        def stock(result):
            check, = [c for c in result["checks"] if c["check"] == "stock_decision"]
            return check["ok"], check["asked"], result["can_ask_planners"]

        self.assertEqual(stock(self.preview(state="Approved")), (False, False, True))
        self.assertEqual(stock(self.preview(state="In Approval")), (False, False, False))
        self.frappe.tables["ToDo"] = [
            {"name": "T", "reference_type": "PLM ECO", "reference_name": "ECO-1", "status": "Open",
             "allocated_to": "asha", "description": "Stock decision needed: ECO-1"}]
        # Somebody who is no longer a planner cannot answer, so the manager can ask again.
        self.assertEqual(stock(self.preview(state="Approved")), (False, False, True))
        self.frappe.tables["User"] = [{"name": "asha", "enabled": 1}]
        self.frappe.tables["Has Role"] = [{"role": "PLM Planner", "parenttype": "User", "parent": "asha"}]
        self.assertEqual(stock(self.preview(state="Approved")), (False, True, False))

    def test_a_new_part_needs_no_stock_decision(self):
        result = self.preview(state="Approved", items=((None, "P-B"),))
        self.assertFalse(result["can_ask_planners"])
        self.assertIn({"check": "stock_decision", "asked": False, "ok": True}, result["checks"])

    def test_preview_reports_a_component_that_is_not_released(self):
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "state": "Draft"}]
        self.frappe.tables["PLM Item Revision"].append({"name": "Q-A", "state": "Draft", "part_number": "Q"})
        self.frappe.tables["PLM BOM Line"] = [
            {"parent": "BOM-P-B", "parenttype": "PLM BOM", "component_type": "PLM Item Revision",
             "component": "Q-A"}]
        doc = self.eco(state="Approved")
        doc.affected_items[0]["bom_to"] = "BOM-P-B"
        doc.check_permission, doc.title = (lambda ptype: None), "t"
        self.frappe.get_doc = lambda doctype, name: doc
        result = self.api.get_release_preview(doc.name)
        self.assertEqual(result["blockers"], ["BOM-P-B: component Q-A is not Released"])

    def test_today_lists_ready_changes_and_reviews_without_one(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "title": "a", "state": "Approved", "submitted_on": NOW, "modified": NOW},
            {"name": "E2", "title": "b", "state": "In Approval", "submitted_on": NOW, "modified": NOW}]
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": "E2", "parenttype": "PLM ECO", "item_revision_to": "N-B", "bom_to": None}]
        self.frappe.tables["PLM ECO Approval"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "decision": "Approved"}]
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "N-B", "state": "In Review", "title": "on an ECO", "owner": "asha"},
            {"name": "F-A", "state": "In Review", "title": "first", "owner": "asha"},
            {"name": "X-A", "state": "Released", "sync_status": "Failed"}]
        today = self.api.get_today()
        self.assertEqual([(e["name"], e["approved"], e["approvals"]) for e in today["ready"]],
                         [("E1", 1, 1)])
        self.assertEqual([(r["name"], r["by"]) for r in today["in_review"]], [("F-A", "Asha")])
        self.assertEqual(today["counts"], {"ready": 1, "stuck": 0, "failed_syncs": 1})

    def test_today_lists_change_requests_that_wait(self):
        self.frappe.tables["PLM ECR"] = [
            {"name": name, "title": name, "severity": "High", "state": state, "owner": owner,
             "linked_eco": eco}
            for name, state, owner, eco in (
                ("R1", "Submitted", "asha", None), ("R2", "Submitted", "me@example.com", None),
                ("R3", "Approved", "me@example.com", None), ("R4", "Approved", "asha", "E1"),
                ("R5", "Draft", "asha", None))]
        rows = self.api.get_today()["change_requests"]
        self.assertEqual([(r["name"], r["next"], r["by"]) for r in rows],
                         [("R1", "To decide", "Asha"),
                          ("R3", "Approved, needs a change order", "me@example.com")])

    def test_pending_approvals_of_stuck_changes_list_who_can_take_them(self):
        self.frappe.tables["Has Role"] = [
            {"role": role, "parent": user, "parenttype": "User"} for role, user in
            (("Design Lead", "asha"), ("Design Lead", "kiran"), ("Design Lead", "meera"),
             ("PLM Approver", "asha"), ("PLM Approver", "kiran"), ("PLM Approver", "meera"))]
        old, fresh = NOW.replace(year=NOW.year - 1), NOW
        self.frappe.tables["PLM ECO"] = [
            {"name": name, "title": name, "state": "In Approval", "submitted_on": when,
             "modified": when, "owner": "asha", "requested_by": "asha"}
            for name, when in (("E1", old), ("E2", fresh))]
        self.frappe.tables["PLM ECO Approval"] = [
            {"name": parent + "-r", "parent": parent, "parenttype": "PLM ECO",
             "approver_role": "Design Lead", "user": "kiran", "decision": "Pending"}
            for parent in ("E1", "E2")]
        rows = self.api.get_pending_approvals()
        self.assertEqual([(r["eco"], r["row"], r["waiting_on"]) for r in rows],
                         [("E1", "E1-r", "Kiran")])
        self.assertEqual(rows[0]["approvers"],
                         [{"eco": "E1", "row": "E1-r", "user": "meera", "full_name": "Meera"}])

    def test_an_approval_waits_from_the_day_its_stage_was_asked(self):
        old = NOW - datetime.timedelta(days=30)
        self.frappe.tables["PLM ECO"] = [
            {"name": name, "title": name, "state": "In Approval", "submitted_on": old, "modified": old,
             "owner": "asha", "requested_by": "asha"} for name in ("E1", "E2", "E3")]
        self.frappe.tables["PLM ECO Approval"] = [
            {"name": "%s-%d" % (eco, stage), "parent": eco, "parenttype": "PLM ECO", "stage": stage,
             "approver_role": "Design Lead", "decision": "Pending" if days is None else "Approved",
             "decided_on": None if days is None else NOW - datetime.timedelta(days=days)}
            for eco, stage, days in (("E1", 1, None), ("E1", 2, None), ("E2", 1, 1), ("E2", 2, None),
                                     ("E3", 1, 8), ("E3", 2, None))]
        self.assertEqual([(r["row"], r["days_waiting"]) for r in self.api.get_pending_approvals()],
                         [("E1-1", 30), ("E3-2", 8)])

    def test_approvers_must_hold_the_role_be_able_to_decide_and_not_be_the_author(self):
        self.frappe.tables["Has Role"] = [
            {"role": role, "parent": user, "parenttype": "User"} for role, user in
            (("Design Lead", "asha"), ("Design Lead", "kiran"), ("Design Lead", "meera"),
             ("PLM Approver", "asha"), ("PLM Approver", "kiran"))]
        doc = self.eco(state="In Approval", decision="Pending")
        doc.approvals[0].update(name="row1", approver_role="Design Lead")
        doc.requested_by = "asha"
        doc.check_permission = lambda ptype: None
        self.frappe.get_doc = lambda doctype, name: doc
        self.assertEqual(self.api.get_approvers(doc.name, "row1"),
                         [{"user": "kiran", "full_name": "Kiran"}])
        doc.approvals[0].user = "kiran"  # already holds it
        self.assertEqual(self.api.get_approvers(doc.name, "row1"), [])
        with self.assertRaises(self.frappe.ValidationError):
            self.api.get_approvers(doc.name, "nope")

    def test_schedule_leaves_out_cancelled_changes_and_dates_the_decision(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "state": "Approved", "requested_by": "asha"},
            {"name": "E2", "state": "Cancelled"}]
        self.frappe.tables["PLM ECO Approval"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "decided_on": d} for d in ("2026-01-02", "2026-01-05")]
        self.assertEqual(
            [(e["name"], e["decided_on"], e["requested_by_name"]) for e in self.api.get_schedule()],
            [("E1", "2026-01-05", "Asha")])

    def test_schedule_gives_the_day_a_change_lands_and_its_colours(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "state": "In Approval"},
            {"name": "E2", "state": "Approved", "effective_date": "2027-01-04"},
            {"name": "E3", "state": "Rejected", "effective_date": "2027-01-04"}]
        self.frappe.tables["PLM ECO Approval"] = [
            {"parent": "E3", "parenttype": "PLM ECO", "decided_on": "2026-12-12 10:00:00"}]
        self.assertEqual(
            [(e["lands_on"], e["theme"], e["color"]) for e in self.api.get_schedule()],
            [(None, "amber", "orange"), ("2027-01-04", "green", "green"), ("2026-12-12", "red", "pink")])

    def test_schedule_keeps_open_changes_and_those_done_in_the_period(self):
        long_ago, recent = "2025-02-01", "2026-01-10"
        self.frappe.utils.nowdate = lambda: "2026-01-20"
        self.frappe.tables["PLM ECO"] = [
            {"name": "open", "state": "Approved", "modified": long_ago},
            {"name": "draft", "state": "Draft", "modified": long_ago},
            {"name": "old", "state": "Released", "released_on": long_ago, "modified": long_ago},
            # Saved again lately, for another reason than its release.
            {"name": "touched", "state": "Released", "released_on": long_ago, "modified": recent},
            {"name": "new", "state": "Released", "released_on": recent, "modified": recent},
            {"name": "late", "state": "Released", "effective_date": "2025-09-01",
             "released_on": recent, "modified": recent},
            {"name": "later", "state": "Released", "effective_date": "2026-03-01",
             "modified": long_ago},
            {"name": "refused", "state": "Rejected", "modified": recent},
            {"name": "gone", "state": "Cancelled", "modified": recent}]
        self.frappe.tables["PLM ECO Approval"] = [
            {"parent": "refused", "parenttype": "PLM ECO", "decided_on": recent}]

        def shown(*days):
            return [e["name"] for e in self.api.get_schedule(*days)]

        near = ["open", "draft", "new", "late", "later", "refused"]
        self.assertEqual(shown(), near)
        # The page sends the period as text.
        self.assertEqual(shown("365"), ["open", "draft", "old", "touched", *near[2:]])
        self.assertEqual(shown("0"), shown("365"))
        self.assertEqual(shown("5"), ["open", "draft", "later"])

    def test_a_period_that_is_not_a_number_is_refused_with_the_reason(self):
        for call in (self.api.get_schedule, self.api.get_stuck_ecos):
            for value in ("soon", ["5"], None):
                with self.subTest(call=call.__name__, value=value), \
                        self.assertRaisesRegex(self.frappe.ValidationError, "whole number"):
                    call(value)

    def test_schedule_words_its_dates_the_way_the_other_lists_do(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "state": "Approved", "submitted_on": "2001-12-08 09:00:00",
             "effective_date": "2002-01-04"},
            {"name": "E2", "state": "Draft"}]
        self.assertEqual([(e["submitted"], e["landed"]) for e in self.api.get_schedule()],
                         [("8 Dec 2001", "4 Jan 2002"), ("", "")])

    def test_recent_syncs_are_the_latest_successful_attempts(self):
        self.frappe.tables["PLM Sync Log"] = [
            {"name": "L1", "source": "P-A", "result": "Success", "timestamp": "2001-12-08 09:05:00"},
            {"name": "L2", "source": "P-B", "result": "Failed", "timestamp": "2001-12-09 09:00:00"},
            {"name": "L3", "source": "P-C", "result": "Success", "timestamp": "2001-12-10 17:30:00"}]
        asked, get_list = {}, self.frappe.get_list
        self.frappe.get_list = lambda doctype, **kwargs: asked.update(kwargs) or get_list(doctype, **kwargs)
        self.assertEqual([(r["source"], r["when"]) for r in self.api.get_recent_syncs()],
                         [("P-A", "8 Dec 2001, 09:05"), ("P-C", "10 Dec 2001, 17:30")])
        # the fake database does not sort or cut, so check what was asked of it
        self.assertEqual((asked["order_by"], asked["limit_page_length"]), ("timestamp desc", 10))
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_recent_syncs()

    def test_release_sync_shows_the_eco_records_or_every_failure(self):
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "P-B", "eco": "E1", "sync_status": "Synced"},
            {"name": "Z-A", "eco": "E0", "sync_status": "Failed"}]
        self.assertEqual([r["name"] for r in self.api.get_release_sync("E1")], ["P-B"])
        self.assertEqual([r["name"] for r in self.api.get_release_sync()], ["Z-A"])

    def test_other_roles_are_refused(self):
        self.frappe.roles = ["PLM Engineer"]
        for call in (self.api.get_today, self.api.get_schedule, self.api.get_release_sync):
            with self.assertRaises(self.frappe.PermissionError):
                call()


if __name__ == "__main__":
    unittest.main()
