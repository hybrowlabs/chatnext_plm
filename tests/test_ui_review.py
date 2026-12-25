# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""scripts/ui_review.py: advice from a vision model that can never fail the run (#572)."""
import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock
import urllib.error

from tests.test_release_steps import ROOT, script_with_siblings


class TestUiReview(unittest.TestCase):
    def setUp(self):
        self.review, self.sent = script_with_siblings("ui_review"), []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.shots = pathlib.Path(folder.name)
        for name in ("desktop-plm-review", "phone-as-manager", "desktop-plm-admin"):
            (self.shots / (name + ".png")).write_bytes(b"png")

    def run_main(self, env, error=None):
        def send(request, timeout):
            self.sent.append(request)
            if error:
                raise error
            body = {"choices": [{"message": {"content": "HIGH The table is cut off"}}]}
            return contextlib.nullcontext(io.BytesIO(json.dumps(body).encode()))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(self.review.main([str(self.shots)], env, send), 0)
        self.assertNotIn("key-1", printed.getvalue())
        return printed.getvalue()

    def test_nothing_is_sent_without_a_key(self):
        for env in ({}, {"UI_REVIEW_API_KEY": ""}):
            self.assertIn("not reviewed", self.run_main(env))
        self.assertEqual(self.sent, [])

    def test_each_picture_goes_with_its_mock_up(self):
        printed = self.run_main({"UI_REVIEW_API_KEY": "key-1"})
        self.assertEqual(len(self.sent), 2)  # the administrator's page has no mock-up
        self.assertIn("desktop-plm-review.png\nHIGH The table is cut off", printed)
        for request in self.sent:
            self.assertEqual(request.full_url, "https://router.hybrowlabs.com/v1/chat/completions")
            body = json.loads(request.data)
            self.assertEqual((body["model"], body["stream"]), ("vision", False))
            self.assertEqual([part["type"] for part in body["messages"][0]["content"]],
                             ["text", "image_url", "image_url"])

    def test_a_failing_model_api_stops_the_review_and_not_the_run(self):
        for error in (urllib.error.URLError("key-1"), TimeoutError(), ValueError("key-1"),
                      urllib.error.HTTPError("u", 401, "no", {}, None)):
            self.sent.clear()
            self.assertIn("The review stopped at", self.run_main({"UI_REVIEW_API_KEY": "key-1"}, error))
            self.assertEqual(len(self.sent), 1)

    def test_every_pair_names_a_mock_up_and_a_page_that_exist(self):
        pages = [json.loads(p.read_text())["route"].strip("/").split("/")[0]
                 for p in ROOT.glob("studio/*/studio_page/*/*.json")]
        shots = script_with_siblings("page_shots")
        shared = mock.Mock(**{"get.return_value.json.return_value": {"message": [{"name": "A"}]}})
        as_role = {name for who in script_with_siblings("layout_check").TABS
                   for name in shots.pages_of(who, shared, "http://x")}
        for name, mockup in self.review.PAIRS.items():
            self.assertIn(name.split("-", 1)[1], as_role if name.startswith("as-") else pages)
            for width in ("desktop", "phone"):
                self.assertTrue((ROOT / self.review.MOCKUPS / ("%s-%s.png" % (width, mockup))).exists())


if __name__ == "__main__":
    unittest.main()
