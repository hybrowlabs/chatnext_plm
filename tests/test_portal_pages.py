# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Persona home pages: quick actions, phone layout and acting without leaving the page."""

import glob
import json
import re
import unittest

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest
from tests.test_studio_app import blocks, pages, scripts


def page_of(key):
    home = persona.BY_KEY[key].home_page
    return next(p for p in pages().values() if p["page_name"] == home)


def named_page(name):
    return next(p for p in pages().values() if p["page_name"] == name)


def named(page, component):
    return [b for b in blocks(page) if b["componentName"] == component]


def labels(page):
    return [b["componentProps"].get("label") for b in named(page, "Button")]


class TestPhoneLayout(unittest.TestCase):
    def test_a_row_is_a_card_on_a_phone(self):
        for page in pages().values():
            for table in named(page, "List"):
                header, rows = table["children"]
                row, = rows["componentSlots"]["default"]["slotContent"]
                self.assertEqual(header["mobileStyles"]["display"], "none", page["page_name"])
                if "preview.data?.checks" in rows["componentProps"]["items"]:
                    continue  # the release checks are plain lines, not cards
                self.assertEqual((row["mobileStyles"]["display"], row["mobileStyles"]["flexWrap"]),
                                 ("flex", "wrap"), page["page_name"])

    def test_tables_are_studio_lists_with_a_track_for_each_cell(self):
        tables = [t for page in pages().values() for t in named(page, "List")]
        self.assertTrue(tables)
        for table in tables:
            header, rows = table["children"]
            self.assertEqual((header["componentName"], rows["componentName"]),
                             ("ListHeader", "ListRows"))
            row, = rows["componentSlots"]["default"]["slotContent"]
            tracks = table["componentProps"]["columns"]
            self.assertTrue([t for t in tracks if t.endswith(", 1fr)")], tracks)
            self.assertEqual(row["componentName"], "ListRow")
            self.assertEqual(len(tracks), len(header["children"]))
            self.assertEqual(len(tracks), len(row["children"]))
            self.assertEqual({c["componentName"] for c in row["children"]}, {"ListCell"})
            # ListRows calls the row `item`; `dataItem` is only a Repeater's.
            self.assertNotIn("dataItem", str(row))

    def test_a_row_action_has_no_label_on_phones(self):
        for route in ("plm-doccontrol-home", "plm-checkouts", "plm-admin-home"):
            rows = named(named_page(route), "ListRow")
            self.assertTrue(rows)
            self.assertNotIn('"text": "Action"', json.dumps(rows), route)

    def test_the_part_history_fits_its_narrow_column(self):
        table, = [t for t in named(named_page("plm-part"), "List")
                  if "history" in t["children"][1]["componentProps"]["items"]]
        # 8rem for the revision made the rows 1rem wider than the header above them (#736).
        self.assertEqual(table["componentProps"]["columns"],
                         ["minmax(4rem, 1fr)", "minmax(4rem, 6rem)", "7rem"])

    def test_list_states_use_the_built_in_components(self):
        page = page_of("admin")
        self.assertTrue(named(page, "Spinner"))
        self.assertTrue([a for a in named(page, "Alert") if a["componentProps"].get("theme") == "red"])

    def test_every_page_tightens_its_gutters_on_a_phone(self):
        for page in pages().values():
            self.assertTrue([b for b in blocks(page) if b.get("mobileStyles")], page["page_name"])


class TestQuickActions(unittest.TestCase):
    def test_engineer_starts_a_part_from_the_page_header(self):
        opened = " ".join(scripts(page_of("engineer")))
        self.assertIn("/plm/new-part", opened)
        self.assertEqual(re.findall(r"/desk/([a-z-]+)/new", opened), [])

    def test_new_buttons_only_where_the_role_may_create(self):
        creatable = {}
        for path in glob.glob("chatnext_plm/chatnext_plm/doctype/*/*.json"):
            with open(path) as handle:
                record = json.load(handle)
            if record.get("doctype") == "DocType":
                creatable[record["name"].lower().replace(" ", "-")] = {
                    p["role"] for p in record.get("permissions", []) if p.get("create")}
        for who in persona.PERSONAS:
            for slug in re.findall(r"/desk/([a-z-]+)/new", " ".join(scripts(page_of(who.key)))):
                self.assertIn(who.role, creatable[slug], (who.key, slug))


