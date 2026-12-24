# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""scripts/bench_check.sh opens every page when the commit under test changes the UI (#515).

The script runs for real, with a stand-in ``bench`` and browser Python that only log calls.
"""
import os
import pathlib
import subprocess
import tempfile
import unittest

from tests.test_bench_check import SCRIPT

STUBS = {
    "bin/bench": """#!/bin/sh
echo "bench $*" >>"$LOG"
case "$*" in
    *"'Item'"*) echo 1 ;;
    *db.count*) echo 0 ;;
esac
""",
    "env/bin/pip": "#!/bin/sh\n",
    "env/bin/python": """#!/bin/sh
echo "python $*" >>"$LOG"
""",
}


class TestPagesAfterAUiChange(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bench = pathlib.Path(folder.name)
        self.app = self.bench / "apps" / "chatnext_plm"
        (self.bench / "apps" / "erpnext").mkdir(parents=True)
        for name, text in STUBS.items():
            self.write(self.bench / name, text).chmod(0o755)
        self.write(self.bench / "sites" / "assets" / "assets.json", "cad_3d.bundle.js cad_dxf.bundle.js")
        self.app.mkdir()
        self.git("init", "-q")
        self.base = self.commit("studio/page.json", "old")

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def git(self, *args):
        config = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
        return subprocess.run(["git", "-C", str(self.app), *config, *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, path, text):
        self.write(self.app / path, text)
        self.git("add", "-A")
        self.git("commit", "-qm", path)
        return self.git("rev-parse", "HEAD")

    def run_check(self, **variables):
        log = self.bench / "calls.log"
        env = {"PATH": "%s:%s" % (self.bench / "bin", os.environ["PATH"]), "LOG": str(log),
               "DB_ROOT_PASSWORD": "synthetic", **variables}
        done = subprocess.run(["sh", str(SCRIPT)], cwd=self.bench, env=env, check=True,
                              capture_output=True, text=True, timeout=60)
        return log.read_text(), done.stdout

    def test_a_changed_page_is_opened_without_asking_for_browser_checks(self):
        for path in ("studio/page.json", "chatnext_plm/public/js/view.js"):
            with self.subTest(path=path):
                base = self.git("rev-parse", "HEAD")
                self.commit(path, "new " + path)
                calls, output = self.run_check(UPGRADE_FROM=base)
                self.assertRegex(calls, r"serve --port 8899[^\n]*\n(.*\n)*?python \S*page_shots\.py")
                self.assertNotIn("viewer_check.py", calls)
                self.assertNotIn("flow_check.py", calls)
                self.assertIn("(UI changed: pages opened, other browser checks skipped)", output)

    def test_a_change_elsewhere_opens_no_browser(self):
        self.commit("chatnext_plm/logic/bom.py", "x = 1")
        calls, output = self.run_check(UPGRADE_FROM=self.base)
        self.assertNotIn("page_shots.py", calls)
        self.assertNotIn("serve --port", calls)
        self.assertIn("(browser check skipped)", output)

    def test_without_a_base_commit_nothing_is_known_to_have_changed(self):
        calls, _ = self.run_check()
        self.assertNotIn("page_shots.py", calls)

    def test_the_full_browser_check_also_opens_changed_pages(self):
        self.commit("studio/page.json", "new")
        calls, _ = self.run_check(UPGRADE_FROM=self.base, BROWSER_CHECKS="1")
        self.assertEqual(calls.count("page_shots.py"), 1)
        self.assertIn("viewer_check.py", calls)


if __name__ == "__main__":
    unittest.main()
