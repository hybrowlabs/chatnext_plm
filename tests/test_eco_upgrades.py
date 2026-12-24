# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Approval stages, effectivity, tasks and the stored impact of an ECO."""
import json
import os
import unittest

from chatnext_plm.logic import eco_logic, history, notify, open_work, persona

DOCTYPES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "chatnext_plm", "chatnext_plm", "doctype")


def fields(name):
    with open(os.path.join(DOCTYPES, name, name + ".json")) as handle:
        return {f["fieldname"]: f for f in json.load(handle)["fields"]}


def row(role, stage, decision="Pending", user=None):
    return {"approver_role": role, "stage": stage, "decision": decision, "user": user}


class TestStages(unittest.TestCase):
    def setUp(self):
        self.rows = [row("PLM Manager", 2), row("PLM Approver", 1), row("PLM Quality Manager", 1)]

    def test_only_the_lowest_pending_stage_can_be_decided(self):
        self.assertEqual(persona.pending_rows_for(self.rows, "u", ["PLM Manager"]), [])
        self.assertEqual(persona.pending_rows_for(self.rows, "u", ["PLM Approver"]), [1])
        with self.assertRaises(PermissionError):
            eco_logic.apply_decision(self.rows, ["PLM Manager"], "Approved", user="u")

    def test_the_next_stage_opens_when_the_earlier_one_is_approved(self):
        self.rows[1]["decision"] = self.rows[2]["decision"] = "Approved"
        self.assertEqual(persona.pending_rows_for(self.rows, "u", ["PLM Manager"]), [0])

    def test_only_the_current_stage_is_asked(self):
        users = {"PLM Manager": ["m"], "PLM Approver": ["a"], "PLM Quality Manager": ["q"]}
        self.assertEqual(notify.pending_approvers(self.rows, users), ["a", "q"])

    def test_rows_without_a_stage_are_decided_in_any_order(self):
        rows = [row("PLM Manager", None), row("PLM Approver", 0)]
        self.assertEqual(eco_logic.current_rows(rows), rows)

    def test_approval_rows_take_the_stage_of_the_type(self):
        built = eco_logic.build_approval_rows(
            ["PLM Approver", "PLM Manager"], [row("PLM Approver", 5)], {"PLM Manager": 2})
        self.assertEqual([(r["approver_role"], r.get("stage") or 0) for r in built],
                         [("PLM Approver", 0), ("PLM Manager", 2)])

    def test_the_stage_is_protected_like_a_decision(self):
        self.assertNotEqual(eco_logic.approvals_key([row("PLM Manager", 2)]),
                            eco_logic.approvals_key([row("PLM Manager", 1)]))

    def test_ageing_lists_the_current_stage_only(self):
        import datetime

        now = datetime.datetime(2026, 1, 9)
        ecos = [{"name": "E", "state": "In Approval", "submitted_on": datetime.datetime(2026, 1, 1),
                 "modified": now}]
        approvals = [dict(r, parent="E") for r in self.rows]
        found = open_work.aging_approval_rows(ecos, approvals, now)
        self.assertEqual(sorted(r["approver_role"] for r in found),
                         ["PLM Approver", "PLM Quality Manager"])


class TestEffectivity(unittest.TestCase):
    def test_no_mode_takes_no_range(self):
        self.assertEqual(eco_logic.effectivity_errors({}), [])
        self.assertTrue(eco_logic.effectivity_errors({"serial_from": "S1"}))

    def test_a_mode_needs_its_start_and_no_other_range(self):
        for mode, prefix in (("Date", "effective"), ("Serial", "serial"), ("Lot", "lot")):
            start = {"effectivity_mode": mode, prefix + "_from": "2026-01-01"}
            self.assertEqual(eco_logic.effectivity_errors(start), [], mode)
            self.assertTrue(eco_logic.effectivity_errors({"effectivity_mode": mode}), mode)
            other = "lot_to" if mode != "Lot" else "serial_to"
            self.assertTrue(eco_logic.effectivity_errors(dict(start, **{other: "x"})), mode)

    def test_a_date_range_cannot_end_before_it_starts(self):
        self.assertTrue(eco_logic.effectivity_errors(
            {"effectivity_mode": "Date", "effective_from": "2026-02-01", "effective_to": "2026-01-01"}))

    def test_serial_and_lot_ranges_are_ordered_by_their_numbers(self):
        for mode, prefix in (("Serial", "serial"), ("Lot", "lot")):
            eco = {"effectivity_mode": mode, prefix + "_from": "SN9", prefix + "_to": "SN100"}
            self.assertEqual(eco_logic.effectivity_errors(eco), [], mode)
            eco[prefix + "_from"], eco[prefix + "_to"] = "SN100", "SN9"
            self.assertEqual(eco_logic.effectivity_errors(eco),
                             [f"{mode} To cannot be before {mode} From"])

    def test_approvers_sign_off_class_and_effectivity(self):
        base = {"affected_items": []}
        for field in ("change_class", "effectivity_mode", "effective_from", "effective_to",
                      "serial_from", "serial_to", "lot_from", "lot_to"):
            self.assertNotEqual(eco_logic.content_key(base),
                                eco_logic.content_key(dict(base, **{field: "x"})), field)


class TestSchema(unittest.TestCase):
    def test_eco_fields(self):
        eco = fields("plm_eco")
        self.assertEqual(eco["effectivity_mode"]["options"], "\nDate\nSerial\nLot")
        for name in ("change_class", "effective_from", "effective_to", "serial_from", "serial_to",
                     "lot_from", "lot_to"):
            self.assertIn(name, eco)
        self.assertEqual(eco["tasks"]["options"], "PLM ECO Task")
        self.assertEqual((eco["impact_json"]["fieldtype"], eco["impact_json"]["permlevel"],
                          eco["impact_json"]["read_only"]), ("JSON", 1, 1))

    def test_child_tables(self):
        self.assertEqual(fields("plm_eco_approval")["stage"]["fieldtype"], "Int")
        self.assertEqual(fields("plm_eco_type_role")["stage"]["fieldtype"], "Int")
        self.assertEqual(set(fields("plm_eco_task")),
                         {"subject", "assigned_to", "due_date", "status", "notes"})

    def test_the_stored_impact_stays_out_of_the_history(self):
        self.assertIn("impact_json", history.PRIVATE_FIELDS["PLM ECO"])


if __name__ == "__main__":
    unittest.main()
