# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import quality_gate  # noqa: E402


def rules(source):
    return [rule for _line, rule in quality_gate.check_source(source)]


class TestQualityGate(unittest.TestCase):
    def test_each_pitfall_is_found(self):
        for source, rule in (
            ("frappe.db.commit()", "commit"),
            ("frappe.db.rollback()", "commit"),
            ('frappe.db.sql("select %s" % name)', "sql"),
            ("frappe.db.sql(query)", "sql"),
            ("@frappe.whitelist(allow_guest=True)\ndef f(): pass", "guest"),
            ("eval(text)", "eval"),
            ('frappe.throw("No")', "untranslated"),
            ('frappe.msgprint(f"No {x}")', "untranslated"),
            ('_(f"No {x}")', "fstring-translation"),
            ('frappe.throw("Role " + role)', "untranslated"),
            ('frappe.throw("Roles: " + ", ".join(roles))', "untranslated"),
            ('frappe.throw("Row {0}".format(i))', "untranslated"),
            ('frappe.throw("Row %s" % i)', "untranslated"),
        ):
            with self.subTest(source=source):
                self.assertEqual(rules(source), [rule])

    def test_the_safe_forms_pass(self):
        self.assertEqual(rules(
            'frappe.throw(_("No {0}").format(x))\nfrappe.throw("<br>".join(found))\n'
            'frappe.db.sql("select 1 where a=%s", a)\n@frappe.whitelist()\ndef f(): pass'), [])

    def test_a_line_that_gives_its_reason_is_allowed(self):
        self.assertEqual(rules("frappe.db.commit()  # gate: ok - a background job"), [])
        self.assertEqual(rules("frappe.db.commit()  # gate: ok"), ["commit"])

    def test_only_bench_and_demo_scripts_may_commit_without_a_reason(self):
        allowed = quality_gate.command_line_only
        self.assertTrue(allowed(pathlib.Path("bench_flows.py")))
        self.assertTrue(allowed(pathlib.Path("demo/synthetic.py")))
        self.assertFalse(allowed(pathlib.Path("sync_jobs.py")))

    def test_the_app_passes(self):
        self.assertEqual(quality_gate.main(), 0)


if __name__ == "__main__":
    unittest.main()
