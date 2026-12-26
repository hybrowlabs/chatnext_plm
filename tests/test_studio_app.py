# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The exported Studio app under studio/ follows the v16 standard-app format."""
import ast
import glob
import json
import os
import re
import subprocess
import tempfile
import unittest
from unittest import mock

from chatnext_plm.logic import persona, studio_pages

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.join(ROOT, "studio", "plm")


def load(path):
    with open(path) as handle:
        return json.load(handle)


def scrub(text):
    return text.replace(" ", "_").replace("-", "_").lower()


def pages():
    return {p: load(p) for p in glob.glob(os.path.join(APP_DIR, "studio_page", "*", "*.json"))}


def walk(block):
    """The page's blocks, without the phone's second copy of a header button."""
    if block.get("blockName") == "phone-copy":  # test_phone_shell holds these to the originals
        return
    yield block
    for child in block.get("children", []):
        yield from walk(child)
    for slot in block.get("componentSlots", {}).values():
        for child in slot["slotContent"]:
            yield from walk(child)


def blocks(page):
    for root in page["blocks"]:
        yield from walk(root)


def sources(found):
    """What each Repeater and ListRows among these blocks loops over."""
    keys = {"Repeater": "data", "ListRows": "items"}
    return [b["componentProps"][keys[b["componentName"]]] for b in found
            if b["componentName"] in keys]


def scripts(page):
    for block in blocks(page):
        for event in block.get("componentEvents", {}).values():
            yield event["script"]


def whitelisted(method):
    module, name = method.rsplit(".", 1)
    with open(os.path.join(ROOT, *module.split(".")) + ".py") as handle:
        tree = ast.parse(handle.read())
    return any(
        isinstance(node, ast.FunctionDef) and node.name == name
        and any("whitelist" in ast.unparse(d) for d in node.decorator_list)
        for node in tree.body)


