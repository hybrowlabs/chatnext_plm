# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import hashlib
import hmac
import json
import pathlib
import runpy
import sys
import types
import unittest

from chatnext_plm.logic import webhooks as logic
from tests.fake_frappe import FrappeTest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAYLOAD = {"doctype": "PLM ECO", "name": "ECO-1", "from_state": "Draft",
           "to_state": "In Approval", "user": "a@example.com"}


class TestLogic(unittest.TestCase):
    def test_events_are_named_and_filtered(self):
        self.assertEqual(logic.event_name("PLM ECO", "In Approval"), "eco.in_approval")
        self.assertTrue(logic.wants("", "bom.released"))
        self.assertTrue(logic.wants("eco.*\nbom.released", "bom.released"))
        self.assertFalse(logic.wants("eco.*", "bom.released"))

    def test_only_https_without_credentials_is_allowed(self):
        self.assertTrue(logic.is_allowed_url("https://hooks.example.com/x"))
        for url in ("http://example.com", "https://u:p@example.com", "file:///etc/passwd", "https://", ""):
            self.assertFalse(logic.is_allowed_url(url), url)

    def test_the_body_names_the_event_and_is_signed(self):
        data = logic.body(PAYLOAD)
        self.assertEqual(json.loads(data)["event"], "eco.in_approval")
        self.assertEqual(logic.signature("s", data),
                         "sha256=" + hmac.new(b"s", data, hashlib.sha256).hexdigest())


class TestDelivery(FrappeTest):
    def setUp(self):
        super().setUp()
        self.posts, self.errors, self.status = [], [], 200
        requests = types.ModuleType("requests")
        requests.RequestException = type("RequestException", (Exception,), {})

        def post(url, **kwargs):
            self.posts.append((url, kwargs))
            return types.SimpleNamespace(status_code=self.status)

        requests.post = post
        saved = sys.modules.get("requests")
        sys.modules["requests"] = requests
        self.addCleanup(lambda: sys.modules.update(requests=saved) if saved else sys.modules.pop("requests", None))
        self.rows = []
        self.frappe.get_single = lambda doctype: {"webhooks": self.rows}
        self.frappe.log_error = lambda **kwargs: self.errors.append(kwargs["message"])
        self.api = self.load("webhooks")

    def row(self, url="https://hooks.example.com/t0ken", events="", enabled=1, secret="s", readable=True):
        def get_password(fieldname, raise_exception=True):
            """As in Frappe: a missing or unreadable secret raises, or is None when asked not to."""
            if secret and readable:
                return secret
            if raise_exception:
                self.frappe.throw("Encryption key is invalid!")
            return None

        self.rows.append(types.SimpleNamespace(
            url=url, events=events, enabled=enabled, secret="*" * len(secret or ""),
            get_password=get_password))

    def test_posts_signed_to_the_endpoints_that_want_the_event(self):
        self.row()
        self.row(events="bom.*")
        self.row(enabled=0)
        self.api.deliver(PAYLOAD)
        (url, sent), = self.posts
        self.assertEqual(sent["headers"]["X-PLM-Signature"], logic.signature("s", sent["data"]))
        self.assertFalse(sent["allow_redirects"])
        self.assertEqual(self.errors, [])

    def test_an_address_that_is_not_allowed_gets_nothing(self):
        """The form refuses it, but a row can also be written past the form."""
        self.row(url="http://hooks.example.com/t0ken")
        self.api.deliver(PAYLOAD)
        self.assertEqual((self.posts, self.errors), ([], []))

    def test_every_redirect_is_a_failure(self):
        self.status = 300
        self.row()
        self.api.deliver(PAYLOAD)
        self.assertEqual(self.errors, ["eco.in_approval to hooks.example.com: HTTP 300"])

    def test_an_endpoint_that_cannot_be_reached_is_logged_and_the_rest_still_go(self):
        requests = sys.modules["requests"]
        answer = requests.post

        def post(url, **kwargs):
            if "down" in url:
                raise requests.RequestException("https://down.example.com/t0ken refused")
            return answer(url, **kwargs)

        requests.post = post
        self.row(url="https://down.example.com/t0ken")
        self.row()
        self.api.deliver(PAYLOAD)
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(self.errors, ["eco.in_approval to down.example.com: RequestException"])

    def test_a_failure_is_logged_without_the_path_and_the_rest_still_go(self):
        self.status = 302
        self.row()
        self.row(secret=None)
        self.api.deliver(PAYLOAD)
        self.assertEqual(len(self.posts), 2)
        self.assertEqual(self.errors, ["eco.in_approval to hooks.example.com: HTTP 302"] * 2)

    def test_an_endpoint_without_a_secret_gets_the_event_unsigned(self):
        self.row(secret=None)
        self.api.deliver(PAYLOAD)
        ((_url, sent),) = self.posts
        self.assertNotIn("X-PLM-Signature", sent["headers"])
        self.assertEqual(self.errors, [])

    def test_an_unreadable_secret_is_logged_not_sent_unsigned(self):
        self.row(url="https://first.example.com/t0ken", readable=False)
        self.row()
        self.api.deliver(PAYLOAD)
        self.assertEqual([url for url, _sent in self.posts], ["https://hooks.example.com/t0ken"])
        (message,) = self.errors
        self.assertIn("eco.in_approval to first.example.com: the signing secret cannot be read", message)
        self.assertNotIn("t0ken", message)


class TestOpenAPI(unittest.TestCase):
    def test_the_file_lists_only_methods_that_exist(self):
        # A method added since the last build is allowed, so that two open PRs cannot
        # break main together.
        script = runpy.run_path(str(ROOT / "scripts/build_openapi.py"))
        written = json.loads((ROOT / "docs/openapi.json").read_text())["paths"]
        self.assertTrue(written)
        self.assertLessEqual(set(written), set(script["build"]()["paths"]),
                             "run scripts/build_openapi.py")


if __name__ == "__main__":
    unittest.main()