class TestDocumentControllerHome(unittest.TestCase):
    def setUp(self):
        self.page = page_of("doccontrol")
        self.scripts = " ".join(scripts(self.page))

    def test_releases_a_waiting_document_after_confirming(self):
        self.assertIn("/plm/document-release/", self.scripts)
        page = named_page("plm-document-release")
        self.assertIn("Release", labels(page))
        (release,) = [s for s in scripts(page) if "chatnext_plm.api.doccontrol.release'" in s]
        self.assertIn("dialog.confirm(", release)

    def test_shares_the_current_revision_with_a_supplier_left_behind(self):
        self.assertIn("chatnext_plm.api.doccontrol.share'", self.scripts)
        self.assertIn("item_revision: item.current_revision, user: item.user", self.scripts)

    def test_lists_every_share_with_its_confirmation(self):
        page = named_page("plm-shares")
        self.assertIn("chatnext_plm.api.doccontrol.get_shares",
                      [r["url"] for r in page["resources"]])
        badges = [b["componentProps"]["label"] for b in named(page, "Badge")]
        self.assertTrue([t for t in badges if "item.status" in t])

    def test_checks_and_releases_from_the_header(self):
        self.assertIn("Check and release", labels(self.page))
        self.assertIn("documents.data[0].name", self.scripts)

    def test_counts_what_waits(self):
        titles = [b["children"][1]["componentProps"]["text"]
                  for b in blocks(self.page) if b.get("blockName") == "count"]
        self.assertEqual(titles, ["To release", "To re-share", "Stale check-outs"])


class TestActingOnThePage(unittest.TestCase):
    def check(self, key, label, method):
        page = page_of(key)
        self.assertIn(label, labels(page))
        self.assertIn("chatnext_plm.api." + method, " ".join(scripts(page)))

    def test_approver_decides(self):
        for label in ("Review", "Approve", "Reject"):
            self.check("approver", label, "approver.decide")
        self.assertTrue(named(page_of("approver"), "Textarea"))

    def test_planner_sets_disposition(self):
        self.assertIn("/plm/impact/", " ".join(scripts(page_of("planner"))))
        page = named_page("plm-impact")
        choice, = named(page, "Select")
        self.assertEqual(choice["componentProps"]["options"], ["Use as is", "Rework", "Scrap"])
        self.assertIn("chatnext_plm.api.planner.save_dispositions", " ".join(scripts(page)))

    def test_controller_releases_a_lock_after_confirming(self):
        page = named_page("plm-checkouts")
        release, = [b for b in named(page, "Button") if b["componentProps"].get("label") == "Release lock"]
        self.assertEqual([release["componentProps"][k] for k in ("variant", "theme", "iconLeft")],
                         ["subtle", "red", "lucide-lock"])
        self.assertNotIn("Checked-out documents", str(page))
        self.assertIn("chatnext_plm.api.doccontrol.force_release_lock", " ".join(scripts(page)))
        self.assertIn("dialog.danger(", " ".join(scripts(page)))  # a red button

    def test_admin_retries_a_sync(self):
        self.check("admin", "Retry", "admin.retry_sync")

    def test_supplier_downloads_and_signs_out(self):
        self.assertIn("window.open", " ".join(scripts(named_page("plm-shared-part"))))
        for page in (page_of("supplier"), named_page("plm-shared-part")):
            self.assertIn("Sign out", labels(page))

    def test_an_action_refreshes_the_page_data(self):
        for who in persona.PERSONAS:
            page = page_of(who.key)
            for script in scripts(page):
                if "call('chatnext_plm." in script:
                    for resource in page["resources"]:
                        if resource["resource_name"] in ("nav", "whoami"):  # no action changes the side bar
                            continue
                        if (resource["resource_name"] == "setup") != ("api.setup." in script):
                            continue  # retrying a sync finishes no setup step, and dismissing the setup syncs nothing
                        self.assertIn("%s.reload()" % resource["resource_name"], script, who.key)


