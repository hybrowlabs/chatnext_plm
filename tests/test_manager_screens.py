# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The PLM Manager's Today and Release screens."""
import re
import unittest

from chatnext_plm.logic import persona
from tests.test_part_page import page_of
from tests.test_studio_app import blocks, scripts, sources


class Screen(unittest.TestCase):
    name = None

    def setUp(self):
        self.page = page_of(self.name)
        self.all = list(blocks(self.page))
        self.data = sources(self.all)
        self.resources = {r["resource_name"]: (r["url"], r.get("params")) for r in self.page["resources"]}

    def button(self, label):
        return next(b for b in self.all if b["componentName"] == "Button"
                    and b["componentProps"]["label"] == label)


class TestToday(Screen):
    name = "plm-manager-home"

    def opens(self, path, field):
        script = "'/plm/%s/' + encodeURIComponent(item.%s)" % (path, field)
        return [b for b in self.all
                if script in str(b.get("componentEvents", {}).get("click", {}).get("script"))]

    def test_shows_what_only_a_manager_can_move(self):
        self.assertEqual(self.resources["today"][0], "chatnext_plm.api.manager.get_today")
        for rows in ("today.data?.ready", "today.data?.in_review",
                     "today.data?.change_requests", "stuck.data"):
            self.assertIn("{{ %s || [] }}" % rows, self.data)
        values = [b["children"][0]["componentProps"]["text"]
                  for b in self.all if b.get("blockName") == "count"]
        self.assertEqual(values, ["{{ today.data?.counts?.%s ?? 0 }}" % k
                                  for k in ("ready", "stuck", "failed_syncs")])

    def test_a_ready_change_opens_the_release_screen(self):
        button = self.button("Check and release")
        self.assertEqual(button["visibilityCondition"], "today.data?.ready?.length")
        self.assertIn("'/plm/release/' + encodeURIComponent(today.data.ready[0].name)",
                      button["componentEvents"]["click"]["script"])
        self.assertTrue(self.opens("release", "name"))

    def test_a_change_request_opens(self):
        self.assertTrue(self.opens("request", "name"))

    def test_a_submitted_part_or_bom_opens(self):
        self.assertTrue(self.opens("part", "part"))
        self.assertNotIn("/desk/plm-bom", self.data)


class TestRelease(Screen):
    name = "plm-release"

    def test_reads_the_change_named_in_the_address(self):
        self.assertEqual(self.page["route"], "/release/:name")
        self.assertEqual(self.resources["preview"],
                         ("chatnext_plm.api.manager.get_release_preview",
                          '{"eco": "{{ route.params.name }}"}'))
        for rows in ("preview.data?.changes", "preview.data?.checks"):
            self.assertIn("{{ %s || [] }}" % rows, self.data)

    def test_release_runs_the_workflow_action_after_a_confirmation(self):
        button = self.button("Release now")
        self.assertEqual(button["componentProps"]["disabled"],
                         "{{ !preview.data?.can_release }}")
        script = button["componentEvents"]["click"]["script"]
        self.assertTrue(script.startswith("dialog.confirm("))
        for part in ("frappe.model.workflow.apply_workflow", "doctype: 'PLM ECO'",
                     "action: 'Release'", "preview.reload()"):
            self.assertIn(part, script)

    def test_says_what_stops_a_release(self):
        alert, = [b for b in self.all if b.get("componentName") == "Alert"
                  and "preview.data?.blockers" in str(b["componentProps"])]
        self.assertEqual(alert["componentProps"]["theme"], "red")
        self.assertIn("Released", alert["visibilityCondition"])

    def test_the_confirmation_warns_of_an_early_release(self):
        release = next(s for s in scripts(self.page) if "action: 'Release'" in s)
        self.assertIn("preview.data.early_for", release)
        self.assertIn("Releasing now applies it today", release)

    def test_shows_the_steps_to_release(self):
        steps, = [b for b in self.all if b.get("blockName") == "steps"]
        order = {"Draft": 0, "Submitted": 1, "In Approval": 1, "Approved": 2, "Released": 3}

        def looks(state):
            """(label, look) of the badges that show for a change in this state."""
            found = []
            for b in steps["children"]:
                negated, sign, limit = re.fullmatch(
                    r"(!\()?\(\{.*\}\)\[preview\.data\?\.state\] (>=|===) (\d)\)?",
                    b["visibilityCondition"]).groups()
                here = order[state] >= int(limit) if sign == ">=" else order[state] == int(limit)
                if here != bool(negated):
                    look = "ticked" if "componentSlots" in b else b["componentProps"]["variant"]
                    found.append((b["componentProps"]["label"], look))
            return found
        names = ["Draft", "In Approval", "Approved", "Released"]
        for state, expected in (
                ("Draft", ["subtle", "outline", "outline", "outline"]),
                ("In Approval", ["ticked", "subtle", "outline", "outline"]),
                ("Approved", ["ticked", "ticked", "ticked", "outline"]),
                ("Released", ["ticked"] * 4)):
            self.assertEqual(looks(state), list(zip(names, expected)), state)
        self.assertIn("preview.data?.state", steps["visibilityCondition"])

    def row_of(self, items):
        # The changes are listed twice: what will happen comes before what happened.
        rows = next(b for b in self.all if b.get("componentName") == "ListRows"
                    and b["componentProps"]["items"] == "{{ %s || [] }}" % items)
        return rows["componentSlots"]["default"]["slotContent"][0]

    def test_a_phone_names_the_state_before_and_after(self):
        cells = self.row_of("preview.data?.changes")["children"][1:]
        self.assertEqual([c["children"][0]["componentProps"]["text"] for c in cells],
                         ["Now", "After release"])

    def test_the_checks_are_plain_lines_on_a_phone(self):
        row = self.row_of("preview.data?.checks")
        self.assertNotIn("borderWidth", row["mobileStyles"])
        self.assertIn("Not decided for every item", str(row))

    def test_release_is_at_the_foot_on_a_phone(self):
        header, foot = [b for b in self.all if b.get("componentName") == "Button"
                        and b["componentProps"]["label"] == "Release now"]
        self.assertEqual(header["mobileStyles"]["display"], "none")
        self.assertEqual(foot["baseStyles"]["flex"], "1 1 0")

    def test_the_planner_can_be_asked_in_the_header_and_at_the_foot(self):
        header, foot = [b for b in self.all if b.get("componentName") == "Button"
                        and b["componentProps"]["label"] == "Ask planner first"]
        self.assertEqual(header["mobileStyles"]["display"], "none")
        for button in (header, foot):
            self.assertEqual(button["visibilityCondition"], "preview.data?.can_ask_planners")
            script = button["componentEvents"]["click"]["script"]
            for part in ("chatnext_plm.api.manager.ask_planners", "preview.reload()"):
                self.assertIn(part, script)

    def test_only_the_release_button_releases(self):
        writes = [s for s in scripts(self.page) if "apply_workflow" in s]
        self.assertEqual((len(writes), len(set(writes))), (2, 1))  # header and phone foot


