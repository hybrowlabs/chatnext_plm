# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What the engineer, manager and setup pages show and refuse (#853)."""
import datetime
import json
import sys
import types

from chatnext_plm import permissions_matrix as pm
from tests.fake_frappe import FrappeTest, Row
from tests.test_eco_release_controller import ECOControllerCase
from tests.test_engineer_api import Doc
from tests.test_invites import User

ME = "me@example.com"
OTHER = "other@example.com"
DAY = datetime.timedelta(days=1)
TODAY = datetime.datetime(2026, 1, 20)


class TestEngineer(FrappeTest):
    def setUp(self):
        super().setUp()
        frappe = self.frappe
        frappe.roles, frappe.written = ["PLM Engineer"], []
        frappe.new_doc = lambda doctype: Doc(frappe, doctype)
        frappe.get_doc = lambda doctype, name: Doc(frappe, doctype, frappe._select(doctype, name)[0])
        workflow = types.ModuleType("frappe.model.workflow")
        workflow.get_transitions = lambda doc: []
        workflow.has_approval_access = lambda user, doc, transition: True
        sys.modules.update({"frappe.model": types.ModuleType("frappe.model"), "frappe.model.workflow": workflow})
        frappe.tables.update({
            "PLM Item Revision": [
                {"name": "P-A", "part_number": "P", "revision": "A", "title": "Plate", "state": "Released"},
                {"name": "P-B", "part_number": "P", "revision": "B", "title": "Plate", "state": "Draft",
                 "previous_revision": "P-A", "owner": ME},
                {"name": "Q-A", "part_number": "Q", "revision": "A", "title": "Frame", "state": "Released",
                 "owner": ME}],
            "PLM Document": [], "PLM Document Link": [], "PLM BOM": [], "PLM BOM Line": [], "Item": [],
            "PLM ECO": [], "PLM ECO Item": [], "PLM ECO Approval": [], "User": []})
        self.api = self.load("api.engineer")

    def bom(self, name, revision, state="Draft", **values):
        row = dict({"name": name, "item_revision": revision, "state": state, "quantity": 1, "lines": []}, **values)
        self.frappe.tables["PLM BOM"].append(row)
        return row

    def line(self, bom, component):
        self.frappe.tables["PLM BOM Line"].append({
            "parent": bom, "parenttype": "PLM BOM", "component": component, "qty": 1,
            "component_type": "PLM Item Revision"})

    def test_the_home_lists_the_callers_own_work(self):
        self.frappe.tables["PLM Item Revision"].append({"name": "R-A", "state": "Draft", "owner": OTHER})
        eco = {"state": "In Approval", "title": "x"}
        self.frappe.tables["PLM ECO"] = [
            dict(eco, name="E1", requested_by=ME), dict(eco, name="E2", requested_by=OTHER),
            dict(eco, name="E3", requested_by=ME, state="Rejected")]
        self.frappe.tables["PLM Document"] = [
            {"name": "D1", "title": "Mine", "checked_out_by": ME}, {"name": "D2", "title": "Theirs", "checked_out_by": OTHER},
            {"name": "D3", "title": "Free", "checked_out_by": None}]
        home = self.api.get_workbench()
        self.assertEqual([d["name"] for d in home["drafts"]], ["P-B"])
        self.assertEqual([(e["name"], "rejection" in e) for e in home["ecos"]], [("E1", False), ("E3", True)])
        self.assertEqual([d["name"] for d in home["checked_out"]], ["D1"])

    def test_a_document_held_by_someone_else_does_not_hold_up_a_draft(self):
        self.frappe.tables["PLM Document Link"] = [
            {"parent": "P-B", "parenttype": "PLM Item Revision", "document": "D2"}]
        self.frappe.tables["PLM Document"] = [{"name": "D2", "title": "Theirs", "checked_out_by": OTHER}]
        self.assertNotIn("Theirs", str(self.api.get_workbench()["drafts"][0]["waiting_on"]))

    def test_a_cancelled_bom_does_not_count_as_the_bom_of_a_draft(self):
        without = self.api.get_workbench()["drafts"][0]["waiting_on"]
        self.bom("B1", "P-B", "Cancelled")
        self.assertEqual(self.api.get_workbench()["drafts"][0]["waiting_on"], without)
        self.assertIsNone(self.api.get_part("P-B")["bom"])
        self.bom("B2", "P-B")
        self.assertNotEqual(self.api.get_workbench()["drafts"][0]["waiting_on"], without)
        self.assertEqual(self.api.get_part("P-B")["bom"], "B2")

    def test_an_assembly_the_caller_cannot_read_is_not_listed(self):
        self.bom("B1", "Q-A")
        self.line("B1", "P-A")
        self.assertEqual([w["parent"] for w in self.api.get_part("P-A")["where_used"]], ["Q-A"])
        self.hide("PLM Item Revision", "Q-A")
        self.assertEqual(self.api.get_part("P-A")["where_used"], [])

    def test_a_new_revision_is_offered_only_to_who_may_create_one(self):
        self.assertTrue(self.api.get_part("Q-A")["can_revise"])
        self.frappe.denied = {("PLM Item Revision", "create")}
        self.assertFalse(self.api.get_part("Q-A")["can_revise"])
        self.frappe.denied, self.frappe.roles = set(), ["PLM Viewer"]
        self.assertFalse(self.api.get_part("Q-A")["can_revise"])

    def test_class_attributes_stay_when_only_other_fields_are_sent(self):
        self.frappe.tables["PLM Item Revision"][1]["class_attributes"] = '{"finish": "matt"}'
        self.api.save_part({"title": "New"}, name="P-B")
        self.assertEqual(self.frappe.written[0][1].class_attributes, '{"finish": "matt"}')
        self.api.save_part({"class_attributes": '{"finish": "gloss"}'}, name="P-B")
        self.assertEqual(self.frappe.written[1][1].class_attributes, '{"finish": "gloss"}')

    def test_no_bom_action_is_offered_without_write_access(self):
        # The part was released without its BOM, which a manager can still send on.
        self.frappe.roles = ["PLM Engineer", "PLM Manager"]
        self.bom("B1", "Q-A", modified="t1", bom_type="Manufacturing", quantity=4)
        bom = self.api.get_bom("Q-A")
        self.assertEqual((bom["state"], bom["quantity"], bom["bom_type"], bom["modified"]),
                         ("Draft", 4, "Manufacturing", "t1"))
        self.assertTrue(bom["left_behind"] and bom["actions"])
        self.frappe.denied = {("PLM BOM", "write")}
        self.assertEqual(self.api.get_bom("Q-A")["actions"], [])

    def test_a_removed_component_without_a_title_is_named_by_its_code(self):
        self.bom("B1", "P-A", lines=[Row(component="X-9", component_type="Item", qty=1)])
        self.bom("B2", "P-B")
        self.line("B1", "X-9")
        self.assertEqual(self.api.get_bom("P-B")["removed"], ["X-9"])

    def test_two_revisions_are_compared_only_when_both_boms_can_be_read(self):
        missing = "There is no BOM you can read on both revisions."
        self.assertEqual(self.api.get_compare("P-B")["missing"], missing)
        self.bom("B2", "P-B")
        self.assertEqual(self.api.get_compare("P-B")["missing"], missing)
        self.bom("B1", "P-A")
        self.assertEqual(self.api.get_compare("P-B")["missing"], "")

    def test_saving_changes_the_bom_of_this_revision_and_keeps_its_quantity(self):
        self.bom("B-OTHER", "Q-A", quantity=3)
        self.bom("B-MINE", "P-B", quantity=10)
        self.assertEqual(self.api.save_bom("P-B", []), "B-MINE")
        self.assertEqual(self.frappe.written[0][1].quantity, 10)

    def test_a_bom_someone_else_created_meanwhile_is_not_overwritten(self):
        self.bom("B1", "P-B", modified="t1")
        with self.assertRaisesRegex(self.frappe.ValidationError, "changed since you opened it"):
            self.api.save_bom("P-B", [], modified="")
        self.frappe.tables["PLM BOM"] = []
        self.api.save_bom("P-B", [], modified="")
        self.assertEqual([kind for kind, _ in self.frappe.written], ["insert"])

    def test_items_are_offered_only_when_they_can_be_used_and_read(self):
        self.frappe.tables["Item"] = [
            {"name": name, "item_name": title, "disabled": disabled, "is_fixed_asset": asset}
            for name, title, disabled, asset in (("BOLT", "Bolt", 0, 0), ("NUT", "Nut", 0, 0),
                                                 ("OLD-BOLT", "Bolt", 1, 0), ("BOLT-PRESS", "Bolt press", 0, 1))]

        def items(*args):
            return [r["name"] for r in self.api.search_components(*args) if r["component_type"] == "Item"]
        self.assertEqual(items("bolt"), ["BOLT"])
        self.assertEqual(items(), ["BOLT", "NUT"])
        self.frappe.denied = {("Item", "read")}
        self.assertEqual(items(), [])

    def test_a_document_that_is_not_a_draft_cannot_be_checked_out_or_in(self):
        document = {"name": "D1", "state": "Draft", "checked_out_by": None,
                    "versions": [Row(version=1, checked_in_by=OTHER)]}
        self.frappe.tables["PLM Document"] = [document]

        def flags():
            found = self.api.get_document("D1")
            return bool(found["can_check_out"]), bool(found["can_check_in"])
        self.assertEqual(flags(), (True, False))
        document["checked_out_by"] = ME
        self.assertEqual(flags(), (False, True))
        document["state"] = "Released"
        self.assertEqual(flags(), (False, False))
        document["checked_out_by"] = None
        self.assertEqual(flags(), (False, False))

    def test_who_checked_a_version_in_is_named(self):
        document = {"name": "D1", "state": "Draft", "versions": [
            Row(version=1, checked_in_by=OTHER), Row(version=2, checked_in_by="gone@example.com"), Row(version=3)]}
        self.frappe.tables["PLM Document"] = [document]
        self.frappe.tables["User"] = [{"name": OTHER, "full_name": "Olga Other"}]
        self.assertEqual([v["by"] for v in self.api.get_document("D1")["versions"]],
                         [None, "gone@example.com", "Olga Other"])
        document["versions"] = None
        self.assertEqual(self.api.get_document("D1")["versions"], [])

    def test_a_rejection_names_who_rejected_and_why(self):
        rows = [{"decision": "Approved", "user_name": "Ann", "comment": "fine"},
                {"decision": "Rejected", "user_name": None, "approver_role": "PLM Approver", "comment": "too thin"},
                {"decision": "Rejected", "user_name": "Ben", "comment": None}]
        self.assertEqual(self.api._rejection(rows), "PLM Approver: too thin; Ben: ")

    def test_a_change_can_be_submitted_only_with_write_access(self):
        self.frappe.tables["PLM ECO"] = [{"name": "E1", "state": "Draft"}]
        change = self.api.get_change("E1")
        self.assertTrue(change["can_submit"])
        self.assertEqual(change["items"], [])
        self.frappe.tables["PLM ECO"][0]["affected_items"] = [Row(name="L1", item_revision_to="P-B")]
        self.assertEqual([i["item_revision_to"] for i in self.api.get_change("E1")["items"]], ["P-B"])
        self.frappe.denied = {("PLM ECO", "write")}
        self.assertFalse(self.api.get_change("E1")["can_submit"])

    def test_a_new_part_has_no_earlier_revision_to_replace(self):
        self.frappe.tables["PLM Item Revision"][1]["previous_revision"] = None
        self.frappe.utils.cint = int
        self.api.create_change("P-B", "New", "Change", "first")
        line, = self.frappe.written[0][1].affected_items
        self.assertEqual((line.item_revision_from, line.item_revision_to), (None, "P-B"))