def git(*args):
    done = subprocess.run(("git",) + args, cwd=ROOT, capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else ""


def page_script(path):
    """The page's own script file, empty when it has none."""
    path = path[:-len("json")] + "ts"
    if not os.path.exists(path):
        return ""
    with open(path) as handle:
        return handle.read()


class TestPageStamps(unittest.TestCase):
    def stamp(self, record, on_disk=None):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(studio_pages, "ROOT", root):
            if on_disk:
                with open(os.path.join(root, "p.json"), "w") as handle:
                    handle.write(on_disk)
            return studio_pages._stamped("p.json", record)

    def test_an_unchanged_record_keeps_its_stamp(self):
        first = self.stamp({"title": "a"})
        self.assertEqual(self.stamp({"title": "a"}, first), first)

    def test_a_changed_record_is_newer_even_than_a_stamp_ahead_of_the_clock(self):
        old = json.dumps({"title": "a", "modified": "2099-01-01 00:00:00.999999"})
        new = json.loads(self.stamp({"title": "b"}, old))["modified"]
        self.assertGreater(new, "2099-01-01 00:00:00.999999")
        other = json.loads(self.stamp({"title": "c"}, old))["modified"]
        self.assertNotEqual(new, other)

    def test_every_page_changed_since_main_is_newer_than_on_main(self):
        # A merge resolved by hand could keep an old stamp, and the site would skip the page.
        base = git("merge-base", "HEAD", "origin/%s" % (os.environ.get("GITHUB_BASE_REF") or "main")).strip()
        if not base:
            self.skipTest("no main to compare with")
        for path in git("diff", "--name-only", base, "--", "studio/*.json").split():
            before = git("show", "%s:%s" % (base, path))
            if before and os.path.exists(os.path.join(ROOT, path)):
                with open(os.path.join(ROOT, path)) as handle:
                    now, old = json.load(handle), json.loads(before)
                if dict(now, modified=None) != dict(old, modified=None):
                    self.assertGreater(now["modified"], old["modified"], path)


class TestStudioApp(unittest.TestCase):
    def test_app_record(self):
        app = load(os.path.join(APP_DIR, "plm.json"))
        self.assertEqual(
            (app["doctype"], app["name"], app["route"], app["is_standard"], app["frappe_app"]),
            ("Studio App", "plm", "plm", 1, "chatnext_plm"))
        self.assertIn(app["app_home"], {p["page_name"] for p in pages().values()})

    def test_one_published_page_per_persona(self):
        found = {p["page_name"]: p for p in pages().values()}
        # Besides them, the part page every reader shares and the Manager's screens.
        self.assertEqual(set(found), {p.home_page for p in persona.PERSONAS} | {"plm-part", "plm-shared-part", "plm-release", "plm-document-release", "plm-share", "plm-checkouts",
                                      "plm-shares", "plm-decided",
                                      "plm-impact", "plm-work-orders", "plm-upcoming", "plm-review",
                                      "plm-new-change", "plm-change", "plm-changes", "plm-sync-log", "plm-setup", "plm-documents",
                                      "plm-notifications",
                                      "plm-parts", "plm-new-part", "plm-compare",
                                      "plm-bom-editor", "plm-document-check-in",
                                      "plm-edit-part", "plm-add-document",
                                      "plm-stuck", "plm-schedule", "plm-sync", "plm-request"})
        for who in persona.PERSONAS:
            page = found[who.home_page]
            self.assertEqual(persona.home_route_for([who.role]), "/plm" + page["route"])
            self.assertEqual(
                (page["published"], page.get("allow_guest", 0), page["studio_app"], page["is_standard"]),
                (1, 0, "plm", 1))

    def test_file_names_follow_the_page_title(self):
        for path, page in pages().items():
            stem = scrub(page["page_title"])
            self.assertEqual(path.split(os.sep)[-2:], [stem, stem + ".json"])
            self.assertEqual(page["name"], stem)

    def test_block_tree(self):
        for page in pages().values():
            self.assertEqual(len(page["blocks"]), 1)
            self.assertEqual(page["blocks"][0]["componentId"], "root")
            self.assertEqual(page["blocks"][0]["originalElement"], "body")
            ids = [b["componentId"] for b in blocks(page)]
            self.assertEqual(len(ids), len(set(ids)), page["page_name"])
            for block in blocks(page):
                self.assertEqual(block.get("originalElement") is not None,
                                 block["componentName"] in ("div", "header"), block["componentId"])

    def test_resources_call_whitelisted_methods(self):
        for page in pages().values():
            self.assertTrue(page["resources"], page["page_name"])
            for resource in page["resources"]:
                self.assertEqual((resource["resource_type"], resource["auto"]), ("API Resource", 1))
                self.assertTrue(whitelisted(resource["url"]), resource["url"])
                # params is a JSON column: the database rejects "", only null or JSON fits.
                if resource.get("params") is not None:
                    self.assertIsInstance(json.loads(resource["params"]), dict)
            for script in scripts(page):
                for method in [s for s in script.split("'") if s.startswith("chatnext_plm.")]:
                    self.assertTrue(whitelisted(method), method)

    def test_json_columns_hold_null_or_json(self):
        # Every JSON-typed column of the Studio child tables, not only the ones used today.
        for name, page in pages().items():
            for resource in page["resources"]:
                for field in ("fields", "filters", "params", "whitelisted_methods"):
                    value = resource.get(field)
                    if value is not None:
                        with self.subTest(page=name, field=field):
                            json.loads(value)

    def test_string_variables_are_json_encoded(self):
        # Studio runs JSON.parse on a String variable's initial value; "" crashes the page.
        for page in pages().values():
            for variable in page["variables"]:
                if variable["variable_type"] == "String":
                    self.assertIsInstance(json.loads(variable["initial_value"] or "null"), str)

    def test_every_list_has_empty_and_error_states(self):
        for page in pages().values():
            conditions = " ".join(b.get("visibilityCondition", "") for b in blocks(page))
            for block in blocks(page):
                if not sources([block]):
                    continue
                source = sources([block])[0].strip("{}( ").split(".")[0]
                if source in ("dataItem", "JSON"):  # nested in a card, or kept on the page itself
                    continue
                self.assertIn("%s.error" % source, conditions, page["page_name"])
                if (page["page_name"], source) == ("plm-sync", "sync"):
                    continue  # #563: the failures are hidden while there are none
                if (page["page_name"], source) == ("plm-admin-home", "setup"):
                    continue  # the checklist goes away when everything on it is done
                self.assertIn("%s.fetched" % source, conditions, page["page_name"])

    def test_every_table_shows_the_records_name_first(self):
        """The first text of a row is in ink and weight 500; the lines under it are not (#542)."""
        found = 0
        for page in pages().values():
            for block in blocks(page):
                if block["componentName"] != "ListRow":
                    continue
                name = next(b for b in blocks({"blocks": [block["children"][0]]})
                            if b["componentName"] in ("TextBlock", "Button"))
                if name["componentName"] == "TextBlock":
                    found += 1
                    styles = name["baseStyles"]
                    self.assertEqual((styles["color"], styles.get("fontWeight")),
                                     ("var(--ink-gray-8)", "500"), page["page_name"])
                else:  # a name that is a link; the component already gives it the ink colour
                    styles = name["baseStyles"]
                    self.assertEqual((styles.get("fontSize"), styles.get("fontWeight")),
                                     ("13px", "500"), page["page_name"])
                for cell in block["children"][1:]:  # a link further along is an action
                    for link in blocks({"blocks": [cell]}):
                        if link["componentName"] == "Button":
                            self.assertNotIn("fontWeight", link.get("baseStyles", {}), page["page_name"])
        self.assertGreater(found, 20)

    def test_a_state_has_one_colour_on_every_page(self):
        """Obsolete is a normal result, so no page shows it in red (#541)."""
        themes = [b["componentProps"].get("theme", "") for page in pages().values() for b in blocks(page)
                  if b["componentName"] == "Badge"]
        self.assertFalse([t for t in themes if "Obsolete" in t])

    def test_personas_without_desk_access_get_no_desk_links(self):
        roles = load(os.path.join(ROOT, "chatnext_plm", "fixtures", "role.json"))
        no_desk = {r["role_name"] for r in roles if not r.get("desk_access")}
        found = {p["page_name"]: p for p in pages().values()}
        for who in persona.PERSONAS:
            if who.role in no_desk:
                self.assertNotIn("/desk/", " ".join(scripts(found[who.home_page])))

    def test_desk_links_open_only_what_the_role_can_read(self):
        readable = {}
        for path in glob.glob("chatnext_plm/chatnext_plm/doctype/*/*.json"):
            with open(path) as handle:
                record = json.load(handle)
            if record.get("doctype") == "DocType":
                slug = record["name"].lower().replace(" ", "-")
                readable[slug] = {p["role"] for p in record.get("permissions", []) if p.get("read")}
        found = {p["page_name"]: p for p in pages().values()}
        for who in persona.PERSONAS:
            for slug in re.findall(r"/desk/([a-z-]+)", " ".join(scripts(found[who.home_page]))):
                self.assertIn(who.role, readable.get(slug, ()), (who.key, slug))

    def test_committed_files_match_the_page_definitions(self):
        for relative, content in studio_pages.files().items():
            with open(os.path.join(ROOT, relative)) as handle:
                self.assertEqual(handle.read(), content, "run scripts/build_studio.py")
        scripted = [path for path in pages() if page_script(path)]
        self.assertEqual(len(pages()) + len(scripted) + 2, len(studio_pages.files()))

    def test_no_browser_dialogs_and_every_dialog_has_its_page_script(self):
        for path, page in pages().items():
            found = " ".join(scripts(page))
            self.assertNotIn("window.confirm", found, path)
            self.assertEqual("dialog.confirm(" in found or "dialog.danger(" in found,
                             "return { dialog }" in page_script(path), path)

    def test_a_new_search_cancels_the_one_before_it(self):
        searches = set()
        for path, page in pages().items():
            for resource in page["resources"]:
                searched = re.search(r"{{ (search|series|people) }}", resource.get("params") or "") is not None
                name = resource["resource_name"]
                self.assertEqual(searched, "%s.abort()" % name in page_script(path), (path, name))
                if searched:
                    searches.add(resource["url"].split(".api.")[1])
        self.assertEqual(searches, {
            "viewer.search_parts", "engineer.search_parts", "engineer.search_components",
            "doccontrol.search_released_parts", "doccontrol.search_draft_parts",
            "setup.get_next_part_number", "invites.get_invite_options"})

    def test_every_side_bar_icon_is_where_tailwind_reads(self):
        sources = ""
        for path in glob.glob(os.path.join(APP_DIR, "**", "*.[jv]*"), recursive=True):
            with open(path) as handle:
                sources += handle.read()
        for icon in persona.NAV_ICONS.values():
            self.assertRegex(sources, r'"%s"' % re.escape(icon))

    def test_scripts_reload_only_the_data_their_page_declares(self):
        for path, page in pages().items():
            declared = {r["resource_name"] for r in page["resources"]}
            for script in scripts(page):
                unknown = set(re.findall(r"\b(\w+)\.reload\(\)", script)) - declared
                self.assertEqual(unknown, set(), (path, script))

    def test_colour_tokens_that_no_longer_exist_are_not_used(self):
        # Without them a background is transparent: page content showed through the phone tabs.
        for relative, content in studio_pages.files().items():
            for token in ("--surface-white", "--ink-white"):
                self.assertNotIn(token, content, relative)

    def test_header_and_body_keep_their_height_in_the_scrolling_column(self):
        # A shrunk header spills its buttons over the hint; a shrunk body loses its bottom space.
        for path, page in pages().items():
            found = list(blocks(page))
            headers = [b for b in found if b["componentName"] == "header"]
            bodies = [b for b in found if b.get("blockName") == "content"]
            self.assertTrue(headers and bodies, path)
            for block in headers + bodies:
                self.assertEqual(block["baseStyles"].get("flexShrink"), 0, path)
            self.assertEqual(headers[0]["baseStyles"].get("flexWrap"), "wrap", path)

    def test_a_phone_card_does_not_label_an_empty_value(self):
        cell = studio_pages._Page().list_cell(
            1, "Message", "9rem", [("text", "{{ dataItem.message }}", None, None)])
        label, value = cell["children"]
        self.assertEqual(value["componentProps"]["text"], "{{ dataItem.message }}")
        self.assertEqual(label["visibilityCondition"],
                         "[dataItem.message].some((v) => v || v === 0)")
        link = studio_pages._Page().list_cell(
            1, "Order", "9rem", [("link", "Open", "go()", "dataItem.order")])
        self.assertEqual(link["children"][0]["visibilityCondition"],
                         "[dataItem.order].some((v) => v || v === 0)")

    def test_no_theme_that_a_badge_lacks(self):
        # Studio's Badge draws these gray.
        for relative, content in studio_pages.files().items():
            self.assertNotRegex(content, r"'(orange|yellow)'", relative)

    def test_old_fixture_is_gone(self):
        self.assertFalse(os.path.exists(
            os.path.join(ROOT, "chatnext_plm", "fixtures", "studio_page.json")))


if __name__ == "__main__":
    unittest.main()