class TestAdminHome(unittest.TestCase):
    def test_failed_syncs_are_a_table_with_a_retry_on_each_row(self):
        _, table = named(page_of("admin"), "List")  # the first is the checklist
        header, rows = table["children"]
        self.assertEqual([t["componentProps"]["text"] for t in named({"blocks": [header]}, "TextBlock")],
                         ["Record", "What went wrong", "Last tried", "Action"])
        retry, = named({"blocks": [rows]}, "Button")
        self.assertEqual(retry["componentProps"]["label"], "Retry")
        self.assertIn("admin.retry_sync", retry["componentEvents"]["click"]["script"])

    def test_the_checklist_links_what_is_left_to_do(self):
        checklist, _ = named(page_of("admin"), "List")
        opens, = named({"blocks": [checklist["children"][1]]}, "Button")
        self.assertEqual(opens["visibilityCondition"], "item.route && !item.done")
        self.assertEqual(opens["componentEvents"]["click"]["script"], "window.location.assign(item.route)")

    def test_the_banner_says_it_counts_setup_steps(self):
        # The list below it has more items, so a bare "steps" reads as a wrong count.
        banner, = [str(b["componentProps"]) for b in blocks(page_of("admin"))
                   if "steps_left" in str(b.get("componentProps"))]
        self.assertIn("1 setup step is left.", banner)
        self.assertIn(" setup steps are left.", banner)


class TestSupplierHome(unittest.TestCase):
    def test_one_table_lists_the_parts_to_confirm_first(self):
        page = page_of("supplier")
        (table,) = named(page, "List")
        heads = [c["children"][0]["componentProps"]["text"] for c in table["children"][0]["children"]]
        self.assertEqual(heads, ["Part", "Rev", "State", "Shared"])
        self.assertIn("b.to_confirm - a.to_confirm", table["children"][1]["componentProps"]["items"])
        found = " ".join(scripts(page))
        self.assertIn("'/plm/shared-part/' + encodeURIComponent(parts.data?.find((p) => p.to_confirm).name)", found)
        self.assertIn("'/plm/shared-part/' + encodeURIComponent(item.name)", found)


class TestSupplierPartScreen(unittest.TestCase):
    """#608: a page of its own, as in the mock-up supplier-part."""

    def setUp(self):
        self.page = named_page("plm-shared-part")
        self.header = next(b for b in blocks(self.page) if b["componentName"] == "header")

    def confirm_buttons(self, where):
        return [b for b in named(where, "Button")
                if "supplier.acknowledge" in b.get("componentEvents", {}).get("click", {}).get("script", "")]

    def texts(self):
        return [b["componentProps"]["text"] for b in named(self.page, "TextBlock")]

    def test_breadcrumbs_lead_back_to_the_list(self):
        crumbs, = named({"blocks": [self.header]}, "Breadcrumbs")
        self.assertIn("{ label: 'My parts', route: '/supplier' }", crumbs["componentProps"]["items"])
        self.assertFalse([x for x in labels(self.page) if x and x.startswith("Back")])

    def test_confirm_is_in_the_header_and_at_the_foot_on_phones(self):
        self.assertEqual(len(self.confirm_buttons({"blocks": [self.header]})), 1)
        self.assertEqual(len(self.confirm_buttons(self.page)), 1)
        # test_phone_shell holds the copies at the foot to the header's buttons
        self.assertTrue([b for b in blocks(self.page) if b.get("blockName") == "foot"])

    def test_confirm_names_the_revision_and_shows_only_with_something_to_confirm(self):
        for button in self.confirm_buttons(self.page):
            self.assertTrue(button["componentProps"]["label"].startswith("Confirm I have rev {{"))
            self.assertTrue(button["visibilityCondition"].endswith("?.to_confirm"))

    def test_a_part_with_no_file_says_so(self):
        self.assertIn("There is no file for this revision yet.", self.texts())

    def test_a_file_row_shows_name_type_and_size_with_a_download(self):
        rows = next(b for b in named(self.page, "Repeater")
                    if "documents" in b["componentProps"]["data"])
        inside = {"blocks": rows["children"]}
        self.assertEqual([b["componentProps"]["text"] for b in named(inside, "TextBlock")],
                         ["{{ dataItem.title }}", "{{ dataItem.info }}"])
        self.assertEqual(labels(inside), ["Download"])

    def test_the_replaced_revision_is_an_alert(self):
        alerts = [str(b["componentProps"]) for b in named(self.page, "Alert")]
        self.assertTrue([a for a in alerts if "Stop using rev" in a])

    def test_a_failed_load_can_be_retried(self):
        self.assertIn("Try again", labels(self.page))
        self.assertIn("parts.reload()", scripts(self.page))

    def test_the_page_reads_only_what_is_shared(self):
        urls = {r["url"].rsplit("api.", 1)[-1] for r in self.page["resources"]}
        self.assertEqual({u for u in urls if u.startswith(("engineer", "common.get_part"))}, set())
        self.assertIn("supplier.get_shared_parts", urls)

    def test_file_info(self):
        info = persona.file_info
        self.assertEqual(info("/private/files/a.step", 1258291), "STEP · 1.2 MB")
        self.assertEqual(info("/files/a.pdf", 500), "PDF · 500 B")
        self.assertEqual(info("/files/noextension", None), "")