class TestManager(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables.update({
            "PLM ECO": [], "PLM ECO Item": [], "PLM ECO Approval": [], "PLM ECR": [], "PLM BOM": [],
            "PLM Item Revision": [], "PLM BOM Line": [], "User": [], "Has Role": []})
        self.api = self.load("api.manager")

    def change(self, name, state, days=10, **values):
        self.frappe.tables["PLM ECO"].append(dict(
            {"name": name, "title": name, "state": state, "submitted_on": TODAY - days * DAY,
             "modified": TODAY - days * DAY, "owner": OTHER}, **values))

    def approval(self, eco, **values):
        self.frappe.tables["PLM ECO Approval"].append(dict(
            {"name": "row%d" % len(self.frappe.tables["PLM ECO Approval"]), "parent": eco, "parenttype": "PLM ECO",
             "approver_role": "PLM Approver", "decision": "Pending"}, **values))

    def test_only_open_changes_are_stuck_and_each_says_what_it_waits_for(self):
        for name, state in (("E1", "Submitted"), ("E2", "In Approval"), ("E3", "Approved"),
                            ("E4", "Released"), ("E5", "Cancelled")):
            self.change(name, state)
            self.approval(name)
        self.assertEqual({e["name"]: e["waiting_on"] for e in self.api.get_stuck_ecos()},
                         {"E1": "", "E2": "PLM Approver", "E3": "release"})

    def test_a_revision_on_a_closed_change_still_needs_a_change_order(self):
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "P-B", "title": "Plate", "state": "In Review", "owner": OTHER},
            {"name": "Q-B", "title": "Clip", "state": "In Review", "owner": None}]
        self.frappe.tables["PLM BOM"] = [{"name": "B1", "item_revision": "P-B", "state": "In Review", "owner": OTHER}]
        self.change("E1", "Cancelled")
        self.frappe.tables["PLM ECO Item"] = [{"parent": "E1", "parenttype": "PLM ECO", "item_revision_to": "P-B"}]
        self.assertEqual([(r["name"], r["title"], r["part"], r["by"]) for r in self.api.get_today()["in_review"]],
                         [("P-B", "Plate", "P-B", OTHER), ("Q-B", "Clip", "Q-B", None), ("B1", "P-B", "P-B", OTHER)])
        self.frappe.tables["PLM ECO"][0]["state"] = "In Approval"
        self.assertEqual([r["name"] for r in self.api.get_today()["in_review"]], ["Q-B", "B1"])

    def test_requests_that_are_not_submitted_or_approved_do_not_wait(self):
        self.frappe.tables["PLM ECR"] = [
            {"name": state, "title": state, "state": state, "owner": OTHER}
            for state in ("Draft", "Submitted", "Approved", "Rejected")]
        self.assertEqual([r["name"] for r in self.api.get_today()["change_requests"]], ["Submitted", "Approved"])

    def test_a_ready_change_counts_its_approvals(self):
        self.change("E1", "Approved")
        self.approval("E1", decision="Approved")
        self.approval("E1")
        ready, = self.api.get_today()["ready"]
        self.assertEqual((ready["approved"], ready["approvals"]), (1, 2))

    def test_the_release_names_components_that_would_not_be_released(self):
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "OLD-A", "state": "Released"}, {"name": "NEW-A", "state": "Draft"},
            {"name": "LATE-A", "state": "Draft"}]
        line = {"parenttype": "PLM BOM", "component_type": "PLM Item Revision"}
        self.frappe.tables["PLM BOM Line"] = [
            dict(line, parent="B1", component="OLD-A"), dict(line, parent="B1", component="NEW-A"),
            dict(line, parent="B1", component="LATE-A"),
            dict(line, parent="B1", component="BOLT", component_type="Item"),
            dict(line, parent="B0", component="LATE-A")]  # B0 is retired by the same change
        plan = {"boms": {"B1": "Released", "B0": "Obsolete"}, "revisions": {"NEW-A": "Released"}}
        self.assertEqual(self.api._refused_components(plan), ["B1: component LATE-A is not Released"])
        self.frappe.tables["Item"] = [{"name": "BOLT", "disabled": 1}]
        self.assertEqual(self.api._refused_components(plan), [
            "B1: ERPNext does not accept Item BOLT on a BOM (disabled)", "B1: component LATE-A is not Released"])

    def test_a_question_that_is_already_open_is_not_asked_again(self):
        self.change("E1", "Approved", affected_items=[{"item_revision_from": "P-A"}])
        notifications, asked = self.api.notifications, []
        notifications.ask_planners = lambda eco: asked.append(eco) or 1
        notifications.planners_asked = lambda eco: True
        self.assertIsNone(self.api.ask_planners("E1"))
        self.assertEqual(asked, [])

    def test_only_open_approvals_of_changes_in_approval_are_listed(self):
        self.change("E1", "In Approval")
        self.change("E2", "Approved")
        self.frappe.tables["Has Role"] = [
            {"parent": u, "parenttype": "User", "role": "PLM Approver"} for u in ("ann@example.com", OTHER)]
        self.frappe.tables["User"] = [
            {"name": "ann@example.com", "full_name": None, "enabled": 1}, {"name": OTHER, "full_name": "Olga", "enabled": 1}]
        for eco, decision in (("E1", "Approved"), ("E1", None), ("E1", "Pending"), ("E2", "Pending")):
            self.approval(eco, decision=decision)
        found = self.api.get_pending_approvals()
        self.assertEqual([(r["eco"], r["row"], r["waiting_on"]) for r in found],
                         [("E1", "row1", "PLM Approver"), ("E1", "row2", "PLM Approver")])
        # The owner of the change is no choice.
        self.assertEqual([a["user"] for a in found[0]["approvers"]], ["ann@example.com"])

    def test_the_schedule_reaches_back_exactly_as_far_as_asked(self):
        for name, state, days, values in (
                ("LANDED", "Released", 30, {"effective_date": "2026-01-10"}),
                ("LANDED-BEFORE", "Released", 30, {"effective_date": "2026-01-09"}),
                ("RELEASED-LATE", "Released", 30, {"effective_date": "2025-12-01", "released_on": "2026-01-10"}),
                ("NO-DATE", "Released", 30, {}), ("OPEN", "Draft", 30, {})):
            self.change(name, state, days, modified="2026-01-15", **values)
        self.assertEqual([c["name"] for c in self.api.get_schedule(10)], ["LANDED", "RELEASED-LATE", "OPEN"])

    def test_a_change_lands_on_its_date_its_release_or_its_decision(self):
        self.change("DATED", "Released", effective_date="2026-01-05", released_on="2026-01-07")
        self.change("RELEASED", "Released", released_on="2026-01-07 10:00:00")
        self.change("DECIDED", "Approved")
        self.change("DRAFT", "Draft", submitted_on=None)
        self.approval("DECIDED", decision="Approved", decided_on="2026-01-08 10:00:00")
        self.approval("DECIDED")
        found = {c["name"]: (c["starts_on"], c["lands_on"]) for c in self.api._dated_changes()}
        self.assertEqual(found, {"DATED": ("2026-01-10", "2026-01-05"), "RELEASED": ("2026-01-10", "2026-01-07"),
                                 "DECIDED": ("2026-01-10", "2026-01-08"), "DRAFT": (None, None)})


