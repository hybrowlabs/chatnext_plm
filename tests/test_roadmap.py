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


def log_lines(text):
    return [l for l in text.partition("## Progress log")[2].splitlines() if l.startswith("- ")]


def needs_update(changed, old, new):
    """True when files changed but the roadmap gained no progress line."""
    return bool(changed) and not set(log_lines(new)) - set(log_lines(old))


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

    def test_every_progress_line_names_a_milestone(self):
        names = {r[0] for r in self.milestones}
        self.assertTrue(log_lines(self.text))
        for line in log_lines(self.text):
            found = re.match(r"- (M\d+) \(#\d+\): \S", line)
            self.assertTrue(found and found.group(1) in names, line)


class TestEveryChangeUpdatesTheRoadmap(unittest.TestCase):
    def test_rule(self):
        old, new = "## Progress log\n- M1 (#1): a\n", "## Progress log\n- M1 (#1): a\n- M1 (#2): b\n"
        self.assertFalse(needs_update([], old, old))
        self.assertTrue(needs_update(["x.py"], old, old))
        self.assertTrue(needs_update([ROADMAP], old, old.replace("## ", "note\n## ")))
        self.assertFalse(needs_update(["x.py", ROADMAP], old, new))

    def test_this_change(self):
        base_ref = os.environ.get("GITHUB_BASE_REF")
        base = (git("merge-base", "HEAD", "origin/%s" % (base_ref or "main")) or "").strip()
        if not base:
            # CI must not pass by failing to look; a copy without history has nothing to compare.
            self.assertFalse(base_ref, "cannot compare with %s; see scripts/check.sh" % base_ref)
            self.skipTest("no origin/main to compare with")
        changed = (git("diff", "--name-only", base) + git("ls-files", "--others", "--exclude-standard")).split()
        old = git("show", "%s:%s" % (base, ROADMAP)) or ""
        self.assertFalse(needs_update(changed, old, (ROOT / ROADMAP).read_text()),
                         "add a line under 'Progress log' in %s and update the statuses" % ROADMAP)


if __name__ == "__main__":
    unittest.main()
