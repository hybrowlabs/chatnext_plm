# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The table, Gantt and calendar views of the change schedule."""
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
        self.assertEqual(span(submitted_on="2026-12-18 09:00:00", state="In Approval"),
                         {"start": "2026-12-18", "end": "2026-12-24"})

    def test_a_rejected_change_ends_at_its_decision(self):
        self.assertEqual(span(submitted_on="2026-12-10", state="Rejected",
                              decided_on="2026-12-12", effective_date="2027-01-04"),
                         {"start": "2026-12-10", "end": "2026-12-12"})

    def test_an_approved_change_ends_when_it_takes_effect(self):
        self.assertEqual(span(submitted_on="2026-12-08", state="Approved",
                              decided_on="2026-12-09", effective_date="2027-01-04"),
                         {"start": "2026-12-08", "end": "2027-01-04"})

    def test_an_effective_date_before_submission_still_gives_a_bar(self):
        self.assertEqual(span(submitted_on="2026-12-10", effective_date="2026-12-01"),
                         {"start": "2026-12-01", "end": "2026-12-10"})

    def test_a_draft_without_dates_has_no_bar(self):
        self.assertIsNone(span(state="Draft"))

    def test_the_calendar_leaves_out_an_open_change_without_a_date(self):
        open_change = {"submitted_on": "2026-12-18", "state": "In Approval"}
        self.assertIsNone(run("landsOn(%s)" % json.dumps(open_change)))
        self.assertEqual(run("landsOn(%s)" % json.dumps(dict(open_change, effective_date="2027-01-04"))),
                         "2027-01-04")

    def test_the_gantt_covers_whole_weeks_around_every_bar_and_today(self):
        self.assertEqual(run("weeks([{start: '2026-12-02', end: '2026-12-09'}], '2026-12-24')"),
                         ["2026-11-30", "2026-12-07", "2026-12-14", "2026-12-21"])

    def test_the_month_grid_starts_on_monday_and_fills_its_weeks(self):
        days = run("monthDays('2026-12')")
        self.assertEqual((days[0], days[-1], len(days)), ("2026-11-30", "2027-01-03", 35))

    def test_months_step_across_a_year(self):
        self.assertEqual(run("[addMonths('2026-12', 1), addMonths('2027-01', -1)]"),
                         ["2027-01", "2026-12"])


class TestComponent(unittest.TestCase):
    def test_offers_the_three_views(self):
        with open(os.path.join(COMPONENTS, "DateViews.vue")) as handle:
            source = handle.read()
        self.assertIn('const VIEWS = ["Table", "Gantt", "Calendar"]', source)


if __name__ == "__main__":
    unittest.main()