class TestDocumentsRowActions(unittest.TestCase):
    """#548: the three actions of a row were drawn over the next row."""

    def test_the_actions_have_room_and_the_row_grows_when_they_wrap(self):
        (page,) = [p for p in pages().values() if p["route"] == "/documents"]
        (table,) = named(page, "List")
        self.assertEqual(table["componentProps"]["columns"][-1], "minmax(7rem, 1fr)")
        (row,) = named(page, "ListRow")
        self.assertEqual(row["baseStyles"]["height"], "auto")


class TestNarrowTables(unittest.TestCase):
    """#633: at 820 px the name column shrank to nothing and the badge was drawn over it."""

    def test_every_table_fits_a_window_of_820_px(self):
        def least(track):
            return float(re.match(r"(?:minmax\()?(\d+)", track)[1]) * 16

        for page in pages().values():
            for table in named(page, "List"):
                tracks = table["componentProps"]["columns"]
                width = sum(map(least, tracks)) + 16 * (len(tracks) - 1)
                self.assertLessEqual(width, 560, (page["page_name"], tracks))


class TestVersionsTable(unittest.TestCase):
    """#555: the Version column took the spare width, and By showed an address."""

    def test_the_comment_takes_the_spare_width_and_who_and_when_are_shown(self):
        page = named_page("plm-document-check-in")
        (table,) = named(page, "List")
        self.assertEqual(table["componentProps"]["columns"],
                         ["5rem", "minmax(8rem, 1fr)", "minmax(4rem, 10rem)", "minmax(4rem, 6rem)", "minmax(4rem, 7rem)"])
        texts = [b["componentProps"]["text"] for b in named(page, "TextBlock")]
        self.assertIn("{{ item.by }}", texts)
        self.assertIn("{{ item.date }}", texts)


class TestCardText(unittest.TestCase):
    def texts(self, key):
        return [b["componentProps"]["text"] for b in named(page_of(key), "TextBlock")]

    def test_dates_are_shown_without_the_time(self):
        shown = self.texts("supplier")
        self.assertIn("{{ item.shared_on }}", shown)
        self.assertFalse([t for t in shown if "released_on" in t])


