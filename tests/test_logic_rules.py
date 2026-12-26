# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Rules of the framework-free modules, one test for each condition that decides a result."""
import datetime
import json
import unittest

from chatnext_plm.logic import (document_control, drift, effectivity, history, impact, notify, open_work,
                                part_class, persona, readiness, revision_diff, variants, webhooks)

DAY = datetime.timedelta(days=1)
NOW = datetime.datetime(2026, 1, 20, 12)


class TestCheckOutMessages(unittest.TestCase):
    def refused(self, reason, call, *args):
        with self.assertRaisesRegex(document_control.DocumentControlError, reason):
            call(*args)

    def test_the_holder_is_told_it_is_their_own_check_out(self):
        self.refused("You have already", document_control.check_out, "Draft", "a", "a")
        self.refused("Already checked out by b", document_control.check_out, "Draft", "b", "a")

    def test_a_free_document_is_not_called_somebody_elses(self):
        self.refused("is not checked out", document_control.undo_check_out, "", "a")
        self.refused("is not checked out", document_control.check_in, "Draft", "", "a", [], "/f")


class TestDrift(unittest.TestCase):
    def lines(self, wanted, found):
        return drift.diff_bom({"items": wanted}, {"items": found}, (), 0.001)

    def test_a_line_is_missing_or_extra(self):
        line = {"item_code": "X", "qty": 1}
        self.assertEqual(self.lines([line, line], [line])[0]["note"], "missing X")
        self.assertEqual(self.lines([line], [line, line])[0]["note"], "extra X")

    def test_only_a_line_without_a_unit_skips_the_unit(self):
        found = {"item_code": "X", "qty": 2, "uom": "Nos"}
        self.assertEqual(self.lines([{"item_code": "X", "qty": 2}], [found]), [])
        self.assertEqual([d["field"] for d in self.lines([{"item_code": "X", "qty": 3}], [found])], ["X qty"])
        self.assertEqual([d["field"] for d in self.lines([{"item_code": "X", "qty": 2, "uom": "Box"}], [found])],
                         ["X uom"])

    def test_a_part_of_a_number_is_a_difference(self):
        fields = {"weight": "weight"}
        self.assertEqual(drift.diff_fields({"weight": 2.0}, {"weight": 2}, fields), [])
        self.assertEqual(len(drift.diff_fields({"weight": 2.5}, {"weight": 2.0}, fields)), 1)


class TestEffectivity(unittest.TestCase):
    def test_a_range_may_be_open_at_either_end(self):
        since, until = {"serial_from": "SN9"}, {"serial_to": "SN9"}
        self.assertEqual([effectivity.is_effective(since, serial=s) for s in ("SN8", "SN9", "SN10")],
                         [False, True, True])
        self.assertEqual([effectivity.is_effective(until, serial=s) for s in ("SN8", "SN9", "SN10")],
                         [True, True, False])
        self.assertEqual(effectivity.problems(since) + effectivity.problems(until), [])

    def test_a_range_of_one_is_right_and_a_reversed_one_is_not(self):
        self.assertEqual(effectivity.problems({"lot_from": "L1", "lot_to": "L1"}), [])
        self.assertEqual(effectivity.problems({"lot_from": "L2", "lot_to": "L1"}), ["lot_from is after lot_to"])

    def test_a_line_without_a_condition_applies_to_every_context(self):
        for expression in (None, ""):
            self.assertTrue(effectivity.is_effective({"condition_expr": expression}, context={"region": "EU"}))

    def test_metadata_may_be_an_object_or_its_text(self):
        for value, wrong in (({"a": 1}, 0), ('{"a": 1}', 0), ("[1]", 1), ("{", 1)):
            self.assertEqual(len(effectivity.problems({"bom_metadata_json": value})), wrong)

    def test_the_longest_condition_is_accepted(self):
        longest = "a == 1".ljust(effectivity.MAX_CONDITION)
        effectivity.parse_condition(longest)
        with self.assertRaises(effectivity.ConditionError):
            effectivity.parse_condition(longest + " ")


