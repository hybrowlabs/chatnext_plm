# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The desk menu is grouped into sections, with an icon on every entry."""
import json
import pathlib
import unittest

APP = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm"
MODULE = APP / "chatnext_plm"
PATH = MODULE / "sidebar" / "chatnext_plm" / "chatnext_plm.json"
ERPNEXT = {"Item", "BOM", "Work Order"}


def sections():
    found = {}
    for item in json.loads(PATH.read_text())["items"]:
        if item["type"] == "Section Break":
            current = found.setdefault(item["label"], [])
        else:
            current.append(item)
    return found


class TestSidebar(unittest.TestCase):
    def test_replaces_the_computed_menu_of_the_module(self):
        doc = json.loads(PATH.read_text())
        self.assertEqual(
            (doc["doctype"], doc["name"], doc["title"], doc["module"], doc["standard"]),
            ("Sidebar", "Chatnext PLM", "Chatnext PLM", "Chatnext PLM", 1))
        self.assertTrue(doc["header_icon"])

    def test_sections_by_task(self):
        self.assertEqual(list(sections()), ["Parts and BOMs", "Changes", "Documents", "SolidWorks",
                                            "ERPNext", "Reports", "Setup"])

    def test_every_entry_has_an_icon_and_shows_it(self):
        for item in json.loads(PATH.read_text())["items"]:
            self.assertTrue(item["icon"], item["label"])
            # An indented section hides its children's icons.
            self.assertEqual(item["indent"], 0, item["label"])
            self.assertEqual(item["child"], int(item["type"] == "Link"), item["label"])

    def test_links_exist_and_cover_the_app(self):
        linked = {(i["link_type"], i["link_to"]) for group in sections().values() for i in group}
        doctypes, reports = set(), set()
        for path in (MODULE / "doctype").glob("*/*.json"):
            doc = json.loads(path.read_text())
            if not doc.get("istable"):
                doctypes.add(doc["name"])
        for path in (MODULE / "report").glob("*/*.json"):
            reports.add(json.loads(path.read_text())["name"])
        self.assertEqual({n for t, n in linked if t == "DocType"}, doctypes | ERPNEXT)
        self.assertEqual({n for t, n in linked if t == "Report"}, reports)


if __name__ == "__main__":
    unittest.main()
