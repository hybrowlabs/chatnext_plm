# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The release job's model agent (#426), with the model faked."""
import contextlib
import importlib.util
import io
import json
import pathlib
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
ENV = {"MODEL_API_BASE": "https://models.example.com/v1", "MODEL_API_KEY": "key-1",
       "MODEL_API_NAME": "model-1"}


def load():
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec = importlib.util.spec_from_file_location("release_agent", SCRIPTS / "release_agent.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPTS))
    return module


class TestReleaseAgent(unittest.TestCase):
    def setUp(self):
        self.agent, self.sent = load(), []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.shots = self.root / "shots"
        self.shots.mkdir()
        (self.shots / "view.png").write_bytes(b"png")
        (self.root / "README.md").write_text("![A box in the viewer](docs/images/view.png)\n")
        self.agent.merged_titles = lambda root: ["Add a viewer (#7)"]

    def run_agent(self, *replies, env=ENV):
        replies = list(replies)

        def send(request, timeout):
            self.sent.append(request)
            body = {"choices": [{"message": {"content": replies.pop(0)}}]}
            return contextlib.nullcontext(io.BytesIO(json.dumps(body).encode()))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            code = self.agent.main([str(self.shots), "1.2.0"], env, send, self.root)
        self.assertNotIn("key-1", printed.getvalue())
        return code

    def test_it_reviews_each_picture_against_its_caption_then_writes_notes(self):
        self.assertEqual(self.run_agent("PASS", "- A viewer"), 0)
        first, second = (json.loads(r.data) for r in self.sent)
        text, image = first["messages"][0]["content"]
        self.assertIn("A box in the viewer", text["text"])
        self.assertTrue(image["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertIn("Add a viewer (#7)", second["messages"][0]["content"])
        self.assertEqual(self.sent[0].full_url, "https://models.example.com/v1/chat/completions")
        self.assertEqual(self.sent[0].get_header("Authorization"), "Bearer key-1")
        self.assertEqual((self.root / "docs/releases/v1.2.0.md").read_text(), "# 1.2.0\n\n- A viewer\n")

    def test_a_rejected_picture_stops_the_release(self):
        self.assertEqual(self.run_agent("FAIL blank page"), 1)
        self.assertFalse((self.root / "docs").exists())

    def test_nothing_is_sent_without_a_model(self):
        self.assertEqual(self.run_agent(env={}), 0)
        self.assertEqual(self.sent, [])

    def test_no_picture_to_review_is_a_failure(self):
        (self.shots / "view.png").unlink()
        self.assertEqual(self.run_agent(), 1)

    def test_a_key_is_not_sent_in_clear(self):
        with self.assertRaises(ValueError):
            self.run_agent("PASS", env=dict(ENV, MODEL_API_BASE="http://models.example.com"))
        self.assertEqual(self.sent, [])

    def test_a_busy_api_is_asked_again_and_other_errors_are_not(self):
        codes = [429, 429]

        def send(request, timeout):
            if codes:
                raise urllib.error.HTTPError(request.full_url, codes.pop(), "busy", {}, None)
            body = {"choices": [{"message": {"content": "PASS"}}]}
            return contextlib.nullcontext(io.BytesIO(json.dumps(body).encode()))
        with mock.patch.object(self.agent.time, "sleep") as sleep:
            self.assertEqual(self.agent.ask(ENV, "hello", send), "PASS")
            self.assertEqual(sleep.call_count, 2)
            codes.append(401)
            with self.assertRaises(urllib.error.HTTPError):
                self.agent.ask(ENV, "hello", send)
            self.assertEqual(sleep.call_count, 2)

    def test_titles_come_from_merge_commits_since_the_last_tag(self):
        agent = load()
        log = "Merge pull request 'Add a viewer' (#7) from feat/x into main\nfix: typo\n"
        with mock.patch.object(agent.release, "git", lambda *args, root: "" if args[0] == "tag" else log):
            self.assertEqual(agent.merged_titles(self.root), ["Add a viewer (#7)"])
