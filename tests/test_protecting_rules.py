# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Rules that decide what a user may see or change, each at the edge where it could slip (#835)."""
import datetime
import sys
import types
import unittest

from chatnext_plm.logic import eco_logic, eco_release, revision as revision_logic
from tests.fake_frappe import FrappeTest, Row

VIEWER, ENGINEER = "viewer@example.com", "engineer@example.com"
DOCTYPES = ("item_revision", "bom", "document", "eco")


class Record(dict):
    def __init__(self, new=False, **values):
        super().__init__(values)
        self.is_new = lambda: new


class TestWhoseRolesCount(FrappeTest):
    """The hooks answer for the user they are asked about, else for the caller."""

    def setUp(self):
        super().setUp()
        self.frappe.db.escape = lambda value: "'%s'" % value
        self.frappe.tables["roles"] = {VIEWER: ["PLM Viewer"], ENGINEER: ["PLM Engineer"]}
        self.frappe.get_roles = lambda user: self.frappe.tables["roles"][user]
        self.permissions = self.load("permissions")

    def query(self, name, user=None):
        return getattr(self.permissions, name + "_query")(user)

    def may(self, name, doc, ptype="read", user=None):
        return getattr(self.permissions, name + "_has_permission")(doc, ptype, user)

    def test_another_user_is_judged_by_their_own_roles(self):
        for name in DOCTYPES:
            with self.subTest(name):
                self.frappe.session.user = ENGINEER
                self.assertNotEqual(self.query(name, VIEWER), "")
                self.assertFalse(self.may(name, Record(state="Draft"), user=VIEWER))
                self.frappe.session.user = "Administrator"
                self.assertNotEqual(self.query(name, VIEWER), "")
                self.assertFalse(self.may(name, Record(state="Draft"), user=VIEWER))
                self.frappe.session.user = VIEWER
                self.assertEqual(self.query(name, ENGINEER), "")
                self.assertTrue(self.may(name, Record(state="Draft"), user=ENGINEER))

    def test_without_a_user_the_caller_is_judged(self):
        for name in DOCTYPES:
            with self.subTest(name):
                self.frappe.session.user = VIEWER
                self.assertNotEqual(self.query(name), "")
                self.assertFalse(self.may(name, Record(state="Draft")))
                self.frappe.session.user = "Administrator"
                self.assertTrue(self.may(name, Record(state="Draft")))

    def test_an_extra_check_is_asked_about_the_same_user(self):
        asked = []
        self.permissions.extensions.allows = lambda doc, ptype, user: asked.append(user) or True
        self.frappe.session.user = ENGINEER
        self.may("bom", Record(state="Released"))
        self.may("bom", Record(state="Released"), user=VIEWER)
        self.assertEqual(asked, [ENGINEER, VIEWER])

    def test_a_hidden_state_is_open_only_to_a_record_being_created(self):
        self.frappe.session.user = VIEWER
        for new, ptype, allowed in ((True, "create", True), (False, "create", False),
                                    (True, "read", False), (False, "write", False)):
            with self.subTest(new=new, ptype=ptype):
                self.assertIs(self.may("bom", Record(new=new, state="Draft"), ptype), allowed)


def row(role="PLM Approver", **values):
    return dict({"approver_role": role}, **values)


class TestDecisions(unittest.TestCase):
    def test_only_approve_and_reject_are_decisions(self):
        for decision in ("Pending", "Released", "", None):
            rows = [row()]
            with self.subTest(decision), self.assertRaises(ValueError):
                eco_logic.apply_decision(rows, ["PLM Approver"], decision, "a")
            self.assertEqual(rows, [row()])

    def test_a_decided_row_is_not_decided_again(self):
        for decision in ("Approved", "Rejected"):
            self.assertFalse(eco_logic.can_decide(["PLM Approver"], row(decision=decision)))
            self.assertFalse(eco_logic.can_decide([], row(decision=decision, user="a"), "a"))

    def test_a_row_without_a_decision_is_pending(self):
        for empty in ({}, {"decision": None}, {"decision": ""}):
            waiting = row(**empty)
            with self.subTest(empty):
                self.assertTrue(eco_logic.can_decide(["PLM Approver"], waiting))
                self.assertEqual(eco_logic.current_rows([waiting]), [waiting])
                self.assertEqual(eco_logic.approval_status([row(decision="Approved"), waiting]), "pending")

    def test_only_administrator_may_decide_their_own_change(self):
        self.assertTrue(eco_logic.is_own_eco("a", "a", "b"))
        self.assertTrue(eco_logic.is_own_eco("b", "a", "b"))
        self.assertFalse(eco_logic.is_own_eco("c", "a", "b"))
        self.assertFalse(eco_logic.is_own_eco("Administrator", "Administrator", "b"))