class TestReleasePreview(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables.update({"PLM BOM": [], "PLM BOM Line": []})
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))
        self.api = self.load("api.manager")

    def preview(self, summary=None, effective_date=None):
        doc = self.eco()
        doc.title, doc.impact_summary, doc.effective_date = "t", summary, effective_date
        return self.api.get_release_preview("ECO-1")

    def impact(self, summary=None):
        return [c["ok"] for c in self.preview(summary)["checks"] if c["check"] == "impact"]

    def test_the_impact_check_is_shown_only_for_a_type_that_requires_it(self):
        self.assertEqual(self.impact(), [])
        self.frappe.tables["PLM ECO Type"][0]["requires_impact_analysis"] = 1
        self.assertEqual([self.impact(text) for text in (None, "  ", "Stock is low")], [[False], [False], [True]])

    def test_a_release_on_the_effective_date_is_not_early(self):
        self.assertIsNone(self.preview(effective_date="2026-01-20")["early_for"])
        self.assertEqual(self.preview(effective_date="2026-01-21")["early_for"], "2026-01-21")


class TestAdmin(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Administrator"]
        self.frappe.tables.update({"PLM Item Revision": [], "PLM BOM": [], "PLM Sync Log": []})
        self.api = self.load("api.admin")

    def test_a_failure_is_explained_by_a_failed_attempt(self):
        self.frappe.tables["PLM Item Revision"] = [{"name": "P-A", "sync_status": "Failed"}]
        log = {"source_doctype": "PLM Item Revision", "source": "P-A", "timestamp": TODAY}
        self.frappe.tables["PLM Sync Log"] = [
            dict(log, name="L1", result="Success", message="Created"), dict(log, name="L2", result="Failed", message="No unit")]
        self.assertEqual([row["message"] for row in self.api.get_health()["sync_failures"]], ["No unit"])

    def test_the_log_is_not_read_when_nothing_failed(self):
        self.frappe.get_list = None
        self.assertEqual(self.api.get_health()["sync_failures"], [])


class TestInvite(FrappeTest):
    """Uses its own small site: what is kept when one row of an invitation fails."""

    def setUp(self):
        super().setUp()
        f = self.frappe
        f.roles = ["System Manager"]
        f.tables.update({"User": [], "Has Role": [], "PLM ECO Type Role": [
            {"role": pm.APPROVER, "parenttype": "PLM ECO Type"}]})
        f.NameError = type("NameError", (Exception,), {})
        f.db.DataError = type("DataError", (Exception,), {})
        f.local = types.SimpleNamespace(message_log=[])
        f.get_message_log = lambda: []
        f.parse_json = json.loads
        f.utils.strip_html = lambda text: text
        f.utils.validate_email_address = lambda text: text if "@" in text else ""
        self.undone = []
        f.db.savepoint = lambda name: None
        f.db.rollback = lambda save_point: self.undone.append(save_point)
        f.get_doc = lambda values: User(self, {k: v for k, v in values.items() if k != "doctype"})
        self.refused = {}
        self.api = self.load("api.invites")
        self.api._mail_ready = lambda: False

    def store(self, user):
        self.frappe.tables["User"].append({"name": user.name, "email": user.email, "enabled": 1})
        self.frappe.tables["Has Role"] += [{"parent": user.name, "parenttype": "User", "role": r.role} for r in user.roles]

    def invite(self, count, **changes):
        return self.api.invite_people(json.dumps([
            dict({"full_name": "P%d" % n, "email": "p%d@example.com" % n, "role": pm.ENGINEER}, **changes)
            for n in range(count)]))["results"]

    def test_fifty_people_can_be_invited_at_a_time(self):
        self.assertEqual({r["status"] for r in self.invite(50)}, {"created"})
        with self.assertRaisesRegex(self.frappe.ValidationError, "at most 50"):
            self.invite(51)

    def test_a_refused_row_is_undone_and_gives_a_reason(self):
        self.refused["p0@example.com"] = self.frappe.ValidationError()
        row, = self.invite(1)
        self.assertEqual((row["status"], row["reason"]), ("failed", "ValidationError"))
        self.assertEqual(self.undone, [self.api.SAVEPOINT])

    def test_a_new_user_who_did_not_get_the_role_is_refused(self):
        class WithoutRoles(User):
            def save(self):
                self.roles.clear()
        self.frappe.get_doc = lambda values: WithoutRoles(self, values)
        row, = self.invite(1)
        self.assertEqual(row["status"], "failed")
        self.assertIn("The role was not added", row["reason"])

    def test_a_row_without_address_or_known_role_does_not_fill_a_gap(self):
        def missing(**row):
            found = self.api.get_invite_options(json.dumps([dict({"full_name": "A"}, **row)]))["warnings"]
            return [w["kind"] for w in found]
        nobody = [w["kind"] for w in self.api.get_invite_options("[]")["warnings"]]
        self.assertEqual(missing(email="", role=pm.ENGINEER), nobody)
        self.assertEqual(missing(email="a@example.com", role=pm.SYNC), nobody)
        self.assertNotEqual(missing(email="a@example.com", role=pm.ENGINEER), nobody)

    def test_a_caller_who_may_not_invite_learns_whom_to_ask(self):
        self.frappe.tables["User"] = [{"name": u, "enabled": 1, "full_name": n}
                                      for u, n in (("s@example.com", "Sam"), ("t@example.com", None))]
        self.frappe.tables["Has Role"] = [{"parent": u, "parenttype": "User", "role": "System Manager"}
                                          for u in ("s@example.com", "t@example.com")]
        self.assertEqual(self.api.get_invite_options()["ask"], [])
        self.frappe.roles = ["PLM Administrator"]
        self.assertEqual(self.api.get_invite_options()["ask"], ["Sam", "t@example.com"])


class TestReadiness(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Administrator"]
        self.seen = {}
        self.api = self.load("api.readiness")
        self.api.readiness = types.SimpleNamespace(
            ENGINEER=pm.ENGINEER, MANAGER=pm.MANAGER,
            mail=lambda *facts: self.seen.update(mail=facts),
            scheduler=lambda *facts: self.seen.update(scheduler=facts))

    def module(self, path, **names):
        parts = path.split(".")
        for n in range(2, len(parts) + 1):
            sys.modules.setdefault(".".join(parts[:n]), types.ModuleType(".".join(parts[:n])))
        vars(sys.modules[path]).update(names)

    def test_muted_mail_is_reported_without_asking_for_an_account(self):
        self.frappe.are_emails_muted = lambda: True
        self.module("frappe.email.doctype.email_account.email_account",
                    EmailAccount=types.SimpleNamespace(find_default_outgoing=lambda: self.fail("asked")))
        self.api._mail()
        self.assertEqual(self.seen["mail"], (True, True))

    def test_a_scheduler_that_is_switched_off_is_not_running(self):
        self.module("frappe.utils.scheduler", is_scheduler_inactive=lambda verbose: True,
                    is_schduler_process_running=lambda: True)
        self.api._scheduler()
        self.assertEqual(self.seen["scheduler"], (False, False))

    def test_an_empty_approver_row_or_one_of_a_deleted_type_is_left_out(self):
        self.frappe.tables.update({"PLM ECO Type": [{"name": "Change"}], "PLM ECO Type Role": [
            {"parent": parent, "parenttype": "PLM ECO Type", "role": role}
            for parent, role in (("Change", pm.APPROVER), ("Change", None), ("Deleted", pm.PLANNER))]})
        self.frappe.tables.update({"Has Role": [], "User": []})
        found, holders = self.api._types_and_holders()
        self.assertEqual(found, {"Change": [pm.APPROVER]})
        self.assertNotIn(pm.PLANNER, holders)