class TestRevisionNotice(FrappeTest):
    def parts(self, shares, revisions):
        self.frappe.roles = ["PLM Supplier"]
        self.frappe.tables.update({
            "PLM Supplier Share": [
                {"name": "S-" + rev, "user": user, "item_revision": rev,
                 "acknowledged": 1 if on else 0, "acknowledged_on": on}
                for rev, user, on in shares],
            "PLM Item Revision": [
                {"name": name, "part_number": part, "revision": letter, "state": state,
                 "released_on": released}
                for name, part, letter, state, released in revisions],
            "PLM Document Link": [], "PLM Document": []})
        return {p["name"]: p for p in self.load("api.supplier").get_shared_parts()}

    REVISIONS = [("P-A", "P", "A", "Obsolete", "2026-01-01"),
                 ("P-B", "P", "B", "Obsolete", "2026-02-01"),
                 ("P-C", "P", "C", "Released", "2026-03-01"),
                 ("Q-A", "Q", "A", "Released", "2026-01-01")]

    def test_names_the_latest_earlier_revision_the_supplier_confirmed(self):
        me = "me@example.com"
        parts = self.parts([("P-A", me, "2026-01-02 09:00:00"), ("P-B", me, "2026-02-02 09:00:00"),
                            ("P-C", me, None), ("Q-A", me, "2026-01-05 10:30:00")],
                           self.REVISIONS)
        self.assertEqual(parts["P-C"]["previous_revision"], "B")
        self.assertIsNone(parts["P-C"]["confirmed_on"])
        self.assertIn("shared_on", parts["P-C"])
        self.assertIsNone(parts["Q-A"]["previous_revision"])
        self.assertEqual(parts["Q-A"]["confirmed_on"], "5 Jan")

    def test_shows_share_dates_as_the_table_prints_them(self):
        self.frappe.roles = ["PLM Supplier"]
        self.frappe.tables.update({
            "PLM Supplier Share": [{"name": "S", "user": "me@example.com", "item_revision": "Q-A",
                                    "acknowledged": 0, "shared_on": "2025-12-02 09:00:00"}],
            "PLM Item Revision": [{"name": "Q-A", "part_number": "Q", "revision": "A",
                                   "state": "Released"}],
            "PLM Document Link": [], "PLM Document": []})
        part = self.load("api.supplier").get_shared_parts()[0]
        self.assertEqual(part["shared_on"], "2 Dec 2025")

    def test_ignores_unconfirmed_and_other_suppliers_confirmations(self):
        parts = self.parts([("P-A", "other@example.com", "2026-01-02 09:00:00"),
                            ("P-B", "me@example.com", None), ("P-C", "me@example.com", None)],
                           self.REVISIONS)
        self.assertIsNone(parts["P-C"]["previous_revision"])


