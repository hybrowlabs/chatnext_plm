# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The release job's screenshot list and Frappe Cloud call (#426)."""
import contextlib
import importlib.util
import io
import json
import pathlib
import sys
import unittest
import urllib.error

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV = {"FC_DEPLOY_URL": "https://cloud.example.com/api/method/deploy",
       "FC_API_KEY": "key-1", "FC_API_SECRET": "secret-1"}


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def script_with_siblings(name):
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        return script(name)
    finally:
        sys.path.remove(str(ROOT / "scripts"))


class TestDeploy(unittest.TestCase):
    def setUp(self):
        self.deploy, self.sent = script("deploy_frappe_cloud"), []

    def run_main(self, env, status=200):
        def send(request, timeout):
            self.sent.append(request)
            if status >= 300:
                raise urllib.error.HTTPError(request.full_url, status, "no", {}, None)
            return contextlib.nullcontext(type("Response", (), {"status": status})())
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            code = self.deploy.main(env, send)
        for secret in ("key-1", "secret-1"):
            self.assertNotIn(secret, printed.getvalue())
        return code

    def test_nothing_is_sent_without_an_address(self):
        self.assertEqual(self.run_main({}), 0)
        self.assertEqual(self.sent, [])

    def test_the_call_carries_the_key_team_and_body(self):
        env = dict(ENV, FC_TEAM="team-1", FC_DEPLOY_BODY='{"name": "bench-1"}')
        self.assertEqual(self.run_main(env), 0)
        request, = self.sent
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "token key-1:secret-1")
        self.assertEqual(request.get_header("X-press-team"), "team-1")
        self.assertEqual(json.loads(request.data), {"name": "bench-1"})

    def test_a_pilot_token_is_sent_as_a_bearer(self):
        env = {"FC_DEPLOY_URL": ENV["FC_DEPLOY_URL"], "PILOT_TOKEN": "pilot-1"}
        self.assertEqual(self.run_main(env), 0)
        request, = self.sent
        self.assertEqual(request.get_header("Authorization"), "Bearer pilot-1")

    def test_nothing_is_sent_while_the_source_repository_lags(self):
        env = dict(ENV, FC_SOURCE_REPO="https://example.com/r.git", GITHUB_SHA="abc")
        with contextlib.redirect_stderr(io.StringIO()):
            code = self.deploy.main(env, self.sent.append, lambda source, commit: False)
        self.assertEqual(code, 1)
        self.assertEqual(self.sent, [])

    def test_the_wait_ends_when_the_commit_arrives(self):
        answers = iter([False, True])
        wait = self.deploy.mirrored
        self.assertTrue(wait("source", "abc", lambda s, c: next(answers), lambda s: None))
        self.assertFalse(wait("source", "abc", lambda s, c: False, lambda s: None, 2))

    def test_a_refusal_fails_the_job(self):
        for status in (302, 401, 500):
            self.assertEqual(self.run_main(ENV, status), 1, status)

    def test_no_answer_fails_the_job_without_a_traceback(self):
        def send(request, timeout):
            raise urllib.error.URLError("timed out")
        with contextlib.redirect_stderr(io.StringIO()) as printed:
            self.assertEqual(self.deploy.main(ENV, send), 1)
        self.assertIn("was not reached", printed.getvalue())

    def test_the_key_is_never_sent_in_clear_or_with_a_bad_body(self):
        for env in (dict(ENV, FC_DEPLOY_URL="http://cloud.example.com"),
                    dict(ENV, FC_DEPLOY_BODY="[1]")):
            with self.assertRaises(ValueError):
                self.run_main(env)
        self.assertEqual(self.sent, [])


class TestScreenshots(unittest.TestCase):
    def test_every_readme_screenshot_is_retaken(self):
        source = (ROOT / "scripts" / "capture_screens.py").read_text()
        manifest = json.loads((ROOT / "docs" / "images" / "screens.json").read_text())
        for image in manifest["screenshots"]:
            self.assertIn('"%s": ' % pathlib.Path(image).name, source)

    def test_the_cad_picture_shows_the_box_the_setup_checks_in(self):
        capture = script_with_siblings("capture_screens")
        self.assertIn('SCREENSHOT_MODEL = "%s"' % capture.MODEL,
                      (ROOT / "chatnext_plm" / "bench_check.py").read_text())

    def test_only_the_desk_picture_is_taken_as_administrator(self):
        capture = script_with_siblings("capture_screens")
        self.assertEqual([image for image, shot in capture.SHOTS.items() if shot[0] == "Administrator"],
                         ["view-cad.png"])
        self.assertEqual(capture.SHOTS["persona-read-only.png"][0], capture.VIEWER)
        setup = (ROOT / "chatnext_plm" / "bench_check.py").read_text()
        self.assertIn('SCREENSHOT_USER = "%s"' % capture.VIEWER, setup)
        self.assertIn('SCREENSHOT_ENGINEER = "%s"' % capture.ENGINEER, setup)

    def test_the_pictured_records_are_in_the_demo_data(self):
        from chatnext_plm.demo.synthetic import build_dataset

        capture = script_with_siblings("capture_screens")
        demo = build_dataset()
        states = {r["name"]: r["state"] for r in demo["PLM Item Revision"]}
        self.assertEqual((states[capture.RELEASED], states[capture.DRAFT]), ("Released", "Draft"))
        change, = [c for c in demo["PLM ECO"] if c["title"] == capture.CHANGE]
        self.assertEqual(change["affected_items"][0]["item_revision_to"], capture.DRAFT)