class TestChangeEdges(unittest.TestCase):
    def test_a_range_may_start_and_end_at_the_same_point(self):
        for mode, (start, end) in eco_logic.EFFECTIVITY_RANGES.items():
            same = "2026-01-20" if mode == "Date" else "10"
            with self.subTest(mode):
                self.assertEqual(eco_logic.effectivity_errors(
                    {"effectivity_mode": mode, start: same, end: same}), [])

    def test_a_letter_revision_follows_the_numbered_ones(self):
        self.assertEqual(revision_logic.latest_revision(["9", "A", "10"]), "A")
        self.assertEqual(revision_logic.latest_revision(["9", "10"]), "10")

    def test_a_change_without_items_has_an_empty_impact_key(self):
        self.assertEqual(eco_logic.impact_key(None), [])

    def test_a_fully_decided_change_waits_since_its_submission(self):
        submitted = datetime.datetime(2026, 1, 1)
        eco = {"state": eco_logic.IN_APPROVAL, "submitted_on": submitted, "modified": None}
        decided = row(decision="Approved", decided_on=datetime.datetime(2026, 1, 5))
        self.assertEqual(eco_logic.asked_on(eco, [decided]), submitted)

    def test_only_an_earlier_stage_restarts_the_wait(self):
        def day(n):
            return datetime.datetime(2026, 1, n)

        eco = {"state": eco_logic.IN_APPROVAL, "submitted_on": day(1), "modified": None}
        waiting = row(stage=2)
        for stage, decided_on, since in ((1, day(5), day(5)), (2, day(5), day(1)), (1, None, day(1))):
            decided = row(stage=stage, decision="Approved", decided_on=decided_on)
            with self.subTest(stage=stage, decided_on=decided_on):
                self.assertEqual(eco_logic.asked_on(eco, [decided, waiting]), since)

    def test_a_bom_that_was_named_is_not_replaced_by_another(self):
        boms = [{"name": name, "item_revision": revision, "state": state, "bom_type": "Manufacturing"}
                for name, revision, state in (("OLD-1", "P-A", "Released"), ("OLD-2", "P-A", "Released"),
                                              ("NEW", "P-B", "Draft"))]
        change = {"item_revision_from": "P-A", "item_revision_to": "P-B", "bom_to": "NEW"}
        self.assertEqual(eco_release.affected_boms([dict(change, bom_from="OLD-2")], boms), [("OLD-2", "NEW")])

    def test_a_target_that_does_not_exist_is_left_to_the_link_check(self):
        revisions = {"P-A": {"state": "Released", "part_number": "P"}}
        self.assertEqual(eco_release.row_errors(
            [{"item_revision_from": "P-A", "item_revision_to": "P-B"}], revisions), [])


def revision(part, state, eco=None):
    return {"part_number": part, "state": state, "eco": eco}


class TestShareRows(FrappeTest):
    def test_a_controller_sees_every_share_and_a_supplier_their_own(self):
        model, document = types.ModuleType("frappe.model"), types.ModuleType("frappe.model.document")
        document.Document = Row
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        shares = self.load("chatnext_plm.doctype.plm_supplier_share.plm_supplier_share")
        self.frappe.db.escape = lambda value: "'%s'" % value
        for roles, seen in ((["PLM Document Controller"], True), (["PLM Supplier"], False),
                            (["PLM Supplier", "PLM Manager"], True)):
            self.frappe.roles = roles
            with self.subTest(roles):
                self.assertIs(shares.has_permission({"user": "other@example.com"}), seen)
                self.assertIs(shares.permission_query_conditions() == "", seen)
                self.assertTrue(shares.has_permission({"user": self.frappe.session.user}))


