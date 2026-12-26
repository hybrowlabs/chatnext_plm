# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The guided setup of a new site (#787)."""
import importlib
import json
import subprocess
import sys
import types
import unittest

from chatnext_plm.logic import setup_steps, studio_pages
from tests.fake_frappe import FrappeTest, Row

SETTINGS, ECO_TYPE = "PLM Settings", "PLM ECO Type"


def check(key, status="pass"):
    return {"key": key, "label": key.title(), "status": status, "fix": "", "route": ""}


class TestSteps(unittest.TestCase):
    def test_site_step_shows_problems_first_and_leaves_the_profile_to_its_own_step(self):
        found = setup_steps.site_checks([check("sync"), check("roles", "warning"),
                                         check("change_types", "fail"), check("worker", "fail")])
        self.assertEqual([c["key"] for c in found], ["worker", "roles", "sync"])

    def test_no_check_is_dropped_while_its_step_does_not_exist(self):
        shown = [c["key"] for c in setup_steps.site_checks([check(k) for k in setup_steps.OWN_STEP])]
        self.assertEqual(shown, [k for k, step in setup_steps.OWN_STEP.items() if step not in setup_steps.KEYS])

    def test_only_a_failed_check_keeps_the_site_step_open(self):
        self.assertEqual(setup_steps.site([check("a")]), (True, "Everything is ready"))
        self.assertEqual(setup_steps.site([check("a", "warning")]), (True, "1 thing to check: a"))
        self.assertEqual(setup_steps.site([check("a", "fail"), check("b", "fail"), check("c", "warning")]),
                         (False, "2 things to fix: a, b"))

    def test_the_profile_step_is_done_by_any_change_type(self):
        self.assertFalse(setup_steps.profile([], None, "PN-.#####")[0])
        self.assertEqual(setup_steps.profile(["Own"], None, "PN-.##"),
                         (True, "1 change type, parts numbered PN-.##"))
        self.assertEqual(setup_steps.profile(["A", "B"], "Standard", "PN-.##"),
                         (True, "Standard, parts numbered PN-.##"))

    def test_an_unknown_saved_step_opens_the_first(self):
        self.assertEqual([setup_steps.resume_at(s) for s in (None, "gone", "finish")],
                         ["site", "site", "finish"])


