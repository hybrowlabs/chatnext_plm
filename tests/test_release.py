# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import contextlib
import io
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import release  # noqa: E402


class TestVersion(unittest.TestCase):
    def test_bump_follows_the_kind_of_change(self):
        for version, log, expected in (
            ("1.2.3", "fix: a thing", "1.2.4"),
            ("1.2.3", "feat(bom): a thing", "1.3.0"),
            ("1.2.3", "Add the review page", "1.3.0"),
            ("1.2.3", "Merge pull request 'X' (#1) from feat/x into main", "1.3.0"),
            ("1.2.3", "feat!: drop a field", "2.0.0"),
            ("0.2.3", "BREAKING CHANGE: drop a field", "0.3.0"),
        ):
            with self.subTest(log=log):
                self.assertEqual(release.bump(version, log), expected)

    def test_each_pull_request_counts_once_also_inside_a_batch(self):
        log = ("Merge pull request 'A' (#1) from a into main\n"
               "Merge #2 into the batch\nMerge #2 (new head) into the batch\n"
               "Merge main into a\n")
        self.assertEqual(release.merged_count(log), 2)


class TestPlan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        (self.root / "chatnext_plm").mkdir()
        (self.root / release.VERSION_FILE).write_text('__version__ = "0.1.0"\n')
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
                       cwd=self.root, check=True, capture_output=True)

    def merge(self, number):
        self.git("commit", "-q", "--allow-empty", "-m",
                 "Merge pull request 'Fix' (#%d) from fix/x into main" % number)

    def test_due_counts_from_the_last_release_tag(self):
        self.merge(1)
        self.merge(2)
        self.assertEqual(release.plan(2, self.root), {"due": True, "count": 2, "version": "0.1.1"})
        self.git("tag", "v0.4.0")
        self.merge(3)
        self.assertEqual(release.plan(2, self.root), {"due": False, "count": 1, "version": "0.4.1"})

    def due_after_each_merge(self, numbers, every=5):
        due = []
        for number in numbers:
            self.merge(number)
            if release.plan(every, self.root)["due"]:
                due.append(number)
        return due

    def test_without_a_release_the_next_two_merges_try_again(self):
        self.assertEqual(self.due_after_each_merge(range(1, 14)), [5, 6, 7, 10, 11, 12])

    def test_no_second_try_after_a_release(self):
        self.assertEqual(self.due_after_each_merge(range(1, 6)), [5])
        self.git("tag", "v0.2.0")
        self.assertEqual(self.due_after_each_merge(range(6, 10)), [])

    def test_a_push_that_merges_nothing_is_no_new_try(self):
        self.due_after_each_merge(range(1, 7))
        self.git("commit", "-q", "--allow-empty", "-m", "Fix a typo")
        self.assertFalse(release.plan(5, self.root)["due"])

    def test_a_batch_that_jumps_past_the_multiple_is_due(self):
        self.due_after_each_merge(range(1, 5))
        self.git("commit", "-q", "--allow-empty", "-m",
                 "\n".join("Merge #%d into the batch" % n for n in range(5, 10)))
        self.assertEqual(release.plan(5, self.root)["count"], 9)
        self.assertTrue(release.plan(5, self.root)["due"])

    def test_a_release_tagged_off_main_still_resets_the_count(self):
        self.merge(1)
        self.git("checkout", "-q", "-b", "Release.0.2.0")
        self.git("commit", "-q", "--allow-empty", "-m", "Fix, cherry-picked")
        self.git("tag", "v0.2.0")
        self.git("checkout", "-q", "-")
        self.merge(2)
        self.assertEqual(release.plan(2, self.root), {"due": False, "count": 1, "version": "0.2.1"})

    def test_a_release_branch_names_the_version(self):
        self.merge(1)
        with contextlib.redirect_stdout(io.StringIO()):
            release.main(["--write", "--version", "1.0.0"], self.root)
        self.assertEqual((self.root / release.VERSION_FILE).read_text(), '__version__ = "1.0.0"\n')
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            release.main(["--version", "1.0"], self.root)

    def test_a_release_branch_stays_open_until_its_tag(self):
        self.merge(1)
        self.assertIsNone(release.open_branch(self.root))
        self.git("update-ref", "refs/remotes/origin/Release.0.2.0", "HEAD")
        self.assertEqual(release.open_branch(self.root), "Release.0.2.0")
        self.git("tag", "v0.2.0")
        self.assertIsNone(release.open_branch(self.root))

    def test_write_sets_the_version(self):
        release.write_version("0.2.0", self.root)
        self.assertEqual((self.root / release.VERSION_FILE).read_text(), '__version__ = "0.2.0"\n')


if __name__ == "__main__":
    unittest.main()