class TestReleasePlan(unittest.TestCase):
    """A release may retire only what it replaces."""

    def plan(self, rows, revisions, boms=None):
        return eco_release.plan_release("ECO-1", rows, revisions, boms or {})

    def boms(self, bom_from=None, bom_to=None, boms=None):
        rows = [{"item_revision_to": "P-B", "bom_from": bom_from, "bom_to": bom_to}]
        plan = self.plan(rows, {"P-B": revision("P", "Draft")}, boms)
        return plan["boms"], len(plan["errors"])

    def test_released_revisions_of_other_parts_stay_released(self):
        plan = self.plan([{"item_revision_from": "P-A", "item_revision_to": "P-B"}],
                         {"P-A": revision("P", "Released"), "P-B": revision("P", "Draft"),
                          "Q-A": revision("Q", "Released"), "P-C": revision("P", "In Review")})
        self.assertEqual(plan, {"errors": [], "boms": {}, "revisions": {"P-B": "Released", "P-A": "Obsolete"}})

    def test_a_second_run_changes_nothing(self):
        plan = self.plan([{"item_revision_from": "P-A", "item_revision_to": "P-B"}],
                         {"P-A": revision("P", "Obsolete"), "P-B": revision("P", "Released", "ECO-1")})
        self.assertEqual(plan, {"errors": [], "boms": {}, "revisions": {}})

    def test_a_retired_target_is_not_released_again_by_its_own_change(self):
        for state in ("Obsolete", "Cancelled"):
            plan = self.plan([{"item_revision_to": "P-B"}], {"P-B": revision("P", state, "ECO-1")})
            self.assertEqual((len(plan["errors"]), plan["revisions"]), (1, {}), state)

    def test_a_bom_is_replaced_only_by_another_of_its_type(self):
        service = {"state": "Released", "bom_type": "Service"}
        boms = {"OLD": service, "NEW": dict(service, state="Draft"), "MADE": {"state": "Draft"},
                "OPEN": dict(service, state="In Review")}
        for bom_from, bom_to, expected in (
                ("OLD", "NEW", ({"NEW": "Released", "OLD": "Obsolete"}, 0)),
                (None, "NEW", ({"NEW": "Released"}, 0)),
                ("OLD", None, ({"OLD": "Obsolete"}, 0)),
                ("OLD", "OLD", ({}, 0)),
                ("OPEN", "NEW", ({"NEW": "Released"}, 0)),
                ("OLD", "MADE", ({"MADE": "Released", "OLD": "Obsolete"}, 1))):
            with self.subTest(bom_from=bom_from, bom_to=bom_to):
                self.assertEqual(self.boms(bom_from, bom_to, boms), expected)

    def test_a_bom_that_does_not_exist_is_an_error_not_a_crash(self):
        self.assertEqual(self.boms(bom_to="GONE"), ({}, 1))
        self.assertEqual(self.boms(bom_from="GONE"), ({}, 0))
        self.assertEqual(self.boms("GONE", "NEW", {"NEW": {"state": "Draft"}}), ({"NEW": "Released"}, 0))

    def test_only_a_released_bom_is_filled_in_as_the_one_to_replace(self):
        boms = [{"name": "OLD", "item_revision": "P-A", "state": "Obsolete"},
                {"name": "NEW", "item_revision": "P-B", "state": "Draft"}]
        row = {"item_revision_from": "P-A", "item_revision_to": "P-B"}
        self.assertEqual(eco_release.affected_boms([row], boms), [(None, "NEW")])


