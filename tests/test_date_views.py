# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The date arithmetic of the change schedule's Gantt chart."""
import json
import os
import shutil
import subprocess
import unittest

from tests.test_studio_app import APP_DIR

COMPONENTS = os.path.join(APP_DIR, "components")
NODE = shutil.which("node")


def run(expression):
    """Evaluate an expression against dates.js."""
    with open(os.path.join(COMPONENTS, "dates.js")) as handle:
        source = handle.read().replace("export ", "")
    script = source + "\nprocess.stdout.write(JSON.stringify(%s))" % expression
    return json.loads(subprocess.check_output([NODE, "-e", script], text=True))


def span(**row):
    return run("span(%s, '2026-12-24')" % json.dumps(row))


@unittest.skipUnless(NODE, "node is not installed")
class TestDates(unittest.TestCase):
    def test_an_open_change_runs_to_today(self):
        self.assertEqual(span(submitted_on="2026-12-18 09:00:00"),
                         {"start": "2026-12-18", "end": "2026-12-24"})

    def test_a_change_ends_on_the_day_it_lands(self):
        self.assertEqual(span(submitted_on="2026-12-08", lands_on="2027-01-04"),
                         {"start": "2026-12-08", "end": "2027-01-04"})

    def test_a_day_before_submission_still_gives_a_bar(self):
        self.assertEqual(span(submitted_on="2026-12-10", lands_on="2026-12-01"),
                         {"start": "2026-12-01", "end": "2026-12-10"})

    def test_a_draft_without_dates_has_no_bar(self):
        self.assertIsNone(span(state="Draft"))

    def test_the_gantt_covers_whole_weeks_around_every_bar_and_today(self):
        self.assertEqual(run("weeks([{start: '2026-12-02', end: '2026-12-09'}], '2026-12-24')"),
                         ["2026-11-30", "2026-12-07", "2026-12-14", "2026-12-21"])


if __name__ == "__main__":
    unittest.main()
