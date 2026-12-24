# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""#561: desktop lists use the page width, one line per row, and the row opens the record."""
import json
import unittest

from tests.test_portal_pages import named, pages


def page_at(route):
    (page,) = [p for p in pages().values() if p["route"] == route]
    return page


class TestPageWidth(unittest.TestCase):
    def test_the_body_stretches_instead_of_shrinking_to_its_content(self):
        for page in pages().values():
            for body in [b for b in named(page, "div") if b.get("blockName") == "content"]:
                self.assertEqual(body["baseStyles"].get("width"), "100%", page["route"])
                self.assertNotIn("margin", body["baseStyles"], page["route"])


class TestScheduleTable(unittest.TestCase):
    def setUp(self):
        (self.table,) = named(page_at("/schedule"), "List")

    def test_each_fact_has_its_own_column(self):
        labels = [b["componentProps"]["text"]
                  for head in named_in(self.table, "ListHeaderCell")
                  for b in named_in(head, "TextBlock")]
        self.assertEqual(labels, ["Change", "State", "Raised by", "Submitted",
                                  "Decision or effective"])
        self.assertNotIn(" · ", json.dumps(self.table))

    def test_the_row_opens_the_change(self):
        (row,) = named_in(self.table, "ListRow")
        self.assertIn("encodeURIComponent(item.name)", row["componentEvents"]["click"]["script"])
        self.assertEqual(named_in(self.table, "Button"), [])


class TestChangesTable(unittest.TestCase):
    def test_the_row_opens_the_change(self):
        table = named(page_at("/changes"), "List")[0]
        (row,) = named_in(table, "ListRow")
        self.assertIn("encodeURIComponent(item.name)", row["componentEvents"]["click"]["script"])
        self.assertEqual(named_in(table, "Button"), [])


class TestPhoneRows(unittest.TestCase):
    def test_the_cards_do_not_touch(self):
        # The release checks are plain lines on a phone, see test_manager_screens.
        rows = [row for page in pages().values() for table in named(page, "ListRows")
                if table["componentProps"]["items"] != "{{ preview.data?.checks || [] }}"
                for row in named_in(table, "ListRow")]
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["mobileStyles"]["marginBottom"], "8px")
            self.assertEqual(row["mobileStyles"]["rowGap"], "6px")


class TestRoleHomes(unittest.TestCase):
    """#562: the whole row opens the record, a lone count is not a full-width box."""

    def test_a_row_with_one_link_opens_it_wherever_it_is_clicked(self):
        for route in ("/quality", "/decided"):
            for table in named(page_at(route), "List"):
                if "Your past decisions" in json.dumps(table) or "eco_type" in json.dumps(table):
                    (row,) = named_in(table, "ListRow")
                    self.assertIn("encodeURIComponent(item.",
                                  row["componentEvents"]["click"]["script"], route)
                    self.assertEqual(named_in(table, "Button"), [], route)

    def test_a_row_with_its_own_actions_is_not_clickable(self):
        for page in pages().values():
            for table in named(page, "List"):
                for row in named_in(table, "ListRow"):
                    if named_in(row, "Button"):
                        self.assertNotIn("componentEvents", row, page["route"])

    def test_the_decision_date_is_worded(self):
        self.assertIn("{{ item.decided }}", json.dumps(named(page_at("/decided"), "List")))

    def test_a_lone_count_is_only_as_wide_as_it_needs(self):
        (strip,) = [b for b in named(page_at("/quality"), "div")
                    if [c.get("blockName") for c in b.get("children") or []] == ["count"]]
        self.assertEqual(strip["baseStyles"]["alignSelf"], "flex-start")
        self.assertEqual(strip["baseStyles"]["width"], "auto")


def named_in(block, name):
    found = [block] if block.get("componentName") == name else []
    children = list(block.get("children") or [])
    for slot in (block.get("componentSlots") or {}).values():
        children += slot["slotContent"]
    for child in children:
        found += named_in(child, name)
    return found


if __name__ == "__main__":
    unittest.main()
