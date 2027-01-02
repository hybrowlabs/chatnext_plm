# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Runs on a site: bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_open"""

import uuid

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.test_api import get_test_client, make_request

from chatnext_plm.cad.api import connector
from chatnext_plm.cad.integration import checkin_queue
from chatnext_plm.cad.test_cad_checkin import entry, manifest, use
from chatnext_plm.cad.test_cad_connector import API, HERE, allow_new_parts, part
from chatnext_plm.cad.test_cad_permissions import user_with

DOCUMENT, LOG = "PLM Document", "PLM Document Download Log"


class TestOpen(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        allow_new_parts()
        self.mia, self.asha = user_with("PLM Engineer", "mia"), user_with("PLM Engineer", "asha")
        frappe.set_user(self.mia)
        self.prefix = frappe.generate_hash(length=6)
        self.frame, self.plate = connector.register_files(
            [part(f"{self.prefix}-Frame.sldasm"), part(f"{self.prefix}-Plate.sldprt", title="Cover sheet")],
            **HERE)["files"]
        self.send(entry(self.frame, children=[use(self.plate)]),
                  entry(self.plate, b"\x00\xff one", keep_checked_out=True))
        self.second = entry(self.plate, b"\xfe two", base_version=1)
        self.send(self.second)

    def tearDown(self):
        frappe.set_user("Administrator")

    def send(self, *files):
        name = connector.commit_checkin(str(uuid.uuid4()), manifest(*files))["name"]
        checkin_queue.run(name)
        done = connector.get_checkin(name)
        self.assertEqual((done["status"], done["error"]), ("Done", None))

    def test_an_assembly_is_listed_as_latest_and_as_saved(self):
        frappe.set_user(self.asha)
        for mode, version in (("latest", 2), ("as_saved", 1)):
            answer = connector.get_structure(self.frame["cad_file"], mode)
            self.assertEqual([(row["cad_file"], row["version"]) for row in answer["files"]],
                             [(self.frame["cad_file"], 1), (self.plate["cad_file"], version)])
            self.assertEqual(answer["warnings"], [])
        plate = connector.get_structure(self.frame["cad_file"])["files"][1]
        self.assertEqual((plate["sha256"], plate["state"]), (self.second["sha256"], "Draft"))

    def test_search_uses_the_file_name_the_title_and_the_part_number(self):
        frappe.set_user(self.asha)
        for text in (f"{self.prefix}-plate", self.plate["configurations"][0]["part_number"]):
            found = connector.search(text)["files"]
            self.assertIn(self.plate["cad_file"], [row["cad_file"] for row in found])
        frappe.db.set_value(DOCUMENT, self.plate["document"], "title", f"Cover {self.prefix}")
        (row,) = connector.search(f"cover {self.prefix}")["files"]
        self.assertEqual((row["cad_file"], row["version"], row["lock"]), (self.plate["cad_file"], 2, None))

    def test_a_download_sends_the_original_bytes_and_is_logged(self):
        for version, content in ((1, b"\x00\xff one"), (2, b"\xfe two")):
            response = connector.download(self.plate["cad_file"], self.plate["document"], version)
            self.assertEqual(b"".join(response.response), self.plate["file_name"].encode() + b" " + content)
            self.assertIn(self.plate["file_name"], response.headers["Content-Disposition"])
        rows = frappe.get_all(LOG, {"document": self.plate["document"]}, ["version", "user"], order_by="version")
        self.assertEqual(rows, [{"version": 1, "user": self.mia}, {"version": 2, "user": self.mia}])

    def test_nobody_without_the_role_gets_a_file(self):
        frappe.set_user("Administrator")
        viewer = user_with("PLM Viewer", "viewer")
        frappe.set_user(viewer)
        for call in (lambda: connector.search(self.prefix), lambda: connector.get_structure(self.frame["cad_file"]),
                     lambda: connector.download(self.plate["cad_file"], self.plate["document"], 2)):
            with self.assertRaises(frappe.PermissionError):
                call()

    def test_a_guest_gets_nothing_over_http(self):
        asked = {"cad_file": self.plate["cad_file"], "document": self.plate["document"], "version": 2}
        # A request ends by clearing frappe.local, so it runs in a thread of its own.
        response = make_request(get_test_client().get, (API + "download",), {"query_string": asked},
                                site=frappe.local.site)
        self.assertEqual(response.status_code, 403)
