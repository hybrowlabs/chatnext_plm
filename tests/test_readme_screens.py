# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A UI change must show up in the README: a retaken screenshot, or a note that it is older."""
import importlib.util
import json
import pathlib
import re
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("readme_screens", ROOT / "scripts" / "readme_screens.py")
screens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screens)

OLDER = screens.OLDER


def section(readme):
    return readme.split("\n## Screenshots\n", 1)[1].split("\n## ", 1)[0]


def problems(readme, manifest, digest_of):
    """What is wrong between the README's screenshots and the UI they claim to show."""
    found = []
    blocks = [b.strip() for b in section(readme).split("\n\n")]
    for image, entry in manifest["screenshots"].items():
        at = next((i for i, b in enumerate(blocks) if "(%s)" % image in b), None)
        if at is None:
            found.append("%s is not shown under Screenshots" % image)
            continue
        marked = at + 1 < len(blocks) and blocks[at + 1] == OLDER
        stale = digest_of(entry["sources"]) != entry["digest"]
        if stale and not marked:
            found.append("%s: its screen changed. Retake it and run scripts/readme_screens.py %s,"
                         " or put this paragraph under it: %s" % (image, image, OLDER))
        if marked and not stale:
            found.append("%s is current; remove the older-screen note" % image)
    return found


class TestReadmeScreens(unittest.TestCase):
    manifest = json.loads(screens.MANIFEST.read_text())
    readme = (ROOT / "README.md").read_text()

    def test_a_retaken_picture_loses_its_older_note_and_no_other(self):
        readme = "![a](x/a.png)\n\n%s\n\n![b](x/b.png)\n\n%s\n" % (OLDER, OLDER)
        self.assertEqual(screens.current(readme, "x/a.png"),
                         "![a](x/a.png)\n\n![b](x/b.png)\n\n%s\n" % OLDER)

    def test_screenshots_match_the_ui_or_say_they_are_older(self):
        self.assertEqual(problems(self.readme, self.manifest, screens.digest), [])

    def test_a_release_with_an_older_picture_fails_the_check(self):
        for text, stops in (("![a](a.png)\n", False), ("![a](a.png)\n\n%s\n" % OLDER, True)):
            with tempfile.TemporaryDirectory() as folder:
                readme = pathlib.Path(folder) / "README.md"
                readme.write_text(text)
                with mock.patch.object(screens, "README", readme):
                    if stops:
                        self.assertRaises(SystemExit, screens.main, ["--check"])
                    else:
                        screens.main(["--check"])

    def test_every_readme_screenshot_is_there(self):
        for image in self.manifest["screenshots"]:
            self.assertTrue((ROOT / image).is_file(), image)

    def test_a_release_brings_its_pictures_and_marks_a_screen_changed_since(self):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)

            def git(*args):
                subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                               cwd=root, check=True, capture_output=True)

            def write(names, picture):
                (root / "docs/images").mkdir(parents=True, exist_ok=True)
                for name in names:
                    (root / ("docs/images/%s.png" % name)).write_bytes(picture)
                shots = {"docs/images/%s.png" % n: {"sources": [n + ".js"],
                                                    "digest": screens.digest([n + ".js"], root)}
                         for n in names}
                (root / "docs/images/screens.json").write_text(json.dumps({"screenshots": shots}))
                (root / "README.md").write_text("x\n## Screenshots\n\n" + "\n\n".join(
                    "![%s](docs/images/%s.png)" % (n, n) for n in names) + "\n\n## Next\n")

            (root / "a.js").write_text("a")
            (root / "b.js").write_text("b")
            (root / "new.js").write_text("new")
            write(["a", "b"], b"released")
            git("init", "-q")
            git("add", "-A")
            git("commit", "-qm", "release")
            git("tag", "released")
            (root / "b.js").write_text("b changed")
            write(["a", "b", "new"], b"old")
            # Twice: a second run changes nothing.
            for _ in range(2):
                self.assertEqual(screens.take_release("released", root),
                                 ["docs/images/a.png", "docs/images/b.png"])
                self.assertEqual([(root / ("docs/images/%s.png" % n)).read_bytes()
                                  for n in ("a", "b", "new")], [b"released", b"released", b"old"])
                readme = (root / "README.md").read_text()
                self.assertEqual(readme.count(OLDER), 1)
                self.assertIn("![b](docs/images/b.png)\n\n%s\n" % OLDER, readme)
                manifest = json.loads((root / "docs/images/screens.json").read_text())
                self.assertEqual(problems(readme, manifest, lambda s: screens.digest(s, root)), [])

    def test_every_readme_screenshot_is_tracked(self):
        shown = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", section(self.readme))
        self.assertEqual(sorted(shown), sorted(self.manifest["screenshots"]))

    def test_every_ui_file_is_pictured_or_listed_as_not_yet(self):
        pictured = {s for e in self.manifest["screenshots"].values() for s in e["sources"]}
        waiting = set(self.manifest["not_pictured"])
        self.assertEqual(sorted(set(screens.ui_files()) - pictured - waiting), [],
                         "new UI: add a screenshot, or list it in not_pictured")
        # not_pictured may name a screen whose pull request has not merged yet.
        self.assertEqual(sorted(pictured - set(screens.ui_files())), [], "file is gone")
        self.assertEqual(sorted(pictured & waiting), [])

    def test_a_changed_screen_is_reported_until_noted_or_retaken(self):
        manifest = {"screenshots": {"a.png": {"sources": [], "digest": "old"}}}
        plain = "x\n## Screenshots\n\n![a](a.png)\n\n## Next\n"
        noted = plain.replace("(a.png)", "(a.png)\n\n" + OLDER)
        self.assertTrue(problems(plain, manifest, lambda s: "new"))
        self.assertEqual(problems(noted, manifest, lambda s: "new"), [])
        self.assertTrue(problems(noted, manifest, lambda s: "old"))
        self.assertEqual(problems(plain, manifest, lambda s: "old"), [])


if __name__ == "__main__":
    unittest.main()
