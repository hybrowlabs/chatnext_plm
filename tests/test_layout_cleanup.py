# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The layout every page shares stays quiet: no hint line, no repeated heading (#542)."""
import unittest

from tests.test_studio_app import blocks, pages


def texts(block):
    return [b["componentProps"].get("text") for b in blocks_under(block) if b["componentName"] == "TextBlock"]


def blocks_under(block):
    yield block
    for child in block.get("children", []):
        yield from blocks_under(child)


class TestLayoutCleanup(unittest.TestCase):
    def test_no_sentence_sits_under_the_header(self):
        for page in pages().values():
            body, = [b for b in blocks(page) if b.get("blockName") == "content"]
            first = body["children"][0]
            # A message shown only in some state is not a hint.
            self.assertFalse(first["componentName"] == "TextBlock" and not first.get("visibilityCondition")
                             and "{{" not in first["componentProps"]["text"], page["page_name"])

    def test_a_list_does_not_repeat_the_page_heading(self):
        for page in pages().values():
            for heading in ("Parts", "Documents"):
                if page["page_name"] == "plm-" + heading.lower():
                    self.assertEqual(texts(page["blocks"][0]).count(heading), 1, heading)

    def test_an_empty_section_is_one_line_of_text(self):
        for page in pages().values():
            icons = [b["componentProps"].get("icon") for b in blocks(page) if b["componentName"] == "Icon"]
            self.assertNotIn("lucide-inbox", icons, page["page_name"])

    def test_an_untitled_list_leaves_no_blank_line(self):
        for page in pages().values():
            headings = [b["componentProps"]["text"] for b in blocks(page)
                        if b["componentName"] == "TextBlock" and b["componentProps"].get("fontSize") == "text-lg"]
            self.assertNotIn("", headings, page["page_name"])

    def test_compare_has_breadcrumbs_and_no_back_button(self):
        page, = [p for p in pages().values() if p["page_name"] == "plm-compare"]
        self.assertEqual([b["componentName"] for b in blocks(page)].count("Breadcrumbs"), 1)
        self.assertNotIn("Back", [b.get("componentProps", {}).get("label") for b in blocks(page)])


if __name__ == "__main__":
    unittest.main()
