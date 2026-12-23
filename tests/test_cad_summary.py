# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The View CAD dialog lists what a file says as labelled rows."""
import json
import pathlib
import shutil
import subprocess
import unittest

FORM = (pathlib.Path(__file__).resolve().parents[1]
        / "chatnext_plm/chatnext_plm/doctype/plm_document/plm_document.js")

SCRIPT = """
global.__ = (s) => s;
global.frappe = { ui: { form: { on() {} } } };
eval(require("fs").readFileSync(process.argv[1], "utf8"));
console.log(JSON.stringify(cad_summary_rows(JSON.parse(process.argv[2]))));
"""

EMPTY = {"triangle_count": 0, "segment_count": 0, "bounding_box": None, "units": None,
         "parts": [], "assembly": [], "notes": []}


def rows(**summary):
    out = subprocess.run(["node", "-e", SCRIPT, str(FORM), json.dumps({**EMPTY, **summary})],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestCadSummaryRows(unittest.TestCase):
    def test_what_the_file_does_not_say_is_left_out(self):
        self.assertEqual(rows(format="GLB", triangle_count=12, units="m"),
                         [["Format", "GLB"], ["Triangles", "12"], ["Units", "m"]])

    def test_size_parts_structure_and_notes_are_readable(self):
        got = dict(rows(format="STEP", segment_count=4,
                        bounding_box={"size": [10, 2.5000000001, 0]},
                        parts=[{"id": "P1", "name": "Frame"}, {"id": "P2", "name": ""}],
                        assembly=[{"parent": "Frame", "child": "Pin", "qty": 2}],
                        source_name="frame.step", schema="AP214", notes=["One.", "Two."]))
        self.assertEqual(got["Lines"], "4")
        self.assertEqual(got["Size"], "10 × 2.5 × 0")
        self.assertEqual(got["Parts"], "Frame\nP2")
        self.assertEqual(got["Assembly"], "Frame → Pin × 2")
        self.assertEqual((got["Source file"], got["Schema"]), ("frame.step", "AP214"))
        self.assertEqual(got["Notes"], "One.\nTwo.")
        self.assertNotIn("Units", got)


if __name__ == "__main__":
    unittest.main()