class TestPortalData(FrappeTest):
    def test_approver_queue_carries_what_is_needed_to_decide(self):
        self.frappe.roles = ["PLM Approver"]
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E1", "state": "In Approval", "modified": "2026-01-01 00:00:00",
                         "reason": "Cracks", "impact_summary": "2 work orders"}],
            "PLM ECO Approval": [{"parent": "E1", "parenttype": "PLM ECO", "decision": "Pending",
                                  "approver_role": "PLM Approver", "user": None}],
            "PLM ECO Item": [{"parent": "E1", "parenttype": "PLM ECO", "item_revision_from": "P-A",
                              "item_revision_to": "P-B", "change_description": "Thicker"}]})
        row = self.load("api.approver").get_queue()[0]
        self.assertEqual((row["reason"], row["impact_summary"]), ("Cracks", "2 work orders"))
        self.assertEqual(row["changes"], "P-A → P-B: Thicker")

    def test_the_queue_returns_every_field_its_pages_show(self):
        self.queue_with_boms()
        row = self.load("api.approver").get_queue()[0]
        lists = [b for name in ("approver", "quality") for b in blocks(page_of(name))
                 if "queue.data" in str(b.get("componentProps", {}).get("data"))]
        self.assertEqual(len(lists), 2)
        for shown in lists:
            fields = set(re.findall(r"dataItem\.(\w+)", json.dumps(shown)))
            self.assertIn("changes", fields)
            self.assertEqual(fields - set(row), set())

    def queue_with_boms(self):
        def line(parent, component, qty):
            return {"parent": parent, "parenttype": "PLM BOM", "component": component,
                    "qty": qty, "uom": "Nos"}

        self.frappe.roles = ["PLM Approver"]
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E1", "title": "Bracket", "eco_type": "Change", "priority": "High",
                         "reason": "Cracks", "impact_summary": "2 work orders", "state": "In Approval",
                         "modified": "2026-01-01 00:00:00"}],
            "PLM ECO Approval": [{"parent": "E1", "parenttype": "PLM ECO", "decision": "Pending",
                                  "approver_role": "PLM Approver", "user": None}],
            "PLM ECO Item": [{"parent": "E1", "parenttype": "PLM ECO", "bom_from": "BOM-1",
                              "bom_to": "BOM-2"}],
            "PLM BOM Line": [line("BOM-1", "Screw", 4), line("BOM-1", "Washer", 4),
                             line("BOM-2", "Screw", 6), line("BOM-2", "Nut", 1.5)]})
        return self.load("api.approver").get_queue()[0]["changes"]

    def test_approver_sees_which_bom_lines_change(self):
        self.assertEqual(self.queue_with_boms(), "\n".join([
            "BOM-1 → BOM-2", "Added Nut: qty per unit 1.5", "Removed Washer: qty per unit 4",
            "Changed Screw: qty per unit 4 → 6"]))

    def test_bom_lines_are_hidden_from_who_cannot_read_the_bom(self):
        self.frappe.denied = {("PLM BOM", "read")}
        self.assertEqual(self.queue_with_boms(), "BOM-1 → BOM-2")

    def test_supplier_gets_the_file_of_a_shared_document(self):
        self.frappe.roles = ["PLM Supplier"]
        self.frappe.tables.update({
            "PLM Supplier Share": [{"name": "S1", "user": "me@example.com", "item_revision": "A",
                                    "acknowledged": 0}],
            "PLM Item Revision": [{"name": "A", "state": "Released"}],
            "PLM Document Link": [{"parent": "A", "parenttype": "PLM Item Revision", "document": d}
                                  for d in ("open", "internal")],
            "PLM Document": [
                {"name": "open", "title": "Drawing", "file": "/private/files/a.pdf",
                 "state": "Released", "external_visible": 1},
                {"name": "internal", "title": "Notes", "file": "/private/files/n.pdf",
                 "state": "Released", "external_visible": 0}],
            "File": [{"file_url": "/private/files/a.pdf", "file_size": 2048}]})
        documents = self.load("api.supplier").get_shared_parts()[0]["documents"]
        self.assertEqual(documents, [
            {"document": "open", "title": "Drawing",
             "file": "/api/method/chatnext_plm.api.supplier.download?document=open",
             "file_name": "a.pdf", "info": "PDF · 2 KB"}])

    def test_admin_failures_name_the_object_to_retry(self):
        self.frappe.roles = ["PLM Administrator"]
        self.frappe.tables["PLM BOM"] = [{"name": "B1", "sync_status": "Failed"}]
        self.frappe.tables["PLM Sync Log"] = [
            {"name": "L1", "result": "Failed", "source_doctype": "PLM BOM", "source": "B1"}]
        row = self.load("api.admin").get_health()["sync_failures"][0]
        self.assertEqual((row.get("source_doctype"), row.get("source")), ("PLM BOM", "B1"))


if __name__ == "__main__":
    unittest.main()


class TestRoleListsAreTables(unittest.TestCase):
    def headers(self, key):
        page = next(p for p in pages().values() if p["route"] == "/" + key)
        return [[c["children"][0]["componentProps"]["text"] for c in table["children"][0]["children"]]
                for table in named(page, "List")]

    def test_viewer_parts_follow_the_mockup_columns(self):
        self.assertEqual(self.headers("viewer"), [["Part", "Rev", "State", "Unit", "Released"]])

    def test_past_decisions_show_the_comment(self):
        self.assertEqual(self.headers("decided"), [["Change", "Decision", "When", "Your comment"]])

    def test_quality_and_document_control_lists_are_tables(self):
        self.assertEqual(len(self.headers("quality")), 2)  # the queue opens in place
        self.assertEqual(self.headers("doccontrol")[:2], [
            ["Document", "Part", "State", "Checked in by"], ["Part", "Supplier", "Has", "Action"]])
        self.assertEqual(self.headers("shares"), [["Part", "Supplier", "Shared", "State"]])
