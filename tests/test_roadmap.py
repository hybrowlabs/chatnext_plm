# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""docs/04-roadmap.md gives every milestone a status, and every change updates it."""
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = "docs/04-roadmap.md"
STATUSES = {"Done", "In progress", "Not started"}


def rows(text, first_cell):
    """Table rows whose first cell matches first_cell, as lists of cells."""
    out = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and re.fullmatch(first_cell, cells[0]):
            out.append(cells)
    return out


def needs_update(changed, added):
    """True when files changed but no progress file came with them."""
    return bool(changed) and not any(re.fullmatch(r"docs/progress/\d+\.md", p) for p in added)


def git(*args):
    done = subprocess.run(("git",) + args, cwd=ROOT, capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


class TestStatuses(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / ROADMAP).read_text()
        self.milestones = rows(self.text, r"M\d+")
        self.items = rows(self.text, r"B\d+")

    def test_every_milestone_and_item_has_one_row_with_a_known_status(self):
        self.assertTrue(self.milestones and self.items)
        for table in (self.milestones, self.items):
            names = [r[0] for r in table]
            self.assertEqual(len(names), len(set(names)), names)
        for row in self.milestones:
            self.assertIn(row[2], STATUSES, row[0])
        for row in self.items:
            self.assertIn(row[-1], STATUSES, row[0])

    def test_a_milestone_status_follows_its_items(self):
        for name, _scope, status, remaining in self.milestones:
            found = {r[-1] for r in self.items if r[1] == name}
            self.assertTrue(found, "%s has no backlog item" % name)
            expected = found.pop() if len(found) == 1 else "In progress"
            self.assertEqual(status, expected, name)
            self.assertEqual(remaining == "—", status == "Done", "%s: say what remains" % name)

    def test_every_progress_file_names_a_milestone(self):
        names = {r[0] for r in self.milestones}
        files = sorted((ROOT / "docs/progress").glob("*.md"))
        self.assertTrue(files)
        for path in files:
            found = re.fullmatch(r"(M\d+): \S.*\n?", path.read_text())
            self.assertRegex(path.name, r"^\d+\.md$")
            self.assertTrue(found and found.group(1) in names,
                            "%s: one line, 'M<n>: what changed'" % path.name)


class TestEveryChangeUpdatesTheRoadmap(unittest.TestCase):
    def test_rule(self):
        self.assertFalse(needs_update([], []))
        self.assertTrue(needs_update(["x.py"], []))
        self.assertTrue(needs_update(["x.py", ROADMAP], ["docs/progress/notes.md"]))
        self.assertFalse(needs_update(["x.py"], ["docs/progress/12.md"]))

    def test_this_change(self):
        base_ref = os.environ.get("GITHUB_BASE_REF")
        base = (git("merge-base", "HEAD", "origin/%s" % (base_ref or "main")) or "").strip()
        if not base:
            # CI must not pass by failing to look; a copy without history has nothing to compare.
            self.assertFalse(base_ref, "cannot compare with %s; see scripts/check.sh" % base_ref)
            self.skipTest("no origin/main to compare with")
        untracked = git("ls-files", "--others", "--exclude-standard").split()
        changed = git("diff", "--name-only", base).split() + untracked
        added = git("diff", "--name-only", "--diff-filter=AM", base).split() + untracked
        self.assertFalse(needs_update(changed, added),
                         "add docs/progress/<issue>.md and update the statuses in %s" % ROADMAP)


if __name__ == "__main__":
    unittest.main()