class TestHistory(unittest.TestCase):
    def test_a_version_without_data_stays_as_it_is(self):
        self.assertIsNone(history.without_private_changes("PLM ECO", None))
        self.assertEqual(json.loads(history.without_private_changes("PLM ECO", "{}")), {"changed": []})


class TestImpact(unittest.TestCase):
    def build(self, **orders):
        return impact.build_impact(["X", "Y"], [
            {"name": "WO1", "production_item": "X", "status": "Not Started", "qty": 5, "produced_qty": 1}],
            [{"item_code": "X", "warehouse": "Stores", "actual_qty": 3},
             {"item_code": "Y", "warehouse": "Yard", "actual_qty": 4},
             {"item_code": "Y", "warehouse": None, "actual_qty": 1}],
            {"X": ["Y", "C"], "Y": ["C"]}, **orders)

    def test_each_item_is_listed_once_with_its_own_numbers(self):
        rows = {r["item"]: r for r in self.build()["rows"]}
        self.assertEqual(list(rows), ["X", "Y", "C"])
        self.assertEqual(len(self.build()["rows"]), 3)
        self.assertEqual([r["component"] for r in rows.values()], [False, False, True])
        self.assertEqual([r["warehouses"] for r in rows.values()], [[("Stores", 3.0)], [("Yard", 4.0)], []])
        self.assertEqual([r["work"] for r in rows.values()], [(1, 4.0), (0, 0), None])

    def test_a_received_order_line_is_not_open(self):
        line = {"item_code": "X", "parent": "PO-1", "qty": 10}
        self.assertEqual(impact.pending_by_item([{**line, "received_qty": 10}], "received_qty"), {})
        self.assertEqual(impact.pending_by_item([{**line, "received_qty": 12}], "received_qty"), {})
        self.assertEqual(impact.pending_by_item([{**line, "received_qty": 4, "conversion_factor": 5}],
                                                "received_qty"), {"X": (1, 30.0)})

    def test_the_summary_counts_the_orders_in_words(self):
        one = {"item_code": "X", "parent": "PO-1", "qty": 2}
        lines = impact.format_summary(self.build(purchase_lines=[one, {**one, "item_code": "Y"},
                                                                 {**one, "item_code": "Y", "parent": "PO-2"}])).split("\n")
        self.assertIn("Open work orders: 1", lines)
        start = lines.index("On open purchase and subcontracting orders:")
        self.assertEqual(lines[start + 1:], ["  - X: 2 in 1 order", "  - Y: 4 in 2 orders",
                                             "On open sales orders: none"])

    def test_the_table_shows_the_lines_of_an_add_in_below_the_items(self):
        stored = {"rows": [], "extensions": [{"title": "Tooling", "lines": ["Mould 4", "Jig 2"]}]}
        self.assertEqual(impact.impact_table(json.dumps(stored)), {"rows": [], "extra": "Tooling:\nMould 4\nJig 2"})


