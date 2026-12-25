# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The spreadsheet import: who may use it, its limits, and nothing written after a mistake."""
import base64
import importlib
import io
import json
import pathlib
import re
import shutil
import subprocess
import sys
import types
import unittest
import zipfile
from unittest import mock

from chatnext_plm.logic import part_import as rules
from tests.fake_frappe import FrappeTest

PARTS = [("Part number", "Title", "Item group", "UOM"), ("P", "Pump", "Products", "Nos"),
         ("Q", "Seal <b>", "Products", "Nos")]
LINES = [("Parent part number", "Component part number", "Quantity"), ("P", "Q", 2)]
SCRIPT = (pathlib.Path(__file__).resolve().parents[1]
          / "chatnext_plm/chatnext_plm/doctype/plm_settings/plm_settings.js")


def sheet(title, rows):
    return types.SimpleNamespace(
        title=title, reset_dimensions=lambda: None,
        iter_rows=lambda max_row, max_col, values_only: iter(rows[:max_row]))


class TestImport(FrappeTest):
    def setUp(self):
        super().setUp()
        fake = self.frappe
        fake.roles = ["PLM Manager"]
        fake.tables = {"Item Group": [{"name": "Products"}],
                       "UOM": [{"name": "Nos", "enabled": 1, "must_be_whole_number": 1}]}
        fake.NameError = type("NameError", (Exception,), {})
        fake.db.DataError = type("DataError", (Exception,), {})
        fake.db.savepoint = lambda name: None
        self.rolled_back = []
        fake.db.rollback = lambda save_point: self.rolled_back.append(save_point)
        fake.local = types.SimpleNamespace(message_log=[])
        fake.get_message_log = lambda: []
        fake.utils.escape_html = lambda text: text.replace("<", "&lt;")
        fake.utils.strip_html = lambda text: text
        self.inserted, self.refuse, self.flagged = [], None, []

        def get_doc(values):
            def insert():
                if self.refuse in values.values():
                    raise fake.ValidationError("No")
                self.inserted.append(values)
                self.flagged.append(fake.flags.get("plm_importing"))
            return types.SimpleNamespace(insert=insert)
        fake.get_doc = get_doc
        sys.modules.pop("chatnext_plm.integration.spreadsheet", None)
        self.api = importlib.import_module("chatnext_plm.integration.spreadsheet")
        self.sheets = [sheet("Parts", PARTS), sheet("bom lines", LINES), sheet("Notes", [])]
        self.reading = mock.patch.object(
            self.api, "_open", lambda content: types.SimpleNamespace(worksheets=self.sheets))
        self.reading.start()
        self.addCleanup(self.reading.stop)

    def tearDown(self):
        sys.modules.pop("chatnext_plm.integration.spreadsheet", None)
        super().tearDown()

    def test_only_managers_and_administrators(self):
        self.frappe.roles = ["PLM Engineer"]
        for call in (self.api.download_template, lambda: self.api.import_workbook("")):
            self.assertRaises(self.frappe.PermissionError, call)

    def test_a_preview_writes_nothing(self):
        result = self.api.import_workbook("")
        self.assertEqual((result["parts"], result["boms"], result["bom_lines"], result["imported"]), (2, 1, 1, 0))
        self.assertEqual((self.inserted, result["ignored"]), ([], ["Sheet Notes"]))

    def test_the_import_creates_parts_before_boms_and_no_state(self):
        self.assertEqual(self.api.import_workbook("", dry_run="0")["imported"], 1)
        self.assertEqual([d["doctype"] for d in self.inserted], ["PLM Item Revision"] * 2 + ["PLM BOM"])
        self.assertFalse([d for d in self.inserted if "state" in d])
        self.assertEqual(self.inserted[2]["lines"][0]["component"], "Q-A")

    def test_webhooks_are_held_back_during_the_import_only(self):
        self.api.import_workbook("", dry_run=0)
        self.assertEqual((self.flagged, self.frappe.flags["plm_importing"]), ([True] * 3, False))

    def test_a_mistake_stops_the_whole_file(self):
        self.sheets[0] = sheet("Parts", PARTS + [("R", "", "Products", "Nos")])
        result = self.api.import_workbook("", dry_run=0)
        self.assertEqual((self.inserted, result["imported"], result["errors"][0]["row"]), ([], 0, 4))
        self.assertIn("Parts,4,Title", result["errors_csv"])

    def test_a_record_refused_by_plm_undoes_the_others_and_names_its_row(self):
        self.refuse = "Q"
        result = self.api.import_workbook("", dry_run=0)
        self.assertEqual((self.rolled_back, result["imported"]), (["plm_spreadsheet"], 0))
        self.assertEqual((result["errors"][0]["row"], result["errors"][0]["message"]), (3, "No"))

    def test_row_limits(self):
        with mock.patch.object(rules, "MAX_PARTS", 1):
            self.assertRaises(self.frappe.ValidationError, self.api.import_workbook, "")

    def test_files_that_are_not_a_workbook_or_too_large(self):
        self.reading.stop()
        self.addCleanup(self.reading.start)
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            archive.writestr("x", "1")
        with mock.patch.dict(sys.modules, {"openpyxl": mock.MagicMock()}), \
                mock.patch.object(self.api, "MAX_UNPACKED", 0):
            for content in ("A" * (rules.MAX_BYTES * 4 // 3 + 5), "%%%", base64.b64encode(b"text").decode(),
                            base64.b64encode(packed.getvalue()).decode()):
                self.assertRaises(self.frappe.ValidationError, self.api._open, content)


HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { result, confirm = true, size = 10 } = JSON.parse(scenario);
const out = { calls: [], messages: [], html: "" };
let handlers, action;
global.__ = (text, args = []) => args.reduce((t, a, i) => t.replace(`{${i}}`, a), text);
global.FileReader = class { readAsDataURL() { this.result = "data:;base64,QUJD"; this.onload(); } };
global.frappe = {
  ui: {
    form: { on: (doctype, h) => { handlers = h; } },
    Dialog: class {
      constructor(options) {
        out.html = options.fields[0].options;
        this.options = options;
        this.$wrapper = { find: () => [{ files: [{ size }] }] };
      }
      show() { this.options.primary_action(); }
      hide() {}
    },
  },
  user: { has_role: () => true },
  utils: { escape_html: (s) => s.replace(/</g, "&lt;") },
  call: ({ args, callback }) => {
    out.calls.push(args);
    callback({ message: { ...result, imported: args.dry_run ? 0 : 1 } });
  },
  confirm: (message, yes) => { out.messages.push(message); if (confirm) yes(); },
  msgprint: (m) => out.messages.push(m.message ? `${m.title}: ${m.message}` : m),
};
require(script);
handlers.refresh({ add_custom_button: (label, fn) => { if (label === "Import from Spreadsheet") action = fn; } });
action();
console.log(JSON.stringify(out));
"""
READY = {"parts": 2, "boms": 1, "bom_lines": 1, "skipped": [], "ignored": [], "errors": []}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestImportButton(unittest.TestCase):
    def run_form(self, result=READY, **scenario):
        out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT), json.dumps(dict(scenario, result=result))],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_it_previews_and_imports_only_after_a_yes(self):
        self.assertEqual([c["dry_run"] for c in self.run_form()["calls"]], [1, 0])
        self.assertEqual([c["dry_run"] for c in self.run_form(confirm=False)["calls"]], [1])

    def test_problems_are_escaped_and_not_imported(self):
        error = {"sheet": "Parts", "row": 3, "column": "Title", "message": "<b>"}
        out = self.run_form(dict(READY, errors=[error]))
        self.assertEqual(len(out["calls"]), 1)
        self.assertIn("Parts, row 3, Title: &lt;b>", out["messages"][0])

    def test_nothing_new_and_too_large(self):
        self.assertIn("Nothing new", self.run_form(dict(READY, parts=0, boms=0))["messages"][0])
        self.assertEqual(self.run_form(size=3 * 1024 * 1024)["calls"], [])

    def test_the_stated_limits_are_those_of_the_server(self):
        limits = [int(n) for n in re.search(r"IMPORT_LIMITS = \{ parts: (\d+), lines: (\d+), mb: (\d+) \}",
                                            SCRIPT.read_text()).groups()]
        self.assertEqual(limits, [rules.MAX_PARTS, rules.MAX_LINES, rules.MAX_BYTES // 1024 // 1024])
