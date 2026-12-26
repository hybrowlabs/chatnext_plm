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
from tests.test_navigation import blocks, named, pages

SETTINGS, ECO_TYPE = "PLM Settings", "PLM ECO Type"


def check(key, status="pass"):
    return {"key": key, "label": key.title(), "status": status, "fix": "", "route": ""}


class TestSteps(unittest.TestCase):
    def test_site_step_shows_problems_first_and_leaves_the_profile_to_its_own_step(self):
        found = setup_steps.site_checks([check("sync"), check("roles", "warning"),
                                         check("change_types", "fail"), check("worker", "fail")])
        self.assertEqual([c["key"] for c in found], ["worker", "roles", "sync"])

    def test_a_check_with_its_own_step_is_not_repeated(self):
        self.assertLessEqual(set(setup_steps.OWN_STEP.values()), set(setup_steps.KEYS))
        self.assertEqual(setup_steps.site_checks([check(k) for k in setup_steps.OWN_STEP]), [])

    def test_the_data_step_counts_parts_and_samples(self):
        self.assertFalse(setup_steps.data(0, 0)[0])
        self.assertEqual(setup_steps.data(1, 0), (True, "1 part"))
        self.assertEqual(setup_steps.data(12, 40), (True, "12 parts and 40 sample records"))

    def test_the_people_step_follows_the_people_check(self):
        self.assertEqual(setup_steps.people(dict(check("people"), fix="All set.")), (True, "All set"))
        self.assertFalse(setup_steps.people(check("people", "warning"))[0])

    def test_the_checklist_opens_the_steps(self):
        for _key, _label, route, _doctype in setup_steps.CHECKLIST:
            if "?step=" in route:
                self.assertIn(route.split("=")[1], setup_steps.KEYS)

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
        self.checks = [check("worker", "fail"), check("change_types", "fail"), check("people", "fail")]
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
        self.assertEqual([s["done"] for s in self.api.get_setup()["steps"]], [False] * 4)
        self.checks = [check("worker"), check("people")]
        self.frappe.tables[ECO_TYPE].append({"name": "Own type"})
        self.frappe.tables["PLM Item Revision"] = [{"name": "P-A", "part_number": "P"}]
        self.assertEqual([s["done"] for s in self.api.get_setup()["steps"]], [True] * 4)

    def test_the_data_step_reads_only_the_site(self):
        self.assertEqual(self.api.get_data_sources(),
                         {"own_parts": 0, "sample_records": 0, "items": 0, "run": None})
        tables = self.frappe.tables
        tables["PLM Item Revision"] = [
            {"name": "P-A", "part_number": "P"}, {"name": "P-B", "part_number": "P"},
            {"name": "S-A", "part_number": "S", "is_sample": 1}]
        tables["Item"] = [{"name": "P"}, {"name": "Old", "disabled": 1}]
        tables["PLM Adoption Run"] = [{"name": "RUN-1", "status": "Running", "progress": 40}]
        found = self.api.get_data_sources()
        self.assertEqual((found["own_parts"], found["sample_records"], found["items"], found["run"]["status"]),
                         (1, 1, 1, "Running"))
        self.assertEqual(self.written, [])

    def test_an_unknown_step_is_refused(self):
        for step in ("gone", None, ["!=", ""]):
            with self.subTest(step=step), self.assertRaises(self.frappe.ValidationError):
                self.api.save_step(step)
        self.assertEqual(self.written, [])

    def test_only_an_administrator_may_use_it(self):
        for role in ("PLM Manager", "PLM Engineer", "PLM Viewer", "PLM Supplier"):
            self.frappe.roles = [role]
            for call in (self.api.get_setup, self.api.get_next_part_number, self.api.close_setup, self.api.get_data_sources,
                         lambda: self.api.save_step("finish")):
                with self.subTest(role), self.assertRaises(self.frappe.PermissionError):
                    call()
        self.assertEqual(self.written, [])

    def test_the_home_page_offers_it_until_it_is_closed(self):
        def shown():
            found = self.api.get_open_setup()
            return found and (found["open"], found["steps_left"], bool(found["checklist"]))

        self.assertEqual(shown(), (True, 4, True))
        self.api.close_setup(dismiss="no")  # finished: the list of first things goes on
        self.assertEqual(shown(), (False, 4, True))
        self.api.close_setup(dismiss="1")
        self.assertIsNone(shown())
        self.write(SETTINGS, "setup_closed", 0)  # what clearing the field in PLM Settings does
        self.assertEqual(shown(), (True, 4, False))

    def test_a_manager_on_the_admin_page_is_not_offered_it(self):
        self.frappe.roles = ["PLM Manager"]
        self.assertIsNone(self.api.get_open_setup())
        self.frappe.roles = ["PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_open_setup()


class TestChecklist(SetupTest):
    def setUp(self):
        super().setUp()
        self.write(SETTINGS, "setup_closed", 1)
        self.checks = [check("worker"), check("people")]
        self.frappe.tables["Has Role"] = []

    def rows(self):
        found = self.api.get_open_setup()
        return found and {row["name"]: row for row in found["checklist"]}

    def done(self):
        return [key for key, row in self.rows().items() if row["done"]]

    def hold(self, role, user):
        self.frappe.tables["Has Role"].append({"role": role, "parent": user, "parenttype": "User"})
        self.frappe.tables.setdefault("User", []).append({"name": user, "enabled": 1})

    def test_each_item_is_done_by_its_records(self):
        tables = self.frappe.tables
        self.assertEqual(self.done(), ["ready"])
        tables[ECO_TYPE] = [{"name": "Design Change"}]
        tables["PLM ECO Type Role"] = [
            {"parent": "Design Change", "parenttype": ECO_TYPE, "role": "PLM Manager"}]
        self.assertEqual(self.done(), ["ready", "chosen"])
        tables["PLM Item Revision"] = [{"name": "P-A", "sync_status": "Synced", "adopted": 1}]
        self.assertEqual(self.done(), ["ready", "chosen", "parts"])
        self.hold("PLM Engineer", "one@example.com")
        self.hold("PLM Manager", "one@example.com")
        self.assertNotIn("team", self.done())  # nobody releases their own work
        self.hold("PLM Manager", "two@example.com")
        self.assertIn("team", self.done())
        tables["PLM ECO"] = [{"name": "ECO-1", "state": "Approved"}]
        self.assertNotIn("released", self.done())
        tables["PLM ECO"][0]["state"] = "Released"
        self.assertEqual(self.done(), ["ready", "chosen", "parts", "team", "released"])
        tables["PLM Item Revision"].append({"name": "P-B", "sync_status": "Synced", "adopted": 0})
        self.api.readiness.get_readiness = lambda: self.fail("the slow site check ran for nothing")
        self.assertIsNone(self.api.get_open_setup())

    def test_sample_records_do_nothing_for_the_checklist(self):
        for doctype in (ECO_TYPE, "PLM Item Revision", "PLM ECO"):
            self.frappe.tables[doctype] = [
                {"name": "S", "is_sample": 1, "state": "Released", "sync_status": "Synced", "adopted": 0}]
        self.assertEqual(self.done(), ["ready"])
        steps = {s["key"]: s["done"] for s in self.api.get_setup()["steps"]}
        self.assertEqual((steps["profile"], steps["data"]), (False, True))

    def test_a_failed_site_check_leaves_the_site_open(self):
        self.checks[0] = check("worker", "fail")
        self.assertFalse(self.rows()["ready"]["done"])

    def test_without_release_sync_there_is_no_sync_item(self):
        self.assertIn("synced", self.rows())
        self.write(SETTINGS, "enable_release_sync", 0)
        self.assertNotIn("synced", self.rows())

    def test_the_first_change_opens_the_guide_while_samples_are_loaded(self):
        self.assertEqual(self.rows()["released"]["route"], "/plm/changes")
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "SAMPLE-0002-A", "part_number": "SAMPLE-0002", "is_sample": 1, "state": "Released"}]
        self.assertEqual(self.rows()["released"]["route"], "/plm/first-change")

    def test_an_item_links_only_to_what_the_caller_may_read(self):
        self.assertTrue(all(row["route"] for row in self.rows().values()))
        self.frappe.denied = {("PLM ECO", "read")}
        self.assertEqual([key for key, row in self.rows().items() if not row["route"]], ["released"])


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
                self.assertEqual(self.written, [("setup_closed", 1), ("checklist_closed", 1)])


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


