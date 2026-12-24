# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The layout rules pass on our pages and fail on a page that breaks them (#572)."""
import contextlib
import copy
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from chatnext_plm.logic import revision_diff
from tests.test_navigation import pages

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ui_rules  # noqa: E402


def git(*args):
    ran = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return ran.stdout if ran.returncode == 0 else ""


def block(name, props=None, children=(), **extra):
    return {"componentName": name, "componentProps": props or {}, "children": list(children), **extra}


def text(value, size="text-base", **extra):
    return block("TextBlock", {"text": value, "fontSize": size}, **extra)


def button(label, variant="outline", **extra):
    return block("Button", {"label": label, "variant": variant}, **extra)


def side_bar(*extra):
    return block("Sidebar", children=[*map(block, ui_rules.SIDE_BAR), *extra])


def page(*body, actions=(), bar=None, name="plm-test"):
    main = block("div", children=[block("header", children=[block("div", children=actions)]),
                                  block("div", children=body)])
    return {"page_name": name, "blocks": [block("div", children=[bar or side_bar(), main])]}


def broken(made):
    return [rule for rule, _what in ui_rules.check_page(made)]


class TestEachRule(unittest.TestCase):
    def test_a_plain_page_passes(self):
        self.assertEqual(broken(page(text("Parts", "text-lg"), actions=[button("New part", "solid")])), [])

    def test_a_bad_page_fails_its_rule(self):
        three = [button("One"), button("Two"), button("Three")]
        for rule, made in (
            ("back-button", page(button("Back"))),
            ("back-button", page(button("Back to all parts"))),
            ("back-button", page(block("Button", {"icon": "lucide-arrow-left"}))),
            ("hint", page(text("Say what has to change and why."))),
            ("hint", page(block("div", children=[text("Say what has to change and why.")]))),
            ("header-primary", page(actions=[button("Save", "solid"), button("Send", "solid")])),
            ("header-actions", page(actions=three)),
            ("side-bar", page(bar=block("div", children=[button("Parts", "ghost")]))),
            ("side-bar", page(bar=side_bar(button("Parts", "ghost")))),
            ("raw-date", page(text("Released {{ part.data?.released_on }}"))),
            ("repeated-heading", page(text("Parts", "text-xl"), text("Parts", "text-lg"))),
        ):
            with self.subTest(rule=rule, page=json.dumps(made["blocks"][0]["children"][1])[-160:]):
                self.assertEqual(broken(made), [rule])

    def test_a_page_the_rules_cannot_read_fails(self):
        made = page()
        made["blocks"][0]["children"][1]["children"].pop(0)
        self.assertEqual(broken(made), ["layout"])

    def test_what_is_allowed(self):
        for why, made in (
            ("a menu holds the other actions", page(actions=[
                button("One"), block("Popover", children=[button("Two"), button("Three")])])),
            ("a phone's own buttons", page(actions=[button("One"), button("Two"), block(
                "div", children=[button("Three")], baseStyles={"display": "none"})])),
            ("a message shown in one state", page(
                text("Could not load this part right now.", visibilityCondition="part.error"))),
            ("one of two states", page(
                text("Impact", "text-lg", visibilityCondition="a.data?.rows?.length"),
                text("Impact", "text-lg", visibilityCondition="a.data?.text && !a.data?.rows?.length"))),
            ("one of two values", page(actions=[
                button("Release", "solid", visibilityCondition="p.data?.state !== 'Released'"),
                button("Revise", "solid", visibilityCondition="p.data?.state === 'Released'")])),
            ("a title of its own on each row", page(
                text("{{ dataItem.title }}", "text-lg"), text("{{ dataItem.title }}", "text-lg"))),
        ):
            with self.subTest(why):
                self.assertEqual(broken(made), [])


class TestOurPages(unittest.TestCase):
    def test_a_defect_put_back_on_any_page_is_found(self):
        for key, made in pages().items():
            with self.subTest(page=key):
                made = copy.deepcopy(made)
                _header, body = ui_rules._header_and_body(made)
                body["children"].insert(0, text("Everything you need to know is here."))
                body["children"].append(button("Back"))
                self.assertLessEqual({"hint", "back-button"}, set(broken(made)))

    def test_actions_said_to_be_apart_are_apart(self):
        # Raise change needs a Draft part; see get_part() in api/engineer.py.
        self.assertFalse(revision_diff.can_start_new_revision("Draft", ["Draft"])[0])
        flows = json.loads((ROOT / "chatnext_plm" / "fixtures" / "workflow.json").read_text())
        steps, = [f["transitions"] for f in flows if f["document_type"] == "PLM ECR"]
        submit, approve = ({t["state"] for t in steps if t["action"] == action}
                           for action in ("Submit for Review", "Approve"))
        self.assertTrue(submit and approve)
        self.assertFalse(submit & approve)


class TestKnownFailures(unittest.TestCase):
    def run_on(self, made, known):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            (folder / "test").mkdir()
            (folder / "test" / "test.json").write_text(json.dumps(made))
            (folder / "known.json").write_text(json.dumps(known))
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = ui_rules.main(folder, folder / "known.json")
            return code, said.getvalue()

    def test_a_listed_failure_passes_and_a_new_one_does_not(self):
        known = {"back-button": ["plm-test: Back"]}
        self.assertEqual(self.run_on(page(button("Back")), known)[0], 0)
        code, said = self.run_on(page(button("Back"), button("Back to parts")), known)
        self.assertEqual(code, 1)
        self.assertIn("back-button: plm-test: Back to parts", said)

    def test_a_fixed_failure_must_leave_the_list(self):
        code, said = self.run_on(page(), {"back-button": ["plm-test: Back"]})
        self.assertEqual(code, 1)
        self.assertIn("delete it", said)

    def test_another_scripts_rules_are_left_alone(self):
        self.assertEqual(self.run_on(page(), {"overflow": ["plm-test at 390"]})[0], 0)

    def test_only_a_new_rule_may_add_to_the_list(self):
        grown = ui_rules.grown({"hint": ["a"]}, {"hint": ["a", "b"], "overflow": ["c"]})
        self.assertEqual(grown, [("hint", "b")])

    def test_this_change_does_not_grow_the_list(self):
        base = git("merge-base", "HEAD", "origin/%s" % (os.environ.get("GITHUB_BASE_REF") or "main")).strip()
        before = base and git("show", "%s:scripts/%s" % (base, ui_rules.KNOWN.name))
        if not before:
            self.skipTest("no earlier list to compare with")
        self.assertEqual(ui_rules.grown(json.loads(before), ui_rules.load_known()), [],
                         "fix the page instead of listing it")


if __name__ == "__main__":
    unittest.main()
