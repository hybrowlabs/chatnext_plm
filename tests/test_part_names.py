# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Parts of a 3D file are matched to BOM lines by name, and never by a near name (#591)."""
import json
import os
import shutil
import subprocess
import unittest

from chatnext_plm.logic import bom
from tests.test_studio_app import APP_DIR

NODE = shutil.which("node")
LINES = [{"component": "BOLT-M6", "names": ["BOLT-M6", "Flange bolt"]},
         {"component": "BOLT-M6:2", "names": ["BOLT-M6:2"]},
         {"component": "P-2-A", "names": ["P-2-A", "P-2", "Plate"]}]


def line_of(*names):
    with open(os.path.join(APP_DIR, "components", "part_names.js")) as handle:
        source = handle.read().replace("export ", "")
    script = "%s\nprocess.stdout.write(JSON.stringify(lineOf(%s, %s)))" % (
        source, json.dumps(LINES), json.dumps(names))
    found = json.loads(subprocess.check_output([NODE, "-e", script], text=True))
    return found and found["component"]


@unittest.skipUnless(NODE, "node is not installed")
class TestLineOf(unittest.TestCase):
    def test_code_part_number_and_title_match_in_any_case(self):
        for name, line in (("bolt-m6", "BOLT-M6"), ("Flange Bolt", "BOLT-M6"), ("P-2", "P-2-A")):
            self.assertEqual(line_of(name), line)

    def test_numbered_copies_match(self):
        for name in ("BOLT-M6:7", "BOLT-M6 <2>", "BOLT-M6.002", "BOLT-M6 (3)", "BOLT-M6#4"):
            self.assertEqual(line_of(name), "BOLT-M6", name)

    def test_the_full_name_wins_over_a_numbered_copy(self):
        self.assertEqual(line_of("BOLT-M6:2"), "BOLT-M6:2")

    def test_a_near_name_is_no_match(self):
        for name in ("BOLT-M6-2", "BOLT-M60", "Plate 2", "P-2-B", "Solid", ""):
            self.assertIsNone(line_of(name), name)

    def test_the_part_comes_before_the_assembly_around_it(self):
        self.assertEqual(line_of("Plate", "BOLT-M6"), "P-2-A")
        self.assertEqual(line_of("Solid", "BOLT-M6"), "BOLT-M6")


class TestCadNames(unittest.TestCase):
    def test_a_title_two_parts_share_is_left_out(self):
        rows = [{"component": c, "title": t} for c, t in
                (("P-A", "Plate"), ("Q-A", "plate"), ("R-A", "Rod"), ("R-B", "Rod"), ("X", None))]
        numbers = {"P-A": "P", "Q-A": "Q", "R-A": "R", "R-B": "R"}
        self.assertEqual(bom.cad_names(rows, numbers), {
            "P-A": ["P-A", "P"], "Q-A": ["Q-A", "Q"], "R-A": ["R-A", "R", "Rod"],
            "R-B": ["R-B", "R", "Rod"], "X": ["X"]})


if __name__ == "__main__":
    unittest.main()
