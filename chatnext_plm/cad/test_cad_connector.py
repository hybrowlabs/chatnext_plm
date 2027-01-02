# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Runs on a site: bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_connector"""

import base64
import hashlib
import json
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.test_api import get_test_client, make_request
from frappe.utils import set_request

from chatnext_plm.cad.api import connector
from chatnext_plm.cad.logic.addin import CALLBACKS, CLIENT_ID
from chatnext_plm.cad.test_cad_permissions import user_with

DOCUMENT, REVISION, FILE, LOCK = "PLM Document", "PLM Item Revision", "PLM CAD File", "PLM CAD Checkout"
HERE = {"computer": "PC-1", "folder": "C:\\Work"}
API = "/api/method/chatnext_plm.cad.api.connector."
OAUTH = "/api/method/frappe.integrations.oauth2."


def part(name, **changed):
    return {"file_name": name, "configurations": [{"configuration": "Default"}], **changed}


def allow_new_parts():
    group = frappe.get_all("Item Group", {"is_group": 0}, pluck="name", limit=1)
    if not group:
        group = [frappe.get_doc({"doctype": "Item Group", "item_group_name": "CAD Parts"}).insert().name]
    if not frappe.db.exists("UOM", "Nos"):
        frappe.get_doc({"doctype": "UOM", "uom_name": "Nos"}).insert()
    settings = frappe.get_single("PLM CAD Settings")
    settings.default_item_group, settings.default_unit = group[0], "Nos"
    settings.enabled = 1
    settings.save()


def submitted_change(revision, title):
    """A change that waits to release this part. Return its name; the user is Administrator afterwards."""
    frappe.set_user("Administrator")
    kind = frappe.get_doc({"doctype": "PLM ECO Type", "type_name": title,
                           "approver_roles": [{"role": "PLM Approver"}]}).insert().name
    change = frappe.get_doc({
        "doctype": "PLM ECO", "title": title, "eco_type": kind, "reason": "Test",
        "affected_items": [{"item_revision_to": revision, "change_description": "New"}]}).insert()
    frappe.db.set_value("PLM ECO", change.name, "state", "Submitted")
    return change.name


def check_in(answer, content):
    """One new version, the way the browser makes it."""
    file = frappe.get_doc({"doctype": "File", "file_name": frappe.generate_hash() + ".txt", "is_private": 1,
                           "attached_to_doctype": DOCUMENT, "attached_to_name": answer["document"],
                           "content": content}).insert()
    return frappe.get_doc(DOCUMENT, answer["document"]).check_in(file.file_url, "New version")


