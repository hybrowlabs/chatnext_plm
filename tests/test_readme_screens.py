# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The README shows the screens of the latest release, and a release retakes them."""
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


def section(readme):
    return readme.split("\n## Screenshots\n", 1)[1].split("\n## ", 1)[0]


class TestReadmeScreens(unittest.TestCase):
    manifest = json.loads(screens.MANIFEST.read_text())
    readme = (ROOT / "README.md").read_text()

    def test_a_release_with_an_older_picture_fails_the_check(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = pathlib.Path(folder) / "screens.json"
            source = "scripts/readme_screens.py"
            for taken_at, stops in ((screens.digest([source]), False), ("older", True)):
                manifest.write_text(json.dumps(
                    {"screenshots": {"a.png": {"sources": [source], "digest": taken_at}}}))
                with mock.patch.object(screens, "MANIFEST", manifest):
                    if stops:
                        with self.assertRaisesRegex(SystemExit, "a.png"):
                            screens.main(["--check"])
                        screens.main(["a.png"])  # records the retaken picture
                    screens.main(["--check"])

    def test_every_readme_screenshot_is_there(self):
        for image in self.manifest["screenshots"]:
            self.assertTrue((ROOT / image).is_file(), image)

    def test_a_release_brings_its_pictures_and_their_digests(self):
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
                manifest = json.loads((root / "docs/images/screens.json").read_text())
                # b changed after the release, so its picture counts as older.
                self.assertEqual(screens.changed(manifest, root), ["docs/images/b.png"])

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


if __name__ == "__main__":
    unittest.main()