class TestNotify(unittest.TestCase):
    def test_only_a_rejection_lists_who_rejected(self):
        rows = [{"decision": "Rejected", "user": "q@example.com", "comment": "Too thin"}]
        self.assertIn("Too thin", notify.decision_message("ECO-1", "Rejected", rows, "/x"))
        self.assertNotIn("Too thin", notify.decision_message("ECO-1", "Approved", rows, "/x"))

    def test_a_role_stands_in_for_an_unnamed_person(self):
        rows = [{"decision": "Rejected", "approver_role": "Quality"}]
        self.assertIn("Quality: <br>", notify.decision_message("ECO-1", "Rejected", rows, "/x"))

    def test_the_check_out_reminder_can_be_turned_off(self):
        rows = [{"name": "D1", "checked_out_by": "a", "checked_out_on": NOW - 30 * DAY}]
        self.assertEqual(notify.stale_checkouts(rows, NOW), rows)
        for off in (None, 0, -1):
            self.assertEqual(notify.stale_checkouts(rows, NOW, off), [])

    def test_a_reminder_starts_after_the_last_allowed_day(self):
        def names(age):
            return notify.stale_checkouts([{"checked_out_by": "a", "checked_out_on": NOW - age}], NOW, 7)
        self.assertEqual((len(names(7 * DAY)), len(names(7 * DAY + datetime.timedelta(seconds=1)))), (0, 1))

    def test_a_document_without_a_holder_or_a_date_is_not_stale(self):
        self.assertEqual(notify.stale_checkouts([
            {"checked_out_by": None, "checked_out_on": NOW - 30 * DAY},
            {"checked_out_by": "a", "checked_out_on": None}], NOW), [])

    def test_a_version_without_a_date_was_not_checked_in_yesterday(self):
        documents = [{"name": n, "version": 1} for n in ("D1", "D2", "D3")]
        versions = [{"parent": "D1", "version": 1, "checked_in_on": None},
                    {"parent": "D2", "version": 1, "checked_in_on": NOW - DAY}]
        self.assertEqual([d["name"] for d in notify.checked_in_the_day_before(documents, versions, NOW)], ["D2"])


class TestOpenWork(unittest.TestCase):
    def test_a_draft_beside_a_released_revision_has_not_been_replaced(self):
        revisions = [{"name": "P-%s" % letter, "part_number": "P", "state": state}
                     for letter, state in zip("ABC", ("Obsolete", "Released", "Draft"))]
        boms = [{"name": "BOM-" + r["name"], "state": "Released", "item_revision": r["name"]} for r in revisions]
        self.assertEqual(open_work.superseded_boms(boms, revisions), {"BOM-P-A"})

    def test_only_a_change_in_approval_waits_for_an_approver(self):
        eco = {"name": "E1", "submitted_on": NOW - 3 * DAY, "modified": NOW}
        approval = {"parent": "E1", "decision": "Pending", "approver_role": "Quality", "stage": 1}
        self.assertEqual([r["days_waiting"] for r in open_work.aging_approval_rows(
            [{**eco, "state": "In Approval"}], [approval], NOW)], [3])
        for state in ("Draft", "Released", "Rejected"):
            self.assertEqual(open_work.aging_approval_rows([{**eco, "state": state}], [approval], NOW), [])

    def outdated(self, *shared):
        revisions = [{"name": "P-" + letter, "part_number": "P", "revision": letter, "state": state,
                      "released_on": day} for letter, state, day in (
            ("A", "Obsolete", "2026-01-01"), ("B", "Obsolete", "2026-02-01"),
            ("C", "Released", "2026-03-01"), ("D", "Draft", None), ("E", "Obsolete", None))]
        return [r["has"] for r in open_work.outdated_share_rows(
            [{"user": "s@example.com", "item_revision": "P-" + letter} for letter in shared], revisions)]

    def test_a_supplier_is_listed_with_the_latest_revision_they_have(self):
        for shared in ("AB", "BA", "EB", "BE"):
            self.assertEqual(self.outdated(*shared), ["B"], shared)

    def test_a_supplier_with_the_current_or_a_draft_revision_is_not_outdated(self):
        self.assertEqual((self.outdated("A", "C"), self.outdated("D")), ([], []))