class TestErpnextGuards(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.msgprint = lambda message, **k: self.shown.append(message)
        self.frappe.log_error = lambda **k: None
        self.shown, self.mailed = [], []
        # The service BOM comes first, so taking any BOM for another shows.
        self.frappe.tables.update({
            "BOM": [{"name": "ERP-S", "plm_bom": "S", "is_default": 1}, {"name": "ERP-M", "plm_bom": "M", "is_default": 1},
                    {"name": "ERP-HAND", "is_default": 1}],
            "PLM BOM": [{"name": "S", "bom_type": "Service", "state": "Obsolete", "item_revision": "P-A", "owner": "a"},
                        {"name": "M", "state": "Released", "item_revision": "P-B", "owner": "Administrator"}],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P", "state": "Obsolete"},
                                  {"name": "P-B", "part_number": "P", "state": "Released"}],
            "Item": [{"name": "I", "default_bom": "ERP-HAND"}]})
        self.guards = self.load("integration.guards")

    def test_only_a_bom_of_another_type_loses_the_default(self):
        for plm_bom, asked, kept in (("S", 1, 0), ("M", 1, 1), (None, 1, 1), ("S", None, None)):
            bom = Row(plm_bom=plm_bom, is_default=asked)
            with self.subTest(plm_bom=plm_bom, asked=asked):
                self.guards.bom_refuse_default(bom)
                self.assertEqual(bom.is_default, kept)

    def test_a_default_bom_made_by_hand_is_kept(self):
        self.guards.bom_drop_default(Row(name="ERP-HAND", item="I"))
        self.assertEqual(self.frappe.tables["Item"][0]["default_bom"], "ERP-HAND")
        self.assertEqual([b["is_default"] for b in self.frappe.tables["BOM"]], [1, 1, 1])

    def test_an_item_without_a_default_bom_is_left_alone(self):
        self.frappe.tables["Item"][0]["default_bom"] = None
        self.guards.bom_drop_default(Row(name="ERP-M", item="I"))
        self.assertEqual([b["is_default"] for b in self.frappe.tables["BOM"]], [1, 1, 1])

    def test_a_service_bom_is_not_offered_for_production(self):
        self.frappe.tables["PLM BOM"][1].update(bom_type="Service", erpnext_bom="ERP-M")
        self.guards.work_order_warning(Row(bom_no="ERP-S"))
        message, = self.shown
        self.assertNotIn("ERP-M", message)

    def test_a_link_to_a_record_that_is_gone_does_not_stop_a_work_order(self):
        for table in ("PLM Item Revision", "PLM BOM"):
            self.frappe.tables[table] = []
            self.guards.work_order_warning(Row(bom_no="ERP-S"))
        self.assertEqual(self.shown, [])

    def cancel(self, name, plm_bom):
        from chatnext_plm.chatnext_plm import notifications
        notifications._send = lambda **mail: self.mailed.append(mail["recipients"])
        for bom in self.frappe.tables["PLM BOM"]:
            if bom["name"] == plm_bom:
                bom["erpnext_bom"] = name
        self.guards.bom_on_cancel(Row(name=name, plm_bom=plm_bom))
        return [b.get("sync_status") for b in self.frappe.tables["PLM BOM"]]

    def test_a_cancellation_by_the_sync_or_of_an_unmanaged_bom_is_no_drift(self):
        self.assertEqual(self.cancel("ERP-HAND", None), [None, None])
        self.frappe.flags[self.guards.SYNC_FLAG] = True
        self.assertEqual(self.cancel("ERP-S", "S"), [None, None])
        self.assertEqual(self.mailed, [])

    def test_drift_is_told_to_the_person_who_owns_the_bom_or_the_managers(self):
        self.frappe.tables["User"] = [{"name": "boss", "enabled": 1}]
        self.frappe.tables["Has Role"] = [{"role": "PLM Manager", "parenttype": "User", "parent": "boss"}]
        self.assertEqual(self.cancel("ERP-M", "M"), [None, "Failed"])  # Administrator owns it
        self.assertEqual(self.mailed, [["boss"]])
        self.assertEqual(self.cancel("ERP-S", "S"), ["Failed", "Failed"])
        self.assertEqual(self.mailed, [["boss"], ["a"]])

    def test_a_work_order_is_offered_the_bom_of_its_own_plant(self):
        boms = self.frappe.tables["PLM BOM"]
        boms[0].update(bom_type="Manufacturing", plant="North")
        boms[1].update(erpnext_bom="ERP-M")
        self.guards.work_order_warning(Row(bom_no="ERP-S"))
        boms.append({"name": "N", "plant": "North", "state": "Released", "item_revision": "P-B",
                     "erpnext_bom": "ERP-N"})
        self.guards.work_order_warning(Row(bom_no="ERP-S"))
        self.assertEqual([m.rsplit(" ", 1)[1] for m in self.shown], ["ERP-M.", "ERP-N."])

    def test_a_bom_whose_plm_record_is_gone_keeps_the_default(self):
        bom = Row(plm_bom="GONE", is_default=1)
        self.guards.bom_refuse_default(bom)
        self.assertEqual(bom.is_default, 1)

    def test_an_item_cannot_be_linked_to_a_part_by_hand(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.guards.item_validate(Row(
                plm_item_revision="P-B", is_new=lambda: False, get_doc_before_save=lambda: Row(),
                has_value_changed=lambda field: field == "plm_item_revision"))

    def test_a_new_item_may_carry_its_part(self):
        self.guards.item_validate(Row(
            plm_item_revision="P-B", is_new=lambda: True, get_doc_before_save=lambda: None,
            has_value_changed=lambda field: True))


if __name__ == "__main__":
    unittest.main()