# The page was opened from the checklist, at a step that the address names.
WINDOW = """
const window = {location: {pathname: '/plm/setup', search: '?step=profile'}, history: {state: {position: 3},
  replaceState: (state, title, url) => {
    if (state !== window.history.state) throw Error('lost the state of the router');
    [window.location.pathname, window.location.search] = url.split(/(?=[?])/); }}};
"""


class TestPageScripts(unittest.TestCase):
    def save(self, chosen="", typed=False, applied=None, fail=False, saving="", series="ACME-.##"):
        """What 'Save and continue' sends and leaves behind."""
        script = """
const calls = [], toasts = [], reloads = [];
const chosen = {value: %s}, typed = {value: %s}, saving = {value: %s}, series = {value: %s}, at = {value: ''};
const setup = {data: {profiles: [{key: 'standard', applied: %s}]}, reload: () => reloads.push('setup')};
const next = {reload: () => reloads.push('next')}, invite = {reload: () => reloads.push('invite')};
const toast = {success: (t) => toasts.push(t), error: (t) => toasts.push('error: ' + t)};
const call = (m, args) => { calls.push([m.split('.').pop(), args]);
  return %s && m.endsWith('apply_profile') ? Promise.reject({messages: ['Bad series']})
    : Promise.resolve({created: ['Design Change'], kept: ['Quality']}); };
%s
setTimeout(() => console.log(JSON.stringify({calls, toasts, reloads, at: at.value, saving: saving.value,
  address: window.location.pathname + window.location.search,
  chosen: chosen.value, typed: typed.value, series: series.value})), 5);
""" % (*(json.dumps(v) for v in (chosen, typed, saving, series, bool(applied), fail)), studio_pages.APPLY_PROFILE)
        done = subprocess.run(["node", "-e", WINDOW + script], capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_a_chosen_profile_is_applied_and_the_page_moves_on(self):
        found = self.save(chosen="regulated", typed=True)
        self.assertEqual(found["calls"], [
            ["apply_profile", {"profile": "regulated", "part_number_series": "ACME-.##"}],
            ["save_step", {"step": "data"}]])
        self.assertEqual(found["address"], "/plm/setup?step=data")  # so a reload stays on this step
        self.assertEqual((found["at"], found["reloads"], found["saving"]), ("data", ["setup", "next", "invite"], ""))
        self.assertEqual(found["toasts"], ["Added Design Change. Kept as it was: Quality"])

    def test_the_address_names_a_step_only_if_it_exists(self):
        def shown(at, step):
            script = "const at = %s, route = {query: {step: %s}}, setup = {data: {step: 'site'}}; console.log(%s)" % (
                json.dumps(at), json.dumps(step), studio_pages.AT_STEP)
            return subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout.strip()

        for key, _ in setup_steps.STEPS:
            self.assertEqual(shown("", key), key)
        for unknown in ("nonsense", "", None, ["data", "people"]):
            self.assertEqual(shown("", unknown), "site")
        self.assertEqual(shown("finish", "data"), "finish")

    def test_the_series_is_sent_only_when_it_was_changed(self):
        self.assertIsNone(self.save(applied=True)["calls"][0][1]["part_number_series"])

    def test_every_step_button_has_its_full_name_also_where_only_the_number_shows(self):
        page = pages()["setup"]
        row, = [b for b in blocks(page["blocks"][0]) if b.get("blockName") == "setup steps"]
        names = ["%d %s" % (i + 1, label) for i, (_, label) in enumerate(setup_steps.STEPS)]
        self.assertEqual([b["componentProps"]["label"] for b in named(row, "Button")], names * 2)

    def test_the_series_alone_can_be_saved_but_not_emptied(self):
        found = self.save(typed=True)
        self.assertEqual(found["calls"][0],
                         ["apply_profile", {"profile": None, "part_number_series": "ACME-.##"}])
        self.assertEqual(found["at"], "data")
        for chosen in ("", "standard"):
            found = self.save(chosen=chosen, typed=True, series="  ")
            self.assertEqual((found["calls"], found["toasts"]), ([], ["error: Enter a part number series"]))

    def test_nothing_is_sent_without_a_profile_or_twice(self):
        self.assertEqual(self.save()["toasts"], ["error: Choose a setup, or skip this step"])
        self.assertEqual(self.save()["calls"], [])
        self.assertEqual(self.save(chosen="standard", saving="1")["calls"], [])

    def test_a_refusal_keeps_what_was_entered(self):
        found = self.save(chosen="regulated", typed=True, fail=True)
        self.assertEqual((found["at"], found["chosen"], found["typed"], found["series"], found["saving"]),
                         ("", "regulated", True, "ACME-.##", ""))
        self.assertIn("Bad series", found["toasts"][0])


class TestDataScripts(unittest.TestCase):
    def run_script(self, script, answers, confirm=True, own_parts=0, saving=""):
        """The calls, dialogs and toasts of one button; confirm presses the button of the dialog."""
        code = """
const calls = [], dialogs = [], toasts = [], reloads = [];
const saving = {value: %s}, answers = %s;
const setup = {reload: () => reloads.push('setup')};
const sources = {data: {own_parts: %d}, reload: () => reloads.push('sources')};
const toast = {success: (t) => toasts.push(t), error: (t) => toasts.push('error: ' + t)};
const call = (m) => { const name = m.split('.').pop(); calls.push(name);
  return name in answers ? Promise.resolve(answers[name]) : Promise.reject({messages: ['Refused']}); };
const ask = (kind) => (d) => { dialogs.push([d.title, d.message, kind, d.confirmLabel]);
  if (%s) Promise.resolve(d.onConfirm()).catch(() => dialogs.push('stays open')); };
const dialog = {confirm: ask('confirm'), danger: ask('danger')};
%s
setTimeout(() => console.log(JSON.stringify({calls, dialogs, toasts, reloads, saving: saving.value})), 5);
""" % (json.dumps(saving), json.dumps(answers), own_parts, json.dumps(confirm), script)
        done = subprocess.run(["node", "-e", WINDOW + code], capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_the_items_are_counted_before_anything_starts(self):
        plan = {"revisions": 12, "boms": 3, "skipped": 2, "reasons": [{"reason": "No default BOM", "count": 2}]}
        found = self.run_script(studio_pages.SEE_ITEMS, {"preview": plan, "start": "RUN-1"}, confirm=False)
        self.assertEqual((found["calls"], found["saving"]), (["preview"], ""))
        self.assertIn("Parts to add: 12. BOMs to add: 3.", found["dialogs"][0][1])
        self.assertIn("No default BOM: 2", found["dialogs"][0][1])
        found = self.run_script(studio_pages.SEE_ITEMS, {"preview": plan, "start": "RUN-1"})
        self.assertEqual((found["calls"], found["reloads"]), (["preview", "start"], ["sources"]))

    def test_nothing_starts_when_there_is_nothing_to_add(self):
        plan = {"revisions": 0, "boms": 0, "skipped": 0, "reasons": []}
        found = self.run_script(studio_pages.SEE_ITEMS, {"preview": plan})
        self.assertEqual((found["calls"], found["dialogs"][0][0]), (["preview"], "Nothing to bring in"))

    def test_samples_are_loaded_only_after_a_yes(self):
        made = {"load_sample_data": {"PLM BOM": 2}}
        found = self.run_script(studio_pages.LOAD_SAMPLES, made, confirm=False, own_parts=7)
        self.assertEqual(found["calls"], [])
        self.assertIn("7 of your own parts", found["dialogs"][0][1])
        found = self.run_script(studio_pages.LOAD_SAMPLES, made)
        self.assertNotIn("your own parts", found["dialogs"][0][1])
        self.assertEqual((found["toasts"], found["reloads"], found["saving"]),
                         (["Sample data loaded"], ["setup", "sources"], ""))
        found = self.run_script(studio_pages.LOAD_SAMPLES, {})
        self.assertEqual((found["dialogs"][1], found["saving"]), ("stays open", ""))

    def test_removal_says_what_goes_and_what_stays(self):
        plan = {"removed": {"PLM BOM": 2, "PLM ECO": 1},
                "kept": [{"name": "S-A", "reason": "your BOM B-1 uses it"}]}
        answers = {"preview_removal": plan, "remove_sample_data": {}}
        found = self.run_script(studio_pages.REMOVE_SAMPLES, answers, confirm=False)
        self.assertEqual(found["calls"], ["preview_removal"])
        title, _, kind, button = found["dialogs"][0]
        # The same question and red button as in PLM Settings.
        self.assertEqual((title, kind, button), ("Remove sample data?", "danger", "Delete sample data"))
        for text in ("in ERPNext: 3.", "that stay: 1.", "S-A: your BOM B-1 uses it"):
            self.assertIn(text, found["dialogs"][0][1])
        found = self.run_script(studio_pages.REMOVE_SAMPLES, answers)
        self.assertEqual((found["calls"][1:], found["reloads"]), (["remove_sample_data"], ["setup", "sources"]))
        plan["removed"] = {}
        found = self.run_script(studio_pages.REMOVE_SAMPLES, answers)
        self.assertEqual((found["calls"], found["dialogs"][0][0]), (["preview_removal"], "Nothing to remove"))

    def test_a_refusal_is_shown_and_a_second_click_does_nothing(self):
        for script in (studio_pages.SEE_ITEMS, studio_pages.REMOVE_SAMPLES):
            found = self.run_script(script, {})
            self.assertEqual((found["toasts"], found["saving"]), (["error: Refused"], ""))
            self.assertEqual(self.run_script(script, {}, saving="load")["calls"], [])


class TestNoOutgoingEmail(unittest.TestCase):
    def test_both_steps_lead_to_the_user_list(self):
        alerts = [b for b in named(pages()["setup"]["blocks"][0], "Alert") if "actions" in (b.get("componentSlots") or {})
                  and "outgoing email" in json.dumps(b["componentProps"])]
        self.assertEqual(len(alerts), 2)
        for alert in alerts:
            self.assertEqual(alert["visibilityCondition"], studio_pages.NO_MAIL)
            button, = alert["componentSlots"]["actions"]["slotContent"]
            self.assertEqual(button["componentProps"]["label"], "Open the user list")
            # A new tab keeps the people who are typed in but not invited yet.
            self.assertEqual(button["componentEvents"]["click"]["script"], "window.open('/desk/user', '_blank')")

    def test_the_main_button_promises_an_invitation_only_when_one_is_sent(self):
        # The phone has a second copy of the button.
        labels = {b["componentProps"]["label"] for b in named(pages()["setup"]["blocks"][0], "Button")
                  if "Invite and continue" in str(b["componentProps"].get("label"))}
        self.assertEqual(labels, {
            "{{ %s ? 'Create users and continue' : 'Invite and continue' }}" % studio_pages.NO_MAIL})


class TestPeopleScripts(unittest.TestCase):
    ONE = {"full_name": "A. Rao", "email": "a@example.com", "role": "PLM Engineer", "key": "a@example.com PLM Engineer"}

    def run_script(self, script, rows=(), form=("", "", ""), results=(), fail=False):
        code = """
const calls = [], toasts = [], at = {value: ''}, saving = {value: ''}, people = {value: %s};
const [full_name, email, role] = %s.map((value) => ({value}));
const setup = {reload: () => {}}, dataItem = {key: 'a@example.com PLM Engineer'};
const toast = {success: (t) => toasts.push(t), error: (t) => toasts.push('error: ' + t)};
const call = (m, args) => { calls.push([m.split('.').pop(), args]);
  return %s ? Promise.reject({messages: ['Refused']}) : Promise.resolve({results: %s}); };
%s
setTimeout(() => console.log(JSON.stringify({calls, toasts, at: at.value, saving: saving.value,
  people: JSON.parse(people.value || '[]'), form: [full_name.value, email.value, role.value]})), 5);
""" % (json.dumps(json.dumps(list(rows)) if rows else ""), json.dumps(form), json.dumps(fail),
            json.dumps(results), script)
        done = subprocess.run(["node", "-e", WINDOW + code], capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_a_person_moves_from_the_form_to_the_list(self):
        found = self.run_script(studio_pages.ADD_PERSON, form=(" A. Rao", "A@Example.com ", "PLM Engineer"))
        self.assertEqual((found["people"], found["form"], found["calls"]), ([self.ONE], ["", "", ""], []))
        self.assertEqual(self.run_script(studio_pages.DROP_PERSON, [self.ONE])["people"], [])

    def test_an_incomplete_or_repeated_person_is_refused(self):
        cases = {("", "b@example.com", "PLM Viewer"): "Enter a name", ("B", "", "PLM Viewer"): "Enter an email address",
                 ("B", "b@example.com", ""): "Choose what this person does",
                 ("A", "a@example.com", "PLM Engineer"): "This person is already in the list"}
        for form, text in cases.items():
            for script in (studio_pages.ADD_PERSON, studio_pages.INVITE_PEOPLE):
                with self.subTest(text):
                    found = self.run_script(script, [self.ONE], form)
                    self.assertEqual((found["toasts"], found["people"], found["calls"], found["form"]),
                                     (["error: " + text], [self.ONE], [], list(form)))

    def test_inviting_takes_the_filled_in_form_along_and_moves_on(self):
        results = [{"status": "created", "invited": True, "reason": ""},
                   {"status": "added", "invited": False, "reason": ""}]
        found = self.run_script(studio_pages.INVITE_PEOPLE, [self.ONE], ("B", "b@example.com", "PLM Manager"), results)
        sent = json.loads(found["calls"][0][1]["people"])
        self.assertEqual([row["email"] for row in sent], ["a@example.com", "b@example.com"])
        self.assertEqual((found["at"], found["people"], found["saving"]), ("finish", [], ""))
        self.assertEqual(found["toasts"], ["2 people are set up. 1 invitation sent by email."])

    def test_a_refused_person_stays_with_the_reason(self):
        results = [{"status": "failed", "invited": False, "reason": "This user is disabled"}]
        found = self.run_script(studio_pages.INVITE_PEOPLE, [self.ONE], results=results)
        self.assertEqual((found["at"], found["people"][0]["reason"], found["toasts"]),
                         ("", "This user is disabled", ["error: 1 person was not added"]))

    def test_an_error_or_an_empty_list_loses_nothing(self):
        found = self.run_script(studio_pages.INVITE_PEOPLE, [self.ONE], fail=True)
        self.assertEqual((found["people"], found["at"], found["saving"], found["toasts"]),
                         ([self.ONE], "", "", ["error: Refused"]))
        self.assertEqual(self.run_script(studio_pages.INVITE_PEOPLE)["toasts"],
                         ["error: Add a person, or skip this step"])


if __name__ == "__main__":
    unittest.main()
