# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The setup profiles and the method that applies one (#785)."""
import json
import pathlib
import unittest

from chatnext_plm.logic import eco_logic, setup_profiles
from tests.fake_frappe import FrappeTest, Row

APP = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm"
ECO_TYPE, SETTINGS = "PLM ECO Type", "PLM Settings"


def fixture(name):
    return json.loads((APP / "fixtures" / name).read_text())


class TestProfiles(unittest.TestCase):
    def test_each_profile_has_the_agreed_types_and_approvers(self):
        found = {name: [(t["type_name"], t["requires_impact_analysis"], t["auto_release"],
                         [r["role"] for r in t["approver_roles"]]) for t in setup_profiles.eco_types(name)]
                 for name in setup_profiles.PROFILES}
        both = ["PLM Approver", "PLM Quality Manager"]
        self.assertEqual(found, {
            "small_team": [("Design Change", 1, 0, ["PLM Manager"])],
            "standard": [("Design Change", 1, 0, ["PLM Approver"]),
                         ("Document Only", 0, 0, ["PLM Approver"])],
            "regulated": [("Design Change", 1, 0, both), ("Document Only", 0, 0, both),
                          ("Quality", 1, 0, both)]})

    def test_a_change_of_every_type_can_be_approved_by_a_second_user_and_released(self):
        flow = next(w for w in fixture("workflow.json") if w["name"] == "PLM ECO Workflow")
        may_approve = {t["allowed"] for t in flow["transitions"] if t["action"] == "Approve"}
        for profile in setup_profiles.PROFILES:
            for record in setup_profiles.eco_types(profile):
                with self.subTest(profile, eco_type=record["type_name"]):
                    roles = [r["role"] for r in record["approver_roles"]]
                    self.assertLessEqual(set(roles), may_approve)
                    rows = eco_logic.build_approval_rows(roles)
                    self.assertEqual(eco_logic.roles_without_decider(
                        roles, {role: ["second"] for role in roles}, ["first"]), [])
                    self.assertEqual(eco_logic.roles_without_decider(
                        roles, {role: ["first"] for role in roles}, ["first"]), roles)
                    for role in roles:
                        eco_logic.apply_decision(rows, [role], "Approved", user=role)
                    self.assertEqual(eco_logic.release_blockers(
                        eco_logic.APPROVED, rows, [{}], record["requires_impact_analysis"], "Impact"), [])

    def test_installing_or_upgrading_adds_no_type(self):
        self.assertNotIn(ECO_TYPE, {r.get("doctype") for path in (APP / "fixtures").glob("*.json")
                                    for r in json.loads(path.read_text())})
        for source in [APP / "hooks.py", APP / "install.py", *(APP / "patches").rglob("*.py")]:
            with self.subTest(source.name):
                self.assertNotIn("setup_profiles", source.read_text())
                self.assertNotIn("apply_profile", source.read_text())


class TestApplyProfile(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Administrator"]
        self.frappe.utils.escape_html = lambda text: text
        self.types = self.frappe.tables[ECO_TYPE] = []
        self.settings = Row(save=self.save_settings)
        self.saves = []
        self.frappe.get_doc = self.get_doc
        self.apply = self.load("api.profiles").apply_profile

    def save_settings(self, **options):
        self.saves.append((self.settings.part_number_series, options))

    def get_doc(self, record):
        if record == SETTINGS:
            return self.settings
        self.assertEqual(record["doctype"], ECO_TYPE)
        return Row(insert=lambda: self.types.append(dict(record, name=record["type_name"])))

    def names(self):
        return [t["name"] for t in self.types]

    def test_a_profile_is_applied_once(self):
        three = ["Design Change", "Document Only", "Quality"]
        self.assertEqual(self.apply("regulated"), {"created": three, "kept": []})
        self.assertEqual(self.apply("regulated"), {"created": [], "kept": three})
        self.assertEqual(self.names(), three)
        self.assertEqual(self.saves, [])

    def test_a_type_that_the_company_has_is_left_as_it_is(self):
        own = {"name": "Design Change", "approver_roles": [{"role": "Head of Design"}], "auto_release": 1}
        self.types.append(dict(own))
        self.assertEqual(self.apply("standard"), {"created": ["Document Only"], "kept": ["Design Change"]})
        self.assertEqual(self.types[0], own)

    def test_the_part_number_series_is_saved_through_the_settings(self):
        self.apply("small_team", "ACME-.####")
        self.assertEqual(self.saves, [("ACME-.####", {"ignore_permissions": True})])
        for empty in (None, "", "  "):
            self.apply("small_team", empty)
        self.assertEqual(len(self.saves), 1)

    def test_the_series_can_be_saved_without_a_profile(self):
        self.assertEqual(self.apply(part_number_series="ACME-.####"), {"created": [], "kept": []})
        self.assertEqual((self.types, len(self.saves)), ([], 1))
        with self.assertRaises(self.frappe.ValidationError):
            self.apply()

    def test_only_an_administrator_may_apply_one(self):
        for role in ("PLM Manager", "PLM Engineer", "PLM Approver"):
            self.frappe.roles = [role]
            with self.subTest(role), self.assertRaises(self.frappe.PermissionError):
                self.apply("standard", "ACME-.####")
        self.assertEqual((self.types, self.saves), ([], []))
        self.frappe.roles = ["System Manager"]
        self.apply("small_team")
        self.assertEqual(self.names(), ["Design Change"])

    def applied(self):
        for eco_type in self.types:
            self.frappe.tables.setdefault("PLM ECO Type Role", []).extend(
                {"parent": eco_type["name"], "parenttype": ECO_TYPE, "role": r["role"]}
                for r in eco_type["approver_roles"])
        return [p["key"] for p in self.load("api.profiles").get_profiles() if p["applied"]]

    def test_only_the_applied_profile_is_marked(self):
        self.assertEqual(self.applied(), [])
        for key in setup_profiles.PROFILES:
            with self.subTest(key):
                self.types.clear()
                self.frappe.tables["PLM ECO Type Role"] = []
                self.apply(key)
                self.assertEqual(self.applied(), [key])

    def test_a_manager_does_not_see_the_profiles(self):
        self.frappe.roles = ["PLM Manager"]
        with self.assertRaises(self.frappe.PermissionError):
            self.load("api.profiles").get_profiles()

    def test_an_unknown_profile_or_a_filter_is_refused(self):
        for profile, series in (("Huge", None), (["standard"], None), ("standard", ["!=", ""])):
            with self.subTest(profile=profile, series=series), \
                    self.assertRaises(self.frappe.ValidationError):
                self.apply(profile, series)
        self.assertEqual(self.saves, [])


if __name__ == "__main__":
    unittest.main()
