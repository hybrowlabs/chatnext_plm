# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Which BOMs and lines apply on a date, serial number, lot or configuration."""

import datetime
import json
import pathlib
import unittest

from chatnext_plm.logic import bom as bom_logic
from chatnext_plm.logic import effectivity as eff

DOCTYPES = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm/chatnext_plm/doctype"


class TestRanges(unittest.TestCase):
    def test_both_ends_are_included_and_an_empty_end_is_open(self):
        line = {"effective_from": datetime.date(2026, 1, 1), "effective_to": "2026-01-31"}
        for on, expected in [("2025-12-31", False), ("2026-01-01", True),
                             (datetime.date(2026, 1, 31), True), ("2026-02-01", False)]:
            self.assertEqual(eff.is_effective(line, on=on), expected, on)
        self.assertTrue(eff.is_effective({"effective_from": "2026-01-01"}, on="2030-01-01"))

    def test_serial_and_lot_numbers_compare_by_their_numbers(self):
        line = {"serial_from": "SN9", "serial_to": "SN100", "lot_to": "7"}
        self.assertTrue(eff.is_effective(line, serial="SN10", lot="007"))
        self.assertFalse(eff.is_effective(line, serial="SN101"))
        self.assertFalse(eff.is_effective(line, serial="SN10", lot="10"))

    def test_what_is_not_asked_about_does_not_exclude(self):
        self.assertTrue(eff.is_effective(
            {"effective_from": "2030-01-01", "serial_to": "1", "condition_expr": "region == 'EU'"}))

    def test_a_bom_that_is_not_effective_has_no_effective_lines(self):
        lines = [{"component": "A"}, {"component": "B", "serial_from": "5"}]
        self.assertEqual(eff.effective_lines({"effective_to": "2026-01-01"}, lines, on="2026-02-01"), [])
        self.assertEqual(eff.effective_lines({}, lines, serial="4"), lines[:1])


class TestConditions(unittest.TestCase):
    def holds(self, expression, **context):
        return eff.is_effective({"condition_expr": expression}, context=context)

    def test_comparisons_and_boolean_operators(self):
        expression = "region in ('EU', 'UK') and not export and 100 <= volts < 240"
        self.assertTrue(self.holds(expression, region="EU", export=False, volts=230))
        self.assertFalse(self.holds(expression, region="US", export=False, volts=230))
        self.assertFalse(self.holds(expression, region="EU", export=False, volts=240))
        self.assertTrue(self.holds("volts == -5 or region != 'EU'", volts=-5, region="EU"))

    def test_a_condition_on_an_unknown_name_is_not_applied(self):
        self.assertTrue(self.holds("region == 'EU'", volts=1))

    def test_nothing_that_runs_code_is_accepted(self):
        for expression in ("__import__('os')", "region.upper()", "lines[0]", "9 ** 9 ** 9",
                           "lambda: 1", "region ==", "a" * 600):
            with self.assertRaises(eff.ConditionError, msg=expression):
                eff.parse_condition(expression)

    def test_values_that_cannot_be_compared_are_an_error(self):
        with self.assertRaises(eff.ConditionError):
            self.holds("volts > 3", volts="high")


class TestProblems(unittest.TestCase):
    def test_a_sound_record_has_none(self):
        self.assertEqual(eff.problems({"effective_from": "2026-01-01", "serial_from": "2",
                                       "serial_to": "10", "line_metadata_json": '{"a": 1}'}), [])

    def test_reversed_ranges_bad_conditions_and_non_objects_are_reported(self):
        found = eff.problems({"effective_from": "2026-02-01", "effective_to": "2026-01-01",
                              "lot_from": "10", "lot_to": "9", "condition_expr": "open('x')",
                              "bom_metadata_json": "[1]", "line_metadata_json": "{"})
        self.assertEqual(len(found), 5, found)


class TestSchema(unittest.TestCase):
    def fields(self, doctype):
        schema = json.loads((DOCTYPES / doctype / (doctype + ".json")).read_text())
        return {f["fieldname"] for f in schema["fields"]}

    def test_the_fields_exist(self):
        ranges = {"effective_from", "effective_to", "serial_from", "serial_to"}
        self.assertLessEqual(ranges | {"lot_from", "lot_to", "source_bom", "source_bom_modified",
                                       "bom_metadata_json"}, self.fields("plm_bom"))
        self.assertLessEqual(ranges | {"bom_line_id", "find_number", "condition_expr",
                                       "line_metadata_json"}, self.fields("plm_bom_line"))

    def test_a_change_of_effectivity_is_shown_to_reviewers(self):
        line = {"component": "A", "qty": 1}
        diff = bom_logic.diff_lines(
            [line], [dict(line, effective_from=datetime.date(2026, 1, 1), condition_expr="x == 1")])
        self.assertEqual(bom_logic.describe_diff(diff), [
            "Changed A: effective from none → 2026-01-01, condition expr none → x == 1"])