class TestPartClass(unittest.TestCase):
    def test_only_a_choice_without_options_is_wrong(self):
        def errors(options):
            return part_class.schema_errors([{"attribute_name": "Colour", "attribute_type": "Select",
                                              "options": options}])
        self.assertEqual(errors("Red\nBlue"), [])
        self.assertEqual(errors(" \n"), [("Attribute {0} needs options", "Colour")])

    def test_a_tick_is_not_a_number(self):
        for kind in ("Int", "Float"):
            schema = [{"attribute_name": "Teeth", "attribute_type": kind}]
            self.assertEqual(part_class.value_errors(schema, {"Teeth": 12}), [])
            self.assertEqual(len(part_class.value_errors(schema, {"Teeth": True})), 1)

    def test_a_blank_value_is_missing_but_not_of_the_wrong_type(self):
        schema = [{"attribute_name": "Teeth", "attribute_type": "Int", "reqd": 1}]
        for blank in (None, ""):
            self.assertEqual(part_class.value_errors(schema, {"Teeth": blank}), [])
            self.assertEqual(part_class.missing_required(schema, {"Teeth": blank}), ["Teeth"])
        self.assertEqual(part_class.missing_required(schema, {"Teeth": 0}), [])


class TestPersona(unittest.TestCase):
    def test_an_approval_is_refused_before_it_is_looked_up(self):
        rows = [{"approver_role": "PLM Approver", "decision": "Pending"}]
        for decision, comment in (("Rejected", " "), ("Maybe", "x")):
            with self.assertRaises(ValueError):
                persona.apply_decision(rows, "a", ["PLM Approver"], decision, comment, NOW)
        self.assertEqual(rows[0]["decision"], "Pending")

    def previous(self, *shares, revision="C"):
        records = [{"name": part + "-" + letter, "part_number": part, "revision": letter, "released_on": day}
                   for part, letter, day in (("P", "A", "2026-01-01"), ("P", "B", "2026-02-01"),
                                             ("P", "C", "2026-03-01"), ("P", "D", None), ("Q", "X", "2026-02-15"))]
        record = next(r for r in records if r["name"] == "P-" + revision)
        return persona.previous_confirmed_revision(
            record, records, [{"user": user, "item_revision": name, "acknowledged": done}
                              for user, name, done in shares], "me")

    def test_a_supplier_sees_the_last_revision_they_confirmed(self):
        self.assertEqual(self.previous(("me", "P-A", 1), ("me", "P-B", 1)), "B")

    def test_a_decision_keeps_its_comment_or_an_empty_one(self):
        rows = [{"approver_role": "PLM Approver", "decision": "Pending"}]
        for given, kept in (("Fits", "Fits"), (None, "")):
            decided, = persona.apply_decision(rows, "a", ["PLM Approver"], "Approved", given, NOW)
            self.assertEqual(decided["comment"], kept)

    def test_only_their_own_confirmation_of_the_same_part_counts(self):
        self.assertEqual(self.previous(("me", "P-A", 1), ("me", "P-B", 0), ("other", "P-B", 1), ("me", "Q-X", 1)), "A")
        self.assertIsNone(self.previous(("me", "P-C", 1)))

    def test_an_unreleased_revision_is_never_earlier_or_later(self):
        self.assertIsNone(self.previous(("me", "P-D", 1)))
        self.assertIsNone(self.previous(("me", "P-A", 1), revision="D"))


class TestRecordPages(unittest.TestCase):
    """A message opens the page where its reader can act, never one they may not use."""

    def route(self, role, doctype, name="X-1", state=None):
        return persona.record_route([role], doctype, name, state)

    def test_a_change_order_opens_where_the_role_acts_in_its_state(self):
        for role, state, page in (("PLM Quality Manager", "In Approval", "review"), ("PLM Manager", "In Approval", "change"),
                                  ("PLM Manager", "Approved", "release"), ("PLM Manager", "Draft", "change"),
                                  ("PLM Approver", "Approved", "change"), ("PLM Viewer", "Approved", "change")):
            self.assertEqual(self.route(role, "PLM ECO", state=state), "/plm/%s/X-1" % page, (role, state))

    def test_a_document_opens_its_release_page_only_for_who_releases_it(self):
        for role, page in (("PLM Document Controller", "document-release/X-1"), ("PLM Engineer", "document/X-1"),
                           ("PLM Viewer", "documents")):
            self.assertEqual(self.route(role, "PLM Document"), "/plm/" + page, role)

    def test_a_message_without_a_record_opens_document_control_only(self):
        self.assertEqual(self.route("PLM Document Controller", "PLM Document", None), "/plm/doccontrol")
        self.assertIsNone(self.route("PLM Viewer", "PLM Document", None))
        self.assertIsNone(self.route("PLM Manager", "PLM ECR", None))

    def test_a_record_without_a_page_opens_nothing(self):
        self.assertIsNone(self.route("PLM Manager", "PLM BOM"))


