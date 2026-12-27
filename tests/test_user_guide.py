# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The user guide names only pages and labels that the app has, and covers every role."""
import json
import pathlib
import re
import unittest

from chatnext_plm.logic import persona

ROOT = pathlib.Path(__file__).resolve().parent.parent
GUIDE = (ROOT / "docs" / "08-user-guide.md").read_text()
APP = ROOT / "chatnext_plm"


def _page_routes():
    pages = (ROOT / "studio" / "plm" / "studio_page").glob("*/*.json")
    return {"/plm" + json.loads(path.read_text())["route"].split("/:")[0] for path in pages}


def _interface_text():
    """Every file a user-visible label can come from, as one string."""
    files = [*(ROOT / "studio" / "plm").rglob("*.json"), *(ROOT / "studio" / "plm").rglob("*.vue"),
             *APP.rglob("*.json"), *(APP / "chatnext_plm" / "doctype").rglob("*.js"),
             *(APP / "chatnext_plm" / "report").rglob("*.py"),
             *(APP / "public" / "js").glob("*.js"), APP / "logic" / "persona.py",
             APP / "logic" / "next_step.py"]
    return "\n".join(path.read_text() for path in files)


class TestUserGuide(unittest.TestCase):
    def test_every_page_named_exists(self):
        named = {route.rstrip("/") for route in re.findall(r"`(/plm/[a-z-]+/?)", GUIDE)}
        self.assertTrue(named)
        self.assertEqual(named - _page_routes(), set())

    def test_every_role_has_a_section_with_its_home(self):
        for person in persona.PERSONAS:
            section = re.search(r"(?ms)^### %s$(.+?)(?=^##)" % re.escape(person.role), GUIDE)
            self.assertTrue(section, person.role)
            self.assertIn("`%s`" % persona.page_route(person), section.group(1))

    def test_every_bold_label_is_in_the_interface(self):
        text = _interface_text()
        labels = set(re.findall(r"\*\*(.+?)\*\*", GUIDE))
        self.assertTrue(labels)
        self.assertEqual(sorted(label for label in labels if label not in text), [])


if __name__ == "__main__":
    unittest.main()
