# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""scripts/bench_check.sh opens every page with the browser checks, so every release does (#518).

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


class TestPagesWithBrowserChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bench = pathlib.Path(folder.name)
        for app in ("erpnext", "chatnext_plm"):
            (self.bench / "apps" / app).mkdir(parents=True)
        for name, text in STUBS.items():
            self.write(self.bench / name, text).chmod(0o755)
        self.write(self.bench / "sites" / "assets" / "assets.json", "cad_3d.bundle.js cad_dxf.bundle.js")
        app = self.bench / "apps" / "chatnext_plm"
        config = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
        for args in (["init", "-q"], ["commit", "-qm", "start", "--allow-empty"]):
            subprocess.run(["git", "-C", str(app), *config, *args], check=True)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def run_check(self, **variables):
        log = self.bench / "calls.log"
        env = {"PATH": "%s:%s" % (self.bench / "bin", os.environ["PATH"]), "LOG": str(log),
               "DB_ROOT_PASSWORD": "synthetic", **variables}
        subprocess.run(["sh", str(SCRIPT)], cwd=self.bench, env=env, check=True,
                       capture_output=True, timeout=60)
        return log.read_text()

    def test_the_browser_checks_open_every_page(self):
        calls = self.run_check(BROWSER_CHECKS="1")
        # The server runs in the background, so its line can come after the browser's.
        self.assertIn("serve --port 8899", calls)
        self.assertRegex(calls, r"python \S*page_shots\.py")

    def test_without_browser_checks_no_browser_is_started(self):
        calls = self.run_check()
        self.assertNotIn("page_shots.py", calls)
        self.assertNotIn("serve --port", calls)


if __name__ == "__main__":
    unittest.main()