class TestReadiness(unittest.TestCase):
    def result(self, types, engineers=("e",), managers=("m",), approvers=()):
        return readiness.people(types, {readiness.ENGINEER: engineers, readiness.MANAGER: managers,
                                        "PLM Approver": approvers})

    def test_a_change_type_without_a_role_is_not_a_ready_one(self):
        self.assertIn("Nobody can approve", self.result({"Empty": []})[1])

    def test_the_approver_must_leave_a_manager_who_is_not_the_engineer(self):
        both = ("a", "b")
        self.assertEqual(self.result({"T": ["PLM Approver"]}, approvers=("q",))[0], readiness.PASS)
        # The one engineer with a separate manager approves alone, the other is the only manager.
        found = self.result({"T": ["PLM Approver"]}, engineers=both, managers=("b",), approvers=("a",))
        self.assertEqual(found[0], readiness.FAIL)
        self.assertIn("only approver", found[1])


class TestRevisionDocuments(unittest.TestCase):
    def test_a_link_with_the_same_use_has_not_changed(self):
        found = revision_diff.diff_document_links(
            [{"document": "D1", "usage": "Drawing"}, {"document": "D2", "usage": "Drawing"}],
            [{"document": "D1", "usage": "Drawing"}, {"document": "D2", "usage": "Test"}])
        self.assertEqual(found["changed"], [{"document": "D2", "old": "Drawing", "new": "Test"}])


class TestVariants(unittest.TestCase):
    template = {"part_number": "T", "is_template": 1, "state": "Released", "attributes": ["Size"]}
    variant = {"name": "V-A", "part_number": "V", "variant_of": "T", "attribute_values": {"Size": "L"}}

    def errors(self, *siblings, **values):
        return variants.validate_variant({**self.variant, **values}, self.template, siblings)

    def test_a_part_is_a_template_or_a_variant(self):
        self.assertEqual(self.errors(), [])
        self.assertEqual(self.errors(is_template=1), ["A revision cannot be both template and variant."])

    def test_blank_attributes_do_not_count(self):
        self.assertEqual(variants.validate_template({"attributes": ["Size", "", None, " "]}), [])
        self.assertEqual(variants.validate_template({"attributes": ["", None, " "]}),
                         ["A template needs at least one attribute."])

    def test_two_unnumbered_parts_still_cannot_share_a_combination(self):
        other = {"name": "W-A", "part_number": None, "attribute_values": {"Size": " l "}}
        self.assertEqual(self.errors(other, part_number=None), ["Variant combination already exists on W-A."])
        self.assertEqual(self.errors({**other, "attribute_values": None}), [])

    def test_an_unknown_attribute_is_the_only_complaint(self):
        twin = {"name": "W-A", "part_number": "W", "attribute_values": {"Size": "L"}}
        self.assertEqual(self.errors(twin, attribute_values={"Size": "L", "Weight": 1}),
                         ["Unknown attribute(s): Weight"])


class TestWebhookPatterns(unittest.TestCase):
    def test_blank_lines_do_not_ask_for_an_event(self):
        self.assertTrue(webhooks.wants(" \n\n", "eco.released"))
        self.assertFalse(webhooks.wants("bom.*\n \n", "eco.released"))


if __name__ == "__main__":
    unittest.main()