class SetupTest(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["System Manager"]
        self.written = []
        self.frappe.db.set_single_value = self.write
        self.frappe.tables[ECO_TYPE] = []
        self.api = self.load("api.setup")
        self.checks = [check("worker", "fail"), check("change_types", "fail")]
        self.api.readiness.get_readiness = lambda: self.checks

    def write(self, doctype, field, value):
        self.written.append((field, value))
        self.frappe.singles[doctype, field] = value


class TestSetupApi(SetupTest):
    def test_it_goes_on_from_the_saved_step_for_every_administrator(self):
        self.assertEqual(self.api.get_setup()["step"], "site")
        self.api.save_step("finish")
        self.frappe.roles = ["PLM Administrator"]
        self.assertEqual(self.api.get_setup()["step"], "finish")

    def test_steps_are_done_by_what_is_on_the_site(self):
        self.api.save_step("finish")
        self.assertEqual([s["done"] for s in self.api.get_setup()["steps"]], [False, False])
        self.checks = [check("worker")]
        self.frappe.tables[ECO_TYPE].append({"name": "Own type"})
        self.assertEqual([s["done"] for s in self.api.get_setup()["steps"]], [True, True])

    def test_an_unknown_step_is_refused(self):
        for step in ("gone", None, ["!=", ""]):
            with self.subTest(step=step), self.assertRaises(self.frappe.ValidationError):
                self.api.save_step(step)
        self.assertEqual(self.written, [])

    def test_only_an_administrator_may_use_it(self):
        for role in ("PLM Manager", "PLM Engineer", "PLM Viewer", "PLM Supplier"):
            self.frappe.roles = [role]
            for call in (self.api.get_setup, self.api.get_next_part_number, self.api.close_setup,
                         lambda: self.api.save_step("finish")):
                with self.subTest(role), self.assertRaises(self.frappe.PermissionError):
                    call()
        self.assertEqual(self.written, [])

    def test_the_home_page_offers_it_until_it_is_closed(self):
        self.assertEqual(self.api.get_open_setup(), {"steps_left": 2})
        self.api.close_setup()
        self.assertIsNone(self.api.get_open_setup())
        self.write(SETTINGS, "setup_closed", 0)  # what clearing the field in PLM Settings does
        self.assertEqual(self.api.get_open_setup(), {"steps_left": 2})

    def test_a_manager_on_the_admin_page_is_not_offered_it(self):
        self.frappe.roles = ["PLM Manager"]
        self.assertIsNone(self.api.get_open_setup())
        self.frappe.roles = ["PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_open_setup()


class TestUsedSites(SetupTest):
    def test_the_patch_closes_it_only_where_plm_is_in_use(self):
        self.frappe.get_all = lambda doctype, limit=None: self.frappe.tables.get(doctype, [])
        patch = importlib.import_module("chatnext_plm.patches.close_setup_on_used_sites")
        patch.execute()
        self.assertEqual(self.written, [])
        for doctype in patch.IN_USE:
            with self.subTest(doctype):
                self.written.clear()
                self.frappe.tables = {doctype: [{"name": "X"}]}
                patch.execute()
                self.assertEqual(self.written, [("setup_closed", 1)])


class TestNextPartNumber(SetupTest):
    def setUp(self):
        super().setUp()
        self.counters = {"PN-": 7}
        counters = self.counters

        class NamingSeries:
            def __init__(self, series):
                self.series = series

            def validate(self):
                if "#" not in self.series:
                    raise ValueError("bad series")

            def get_current_value(self):
                return counters.get(self.series.split(".")[0], 0)

        def parse(series, number_generator):
            prefix, digits = series.split(".")
            return prefix + number_generator(prefix, len(digits))

        document, naming = types.ModuleType("frappe.model.document"), types.ModuleType("frappe.model.naming")
        document.Document = Row
        naming.NamingSeries, naming.parse_naming_series = NamingSeries, parse
        sys.modules.update({"frappe.model": types.ModuleType("frappe.model"),
                            "frappe.model.document": document, "frappe.model.naming": naming})

    def next(self, series=None):
        return self.api.get_next_part_number(series)["number"]

    def test_it_follows_the_counter_and_takes_no_number(self):
        self.assertEqual([self.next(), self.next()], ["PN-00008", "PN-00008"])
        self.assertEqual(self.counters, {"PN-": 7})
        self.assertEqual(self.written, [])

    def test_a_typed_series_is_shown_before_it_is_saved(self):
        self.assertEqual(self.next(" ACME-.### "), "ACME-001")

    def test_it_passes_over_used_numbers(self):
        self.frappe.tables["PLM Item Revision"] = [{"name": "PN-00008-A", "part_number": "PN-00008"}]
        self.frappe.tables["Item"] = [{"name": "PN-00009"}]
        self.assertEqual(self.next(), "PN-00010")

    def test_a_used_up_series_gives_none(self):
        self.frappe.tables["Item"] = [{"name": "X%d" % n} for n in range(1, 101)]
        self.assertIsNone(self.next("X.#"))

    def test_a_series_that_cannot_number_a_part_is_refused(self):
        with self.assertRaises(ValueError):
            self.next("ACME")
        with self.assertRaises(self.frappe.ValidationError):
            self.next("{title}.###")


class TestPageScripts(unittest.TestCase):
    def save(self, chosen="", typed=False, applied=None, fail=False, saving=""):
        """What 'Save and continue' sends and leaves behind."""
        script = """
const calls = [], toasts = [], reloads = [];
const chosen = {value: %s}, typed = {value: %s}, saving = {value: %s}, series = {value: 'ACME-.##'}, at = {value: ''};
const setup = {data: {profiles: [{key: 'standard', applied: %s}]}, reload: () => reloads.push('setup')};
const next = {reload: () => reloads.push('next')};
const toast = {success: (t) => toasts.push(t), error: (t) => toasts.push('error: ' + t)};
const call = (m, args) => { calls.push([m.split('.').pop(), args]);
  return %s && m.endsWith('apply_profile') ? Promise.reject({messages: ['Bad series']})
    : Promise.resolve({created: ['Design Change'], kept: ['Quality']}); };
%s
setTimeout(() => console.log(JSON.stringify({calls, toasts, reloads, at: at.value, saving: saving.value,
  chosen: chosen.value, typed: typed.value, series: series.value})), 5);
""" % (*(json.dumps(v) for v in (chosen, typed, saving, bool(applied), fail)), studio_pages.APPLY_PROFILE)
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_a_chosen_profile_is_applied_and_the_page_moves_on(self):
        found = self.save(chosen="regulated", typed=True)
        self.assertEqual(found["calls"], [
            ["apply_profile", {"profile": "regulated", "part_number_series": "ACME-.##"}],
            ["save_step", {"step": "finish"}]])
        self.assertEqual((found["at"], found["reloads"], found["saving"]), ("finish", ["setup", "next"], ""))
        self.assertEqual(found["toasts"], ["Added Design Change. Kept as it was: Quality"])

    def test_the_series_is_sent_only_when_it_was_changed(self):
        self.assertIsNone(self.save(applied=True)["calls"][0][1]["part_number_series"])

    def test_nothing_is_sent_without_a_profile_or_twice(self):
        self.assertEqual(self.save()["toasts"], ["error: Choose a setup, or skip this step"])
        self.assertEqual(self.save()["calls"], [])
        self.assertEqual(self.save(chosen="standard", saving="1")["calls"], [])

    def test_a_refusal_keeps_what_was_entered(self):
        found = self.save(chosen="regulated", typed=True, fail=True)
        self.assertEqual((found["at"], found["chosen"], found["typed"], found["series"], found["saving"]),
                         ("", "regulated", True, "ACME-.##", ""))
        self.assertIn("Bad series", found["toasts"][0])


if __name__ == "__main__":
    unittest.main()