class TestConnector(IntegrationTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        allow_new_parts()
        cls.mia, cls.asha = user_with("PLM Engineer", "mia"), user_with("PLM Engineer", "asha")
        cls.manager = user_with("PLM Manager", "boss")

    def setUp(self):
        self.prefix = frappe.generate_hash(length=6)
        frappe.set_user(self.mia)

    def tearDown(self):
        frappe.set_user("Administrator")

    def name(self, text):
        return f"{self.prefix}-{text}"

    def add(self, *files):
        return connector.register_files(list(files), **HERE)["files"]

    def status(self, *names, stamp=None):
        return connector.get_status([{"file_name": name} for name in names], stamp)

    def test_new_files_get_parts_documents_and_locks(self):
        drawing, frame = self.add(
            {"file_name": self.name("Frame.slddrw"), "models": [self.name("Frame.sldasm")]},
            part(self.name("Frame.sldasm"), title="Frame & base", configurations=[
                {"configuration": "Default", "is_default": 1}, {"configuration": "Bent"},
                {"configuration": "Long", "own_part": 1}]))
        rows = {row["configuration"]: row for row in frame["configurations"]}
        self.assertEqual(rows["Default"]["item_revision"], rows["Bent"]["item_revision"])
        self.assertNotEqual(rows["Default"]["part_number"], rows["Long"]["part_number"])
        self.assertEqual(rows["Default"]["revision"], "A")
        revision = frappe.get_doc(REVISION, rows["Default"]["item_revision"])
        self.assertEqual((revision.state, revision.title, revision.owner),
                         ("Draft", "Frame & base", self.mia))
        self.assertEqual([(row.document, row.usage) for row in revision.documents],
                         [(frame["document"], "Primary"), (drawing["document"], "Reference")])
        self.assertEqual(frappe.get_all(LOCK, {"document": ["in", [frame["document"], drawing["document"]]]},
                                        ["user", "computer", "folder"], distinct=True),
                         [{"user": self.mia, **HERE}])

    def test_a_repeated_registration_makes_nothing_new(self):
        files = [part(self.name("A.sldprt"))]
        first = connector.register_files(files, **HERE)
        counts = [frappe.db.count(doctype) for doctype in (DOCUMENT, REVISION, FILE, LOCK)]
        self.assertEqual(connector.register_files(files, **HERE), first)
        self.assertEqual([frappe.db.count(doctype) for doctype in (DOCUMENT, REVISION, FILE, LOCK)], counts)

    def test_only_the_holder_can_save_a_version(self):
        (answer,) = self.add(part(self.name("A.sldprt")))
        frappe.set_user(self.asha)
        with self.assertRaises(frappe.ValidationError):
            check_in(answer, "from Asha")
        frappe.set_user(self.mia)
        self.assertEqual(check_in(answer, "from Mia"), 1)
        # The check-in ended the lock, so its place is gone too.
        self.assertFalse(frappe.db.exists(LOCK, {"document": answer["document"]}))

    def test_the_lock_of_another_names_the_person_and_computer(self):
        (answer,) = self.add(part(self.name("A.sldprt")))
        frappe.set_user(self.asha)
        frappe.clear_messages()
        (result,) = connector.check_out([answer["cad_file"]], "PC-2", "C:\\Work")
        self.assertFalse(result["ok"])
        self.assertIn("is checked out by PLM Engineer on PC-1.", result["message"])
        self.assertEqual(frappe.get_message_log(), [])
        lock = self.status(answer["file_name"])["files"][0]["lock"]
        self.assertEqual((lock["user"], lock["mine"], lock["computer"], lock["folder"]),
                         (self.mia, False, "PC-1", "C:\\Work"))

    def test_one_refusal_leaves_the_other_files_checked_out(self):
        first, second = self.add(part(self.name("A.sldprt")), part(self.name("B.sldprt")))
        names = [first["cad_file"], second["cad_file"]]
        self.assertTrue(all(row["ok"] for row in connector.undo_check_out(names)))
        frappe.set_user(self.asha)
        connector.check_out(names[:1], **HERE)
        frappe.set_user(self.mia)
        self.assertEqual([row["ok"] for row in connector.check_out(names, **HERE)], [False, True])
        self.assertEqual(frappe.db.get_value(DOCUMENT, second["document"], "checked_out_by"), self.mia)

    def test_a_released_file_cannot_be_checked_out(self):
        (answer,) = self.add(part(self.name("A.sldprt")))
        check_in(answer, "one")
        frappe.set_user(self.manager)
        frappe.get_doc(DOCUMENT, answer["document"]).release()
        frappe.set_user(self.mia)
        (result,) = connector.check_out([answer["cad_file"]], **HERE)
        self.assertIn("Revise it first", result["message"])

    def test_a_manager_ends_a_lock_and_an_engineer_does_not(self):
        (answer,) = self.add(part(self.name("A.sldprt")))
        frappe.set_user(self.asha)
        self.assertFalse(connector.undo_check_out([answer["cad_file"]])[0]["ok"])
        frappe.set_user(self.manager)
        self.assertTrue(connector.undo_check_out([answer["cad_file"]])[0]["ok"])
        self.assertFalse(frappe.db.exists(LOCK, {"document": answer["document"]}))

    def test_a_lock_from_the_browser_gets_its_place(self):
        (answer,) = self.add(part(self.name("A.sldprt")))
        connector.undo_check_out([answer["cad_file"]])
        frappe.get_doc(DOCUMENT, answer["document"]).check_out()
        self.assertIsNone(self.status(answer["file_name"])["files"][0]["lock"]["computer"])
        self.assertTrue(connector.check_out([answer["cad_file"]], **HERE)[0]["ok"])
        self.assertEqual(self.status(answer["file_name"])["files"][0]["lock"]["computer"], "PC-1")

    def test_status_matches_content_and_sends_rows_only_after_a_change(self):
        (answer,) = self.add(part(self.name("A.sldprt")))
        check_in(answer, "one")
        connector.check_out([answer["cad_file"]], **HERE)
        check_in(answer, "two")
        sent = [{"file_name": answer["file_name"].upper(), "sha256": hashlib.sha256(b"one").hexdigest()}]
        first = connector.get_status(sent)
        row = first["files"][0]
        self.assertEqual((row["version"], row["local_version"], row["state"], row["lock"]),
                         (2, 1, "Draft", None))
        self.assertEqual(row["sha256"], hashlib.sha256(b"two").hexdigest())
        self.assertEqual(connector.get_status(sent, first["stamp"]),
                         {"stamp": first["stamp"], "changed": False, "files": []})
        connector.check_out([answer["cad_file"]], **HERE)
        self.assertEqual(len(connector.get_status(sent, first["stamp"])["files"]), 1)

    def test_a_drawing_is_out_of_date_after_its_model_moved_on(self):
        plate, drawing = self.add(part(self.name("A.sldprt")), {
            "file_name": self.name("A.slddrw"), "models": [self.name("A.sldprt")]})
        check_in(plate, "one")
        check_in(drawing, "drawing")
        link = frappe.get_doc({
            "doctype": "PLM CAD Reference", "parent_file": drawing["cad_file"], "kind": "Drawing Model",
            "parent_document": drawing["document"], "parent_version": 1, "child_file": plate["cad_file"],
            "child_document": plate["document"], "child_version": 1})
        link.insert(ignore_permissions=True)  # the check-in writes these
        self.assertFalse(self.status(drawing["file_name"])["files"][0]["outdated"])
        connector.check_out([plate["cad_file"]], **HERE)
        check_in(plate, "two")
        self.assertTrue(self.status(drawing["file_name"])["files"][0]["outdated"])

    def test_a_user_permission_hides_a_file_from_status_and_check_out(self):
        first, second = self.add(part(self.name("A.sldprt")), part(self.name("B.sldprt")))
        frappe.set_user("Administrator")
        limited = user_with("PLM Engineer", "few")
        frappe.get_doc({"doctype": "User Permission", "user": limited, "allow": DOCUMENT,
                        "for_value": first["document"]}).insert()
        frappe.set_user(limited)
        shown, hidden = self.status(first["file_name"], second["file_name"])["files"]
        self.assertTrue(shown["readable"])
        self.assertEqual(hidden, {"file_name": second["file_name"], "known": True, "readable": False})
        (result,) = connector.check_out([second["cad_file"]], **HERE)
        self.assertEqual(result["message"], f"There is no CAD file {second['cad_file']}.")

    def test_a_check_out_without_the_write_permission_says_why(self):
        first, second = self.add(part(self.name("A.sldprt")), part(self.name("B.sldprt")))
        connector.undo_check_out([first["cad_file"], second["cad_file"]])
        frappe.set_user("Administrator")
        limited = user_with("PLM Engineer", "reader")
        frappe.get_doc({"doctype": "User Permission", "user": limited, "allow": DOCUMENT,
                        "for_value": first["document"], "apply_to_all_doctypes": 0,
                        "applicable_for": DOCUMENT}).insert()
        frappe.share.add(DOCUMENT, second["document"], limited, read=1)
        frappe.set_user(limited)
        (result,) = connector.check_out([second["cad_file"]], **HERE)
        self.assertFalse(result["ok"])
        self.assertIn(second["document"], result["message"])
        self.assertNotIn("<", result["message"])

    def warning_of_a_drawing(self, model, user):
        frappe.set_user(user)
        answer = connector.register_files(
            [{"file_name": self.name("A.slddrw"), "models": [model["file_name"]]}], **HERE)
        self.assertTrue(answer["files"][0]["document"])
        (warning,) = answer["warnings"]
        return warning

    def test_a_drawing_of_a_hidden_model_does_not_name_the_part(self):
        model, other = self.add(part(self.name("A.sldprt")), part(self.name("B.sldprt")))
        frappe.set_user("Administrator")
        limited = user_with("PLM Engineer", "few")
        frappe.get_doc({"doctype": "User Permission", "user": limited, "allow": REVISION,
                        "for_value": other["configurations"][0]["item_revision"]}).insert()
        warning = self.warning_of_a_drawing(model, limited)
        self.assertIn(model["file_name"], warning)
        self.assertNotIn(model["configurations"][0]["item_revision"], warning)

    def test_a_drawing_of_a_part_on_a_submitted_change_is_added_without_the_link(self):
        (model,) = self.add(part(self.name("A.sldprt")))
        revision = model["configurations"][0]["item_revision"]
        self.assertIn(submitted_change(revision, self.prefix), self.warning_of_a_drawing(model, self.mia))
        self.assertEqual(len(frappe.get_doc(REVISION, revision).documents), 1)

    def test_the_holder_is_notified_once(self):
        (answer,) = self.add(part(self.name("A.sldprt")))
        frappe.set_user(self.asha)
        self.assertTrue(connector.request_checkin(answer["cad_file"], "Please <now>")["sent"])
        self.assertFalse(connector.request_checkin(answer["cad_file"])["sent"])
        sent = frappe.get_all("Notification Log", {"document_name": answer["document"], "for_user": self.mia},
                              ["subject", "email_content", "from_user", "type"])
        self.assertEqual(len(sent), 1)
        self.assertEqual((sent[0].from_user, sent[0].type), (self.asha, "Alert"))
        self.assertIn("PLM Engineer", sent[0].subject)
        self.assertIn(answer["file_name"], sent[0].subject)
        self.assertEqual(sent[0].email_content, "Please &lt;now&gt;")

    def test_other_roles_are_refused(self):
        for role in ("PLM Viewer", "PLM Approver", "PLM Supplier", "Stock User"):
            frappe.set_user("Administrator")
            frappe.set_user(user_with(role))
            for call in (lambda: connector.get_session("1.0.0"), lambda: connector.get_status([]),
                         lambda: self.add(), lambda: connector.check_out([], **HERE)):
                with self.subTest(role=role), self.assertRaises(frappe.PermissionError):
                    call()

    def test_a_library_part_is_shared(self):
        frappe.set_user("Administrator")
        group = frappe.db.get_single_value("PLM CAD Settings", "default_item_group")
        item = frappe.get_doc({"doctype": "Item", "item_code": self.name("BOLT"), "stock_uom": "Nos",
                               "item_group": group}).insert().name
        bolt = {"file_name": self.name("Bolt.sldprt"), "is_library": 1,
                "configurations": [{"configuration": "M6", "item": item}]}
        frappe.set_user(self.mia)
        first = self.add(bolt)
        frappe.set_user(self.asha)
        self.assertEqual(self.add(bolt), first)
        self.assertFalse(connector.check_out([first[0]["cad_file"]], **HERE)[0]["ok"])


class TestSignIn(IntegrationTestCase):
    """The way the add-in signs in: browser, one-time code, token."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        cls.engineer, cls.viewer = user_with("PLM Engineer", "signin"), user_with("PLM Viewer", "signin")
        allow_new_parts()
        cls.switch(1)
        cls.client = get_test_client()

    @classmethod
    def tearDownClass(cls):
        frappe.set_user("Administrator")
        cls.switch(0)
        super().tearDownClass()

    @staticmethod
    def switch(enabled):
        settings = frappe.get_single("PLM CAD Settings")
        settings.enabled = enabled
        settings.save()
        frappe.db.commit()  # gate: ok - a request runs on its own connection

    def session_of(self, user):
        from frappe.auth import CookieManager, LoginManager

        with patch.object(frappe.local, "request", None, create=True):
            set_request(path="/")
            frappe.local.cookie_manager = CookieManager()  # LoginManager needs it
            frappe.local.login_manager = LoginManager()
            frappe.local.login_manager.login_as(user)
            return frappe.session.sid

    def tearDown(self):
        frappe.set_user("Administrator")

    def call(self, method, path, **kwargs):
        return make_request(getattr(self.client, method), (path,), kwargs, site=frappe.local.site)

    def authorize(self, user, verifier, callback=CALLBACKS[1]):
        self.client.set_cookie(key="sid", value=self.session_of(user))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        asked = {"client_id": CLIENT_ID, "response_type": "code", "scope": "all", "state": "xyz",
                 "redirect_uri": callback, "code_challenge": challenge, "code_challenge_method": "S256"}
        return self.call("get", OAUTH + "authorize", query_string=asked)

    def code_for(self, user, verifier):
        page = self.authorize(user, verifier).get_data(as_text=True)
        action = re.search(r'(/api/method/frappe\.integrations\.oauth2\.approve\?[^"\']+)', page)[1]
        token = re.search(r'name="csrf_token" value="([^"]+)"', page)
        answer = self.call("post", action.replace("&amp;", "&"), data={"csrf_token": token and token[1]})
        back = urlparse(answer.headers["Location"])
        self.assertEqual(f"{back.scheme}://{back.netloc}{back.path}", CALLBACKS[1])
        self.assertEqual(parse_qs(back.query)["state"], ["xyz"])
        return parse_qs(back.query)["code"][0]

    def exchange(self, code, verifier):
        self.client.delete_cookie(key="sid")
        return self.call("post", OAUTH + "get_token", data={
            "grant_type": "authorization_code", "code": code, "client_id": CLIENT_ID,
            "redirect_uri": CALLBACKS[1], "code_verifier": verifier})

    def test_an_engineer_signs_in_through_the_browser_and_uses_the_token(self):
        verifier = frappe.generate_hash(length=64)
        answer = self.exchange(self.code_for(self.engineer, verifier), verifier)
        self.assertEqual(answer.status_code, 200, answer.json)
        self.assertTrue(answer.json["refresh_token"])
        header = {"Authorization": "Bearer " + answer.json["access_token"]}
        session = self.call(
            "get", API + "get_session", query_string={"addin_version": "1.0.0"}, headers=header)
        self.assertEqual(session.json["message"]["user"], self.engineer)
        status = self.call(
            "post", API + "get_status", headers=header, json={"files": [{"file_name": "N.sldprt"}]})
        self.assertEqual(status.json["message"]["files"], [{"file_name": "N.sldprt", "known": False}])
        old = self.call("get", API + "get_session", query_string={"addin_version": "0.9.0"}, headers=header)
        self.assertEqual(old.status_code, 417)
        self.assertEqual(old.json["refusal"],
                         "This add-in is too old for this site. Install version 1.0.0 or newer.")
        self.assertEqual(self.call("get", API + "check_out", headers=header).status_code, 403)

    def test_switching_the_connector_off_signs_the_add_in_out(self):
        verifier = frappe.generate_hash(length=64)
        answer = self.exchange(self.code_for(self.engineer, verifier), verifier)
        header = {"Authorization": "Bearer " + answer.json["access_token"]}
        asked = {"headers": header, "query_string": {"addin_version": "1.0.0"}}
        self.assertEqual(self.call("get", API + "get_session", **asked).status_code, 200)
        self.addCleanup(self.switch, 1)
        frappe.set_user("Administrator")
        self.switch(0)
        self.assertIn(self.call("get", API + "get_session", **asked).status_code, (401, 403))
        # A normal browser session has no token that could go.
        self.client.set_cookie(key="sid", value=self.session_of(self.engineer))
        in_browser = self.call("get", API + "get_status", query_string={"files": "[]"})
        self.client.delete_cookie(key="sid")
        self.assertEqual(in_browser.status_code, 417, in_browser.json)
        self.assertIn("switched off", in_browser.json["refusal"])
        self.assertEqual(self.authorize(self.engineer, verifier).status_code, 400)

    def test_a_code_is_worth_nothing_without_its_verifier(self):
        code = self.code_for(self.engineer, frappe.generate_hash(length=64))
        answer = self.exchange(code, frappe.generate_hash(length=64))
        self.assertEqual(answer.status_code, 400, answer.json)
        self.assertNotIn("access_token", answer.json)

    def test_another_address_or_another_role_gets_no_code(self):
        verifier = frappe.generate_hash(length=64)
        for user, callback in (
                (self.engineer, "http://127.0.0.1:5000/callback"), (self.viewer, CALLBACKS[0])):
            answer = self.authorize(user, verifier, callback)
            self.assertEqual(answer.status_code, 400, json.dumps(answer.json, default=str))

    def test_a_guest_is_sent_to_the_sign_in_page_or_refused(self):
        self.client.delete_cookie(key="sid")
        for method in ("get_session", "get_status"):
            self.assertEqual(self.call("get", API + method).status_code, 403)