class TestStuck(Screen):
    name = "plm-stuck"

    def test_lists_stuck_changes_and_their_pending_approvals(self):
        self.assertEqual(self.resources["pending"][0],
                         "chatnext_plm.api.manager.get_pending_approvals")
        for rows in ("stuck.data", "pending.data", "dataItem.approvers"):
            self.assertIn("{{ %s || [] }}" % rows, self.data)

    def test_an_approval_is_given_to_the_chosen_user(self):
        script = self.button("{{ dataItem.full_name }}")["componentEvents"]["click"]["script"]
        for part in ("chatnext_plm.api.manager.reassign_approver", "eco: dataItem.eco",
                     "approval_row: dataItem.row", "user: dataItem.user", "pending.reload()"):
            self.assertIn(part, script)


class TestSchedule(Screen):
    name = "plm-schedule"

    def one(self, name):
        (found,) = [b for b in self.all if b["componentName"] == name]
        return found

    def test_offers_table_gantt_and_calendar_tabs(self):
        self.assertEqual(self.resources["schedule"][0], "chatnext_plm.api.manager.get_schedule")
        self.assertEqual([o["value"] for o in self.one("TabButtons")["componentProps"]["options"]],
                         ["Table", "Gantt", "Calendar"])

    def test_the_period_is_chosen_and_sent(self):
        self.assertEqual(self.resources["schedule"][1], '{"days": "{{ days }}"}')
        select = self.one("Select")["componentProps"]
        self.assertEqual(select["modelValue"], {"$type": "variable", "name": "days"})
        self.assertEqual([o["value"] for o in select["options"]], ["90", "365", "0"])
        self.assertNotIn("visibilityCondition", self.one("Select"))

    def test_the_table_is_a_frappe_ui_list(self):
        self.assertEqual(len(self.one("List")["componentProps"]["columns"]), 5)
        self.assertEqual(self.one("ListRows")["componentProps"]["items"], "{{ schedule.data || [] }}")

    def test_the_calendar_is_built_in_and_the_gantt_is_ours(self):
        script = self.one("Calendar")["componentEvents"]["click"]["script"]
        self.assertIn("eventArgs[0].calendarEvent.id", script)
        self.assertNotIn("isCustomVueComponent", self.one("Calendar"))
        gantt = self.one("GanttChart")
        # Studio builds the .vue file only for blocks carrying this flag.
        self.assertTrue(gantt["isCustomVueComponent"])
        self.assertEqual(gantt["componentProps"], {"rows": "{{ schedule.data || [] }}",
                                                   "route": "/plm/change/"})

    def test_the_calendar_offers_only_the_month_view(self):
        # A second view button pushes the calendar's toolbar off a phone screen.
        config = self.one("Calendar")["componentProps"]["config"]
        self.assertEqual(config["disableModes"], ["Day", "Week", "Agenda"])


class TestSync(Screen):
    name = "plm-sync"

    def test_the_latest_successful_syncs_are_listed_under_the_failures(self):
        self.assertEqual(self.resources["recent"][0], "chatnext_plm.api.manager.get_recent_syncs")
        items = [b["componentProps"]["items"] for b in self.all if b["componentName"] == "ListRows"]
        self.assertEqual(items, ["{{ recent.data || [] }}"])

    def test_the_failures_show_only_when_there_are_some(self):
        (section,) = [b for b in self.all if "Failed syncs" in
                      [(c.get("componentProps") or {}).get("text") for c in b.get("children") or []]]
        self.assertEqual(section["visibilityCondition"], "sync.error || sync.data?.length")
        self.assertNotIn("Nothing failed to sync", str(self.page))

    def test_a_failed_sync_can_be_retried(self):
        self.assertEqual(self.resources["sync"][0], "chatnext_plm.api.manager.get_release_sync")
        script = self.button("Retry")["componentEvents"]["click"]["script"]
        for part in ("chatnext_plm.sync_jobs.retry_sync", "doctype: dataItem.doctype",
                     "name: dataItem.name", "sync.reload()"):
            self.assertIn(part, script)


class TestManagerNavigation(Screen):
    name = "plm-manager-home"

    def test_the_menu_leads_to_each_screen(self):
        menu = [i["route"] for i in persona.navigation(["PLM Manager"], [])]
        for route in ("stuck", "schedule", "sync"):
            self.assertIn("/plm/%s" % route, menu)


if __name__ == "__main__":
    unittest.main()
