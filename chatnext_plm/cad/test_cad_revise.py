# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Runs on a site: bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_revise"""

import hashlib
import uuid

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from chatnext_plm import extensions
from chatnext_plm.cad.api import connector
from chatnext_plm.cad.integration import checkin_queue, uploads
from chatnext_plm.cad.test_cad_checkin import entry, manifest, use
from chatnext_plm.cad.test_cad_connector import HERE, allow_new_parts, part
from chatnext_plm.cad.test_cad_permissions import user_with
from chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision import new_revision

DOCUMENT, REVISION, FILE, REFERENCE = "PLM Document", "PLM Item Revision", "PLM CAD File", "PLM CAD Reference"


def private_file(name, content):
    """An upload as the add-in sends it: private, and attached to nothing."""
    file = frappe.get_doc({"doctype": "File", "file_name": name, "is_private": 1, "content": content}).insert()
    return {"file_url": file.file_url, "sha256": hashlib.sha256(content).hexdigest()}


class TestRevise(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        allow_new_parts()
        self.mia, self.asha = user_with("PLM Engineer", "mia"), user_with("PLM Engineer", "asha")
        frappe.set_user(self.mia)
        self.prefix = frappe.generate_hash(length=6)
        self.frame, self.plate = connector.register_files(
            [part(f"{self.prefix}-Frame.sldasm"), part(f"{self.prefix}-Plate.sldprt")], **HERE)["files"]

    def tearDown(self):
        frappe.set_user("Administrator")

    def send(self, *files):
        name = connector.commit_checkin(str(uuid.uuid4()), manifest(*files))["name"]
        checkin_queue.run(name)
        done = connector.get_checkin(name)
        self.assertEqual((done["status"], done["error"]), ("Done", None))
        return done

    def copy(self, content):
        content = f"{self.prefix} {content}".encode()
        return {"kind": "STEP", **private_file(f"{uploads.PREFIX}{frappe.generate_hash()}.step", content)}

    def release(self, *files):
        """The documents through document control, the parts directly: their approval is not the subject here."""
        frappe.set_user("Administrator")
        for file in files:
            frappe.get_doc(DOCUMENT, file["document"]).release()
            for row in file["configurations"]:
                frappe.db.set_value(REVISION, row["item_revision"], "state", "Released")
        frappe.set_user(self.mia)

    def documents(self, item_revision):
        return [row.document for row in frappe.get_doc(REVISION, item_revision).documents]

    def current_document(self):
        return connector.get_status([{"file_name": self.plate["file_name"]}])["files"][0]["document"]

    def test_a_released_part_gets_its_next_revision(self):
        self.send(entry(self.frame, children=[use(self.plate)]), entry(self.plate, b"plate"))
        self.release(self.frame, self.plate)
        frappe.set_user(self.asha)
        answer = connector.revise(self.plate["cad_file"], **HERE)
        (old,), (new,) = self.plate["configurations"], answer["configurations"]
        self.assertEqual((new["part_number"], new["revision"]), (old["part_number"], "B"))
        self.assertEqual(self.documents(new["item_revision"]), [answer["document"]])
        self.assertEqual(self.documents(old["item_revision"]), [self.plate["document"]])
        document = frappe.get_doc(DOCUMENT, answer["document"])
        self.assertEqual((document.supersedes, document.state, document.version, document.checked_out_by),
                         (self.plate["document"], "Draft", 1, self.asha))
        self.assertEqual(connector.revise(self.plate["cad_file"], **HERE), answer)
        self.assertEqual(frappe.db.count(DOCUMENT, {"supersedes": self.plate["document"]}), 1)

    def test_an_assembly_opens_with_the_revised_file_before_its_first_change(self):
        self.send(entry(self.frame, children=[use(self.plate)]), entry(self.plate, b"plate"))
        self.release(self.frame, self.plate)
        frame = connector.revise(self.frame["cad_file"], **HERE)
        plate = connector.revise(self.plate["cad_file"], **HERE)
        frappe.set_user(self.asha)
        rows = connector.get_structure(self.frame["cad_file"])["files"]
        self.assertEqual([(row["document"], row["version"]) for row in rows],
                         [(frame["document"], 1), (plate["document"], 1)])
        response = connector.download(self.plate["cad_file"], plate["document"], 1)
        self.assertEqual(b"".join(response.response), self.plate["file_name"].encode() + b" plate")

    def test_the_new_bom_keeps_its_lines_and_uses_the_new_part(self):
        self.send(entry(self.frame, children=[use(self.plate, qty=2)], update_bom=True), entry(self.plate, b"plate"))
        self.release(self.frame, self.plate)
        frame = connector.revise(self.frame["cad_file"], **HERE)
        plate = connector.revise(self.plate["cad_file"], **HERE)
        done = self.send(
            entry(frame, b"two", base_version=1, update_bom=True, children=[use(self.plate, qty=3)]),
            entry(plate, b"plate two", base_version=1))
        bom = frappe.get_doc("PLM BOM", done["boms"][self.frame["cad_file"]])
        self.assertEqual((bom.item_revision, bom.state), (frame["configurations"][0]["item_revision"], "Draft"))
        self.assertEqual([(line.component, line.qty) for line in bom.lines],
                         [(plate["configurations"][0]["item_revision"], 3)])

    def test_a_draft_is_refused(self):
        self.send(entry(self.plate))
        with self.assertRaisesRegex(frappe.ValidationError, "Only a Released file can be revised"):
            connector.revise(self.plate["cad_file"], **HERE)

    def test_a_step_copy_has_its_own_document_and_follows_a_revision(self):
        self.send(entry(self.plate, derived=[self.copy("step one")]))
        first = frappe.db.get_value(FILE, self.plate["cad_file"], "step_document")
        part_name = self.plate["configurations"][0]["item_revision"]
        self.assertEqual(self.documents(part_name), [self.plate["document"], first])
        self.release(self.plate)
        frappe.set_user("Administrator")
        frappe.get_doc(DOCUMENT, first).release()
        frappe.set_user(self.mia)
        answer = connector.revise(self.plate["cad_file"], **HERE)
        self.send(entry(answer, b"two", base_version=1, derived=[self.copy("step two")]))
        second = frappe.get_doc(DOCUMENT, frappe.db.get_value(FILE, self.plate["cad_file"], "step_document"))
        self.assertEqual((second.supersedes, second.version, second.checked_out_by), (first, 1, None))
        self.assertEqual(self.documents(answer["configurations"][0]["item_revision"]),
                         [answer["document"], second.name])
        self.assertEqual(self.documents(part_name), [self.plate["document"], first])

    def test_only_old_unused_uploads_of_the_add_in_are_deleted(self):
        used = self.copy("used")
        self.send(entry(self.plate, derived=[used]))
        old = private_file(f"{uploads.PREFIX}{self.prefix}-old.sldprt", f"{self.prefix} old".encode())
        new = private_file(f"{uploads.PREFIX}{self.prefix}-new.sldprt", f"{self.prefix} new".encode())
        other = private_file(f"{self.prefix}-notes.txt", f"{self.prefix} notes".encode())
        for file in (used, old, other):
            frappe.db.set_value("File", {"file_url": file["file_url"]}, "creation", add_days(now_datetime(), -2))
        uploads.delete_unused()
        left = [bool(frappe.db.exists("File", {"file_url": file["file_url"]})) for file in (used, old, new, other)]
        self.assertEqual(left, [True, False, True, True])

    def test_a_revision_released_in_the_browser_reaches_solidworks(self):
        self.send(entry(self.frame, children=[use(self.plate)]), entry(self.plate, b"plate"))
        self.release(self.frame, self.plate)
        frappe.set_user("Administrator")
        old_part = self.plate["configurations"][0]["item_revision"]
        document = frappe.get_doc(DOCUMENT, frappe.get_doc(DOCUMENT, self.plate["document"]).revise())
        document.check_out()
        content = f"{self.prefix} browser".encode()
        document.check_in(private_file(self.plate["file_name"], content)["file_url"])
        part_name = new_revision(old_part)
        self.assertEqual(self.current_document(), self.plate["document"])
        document.release()
        self.assertEqual(self.current_document(), document.name)
        latest = connector.get_structure(self.frame["cad_file"])["files"]
        self.assertIn((document.name, 1), [(row["document"], row["version"]) for row in latest])
        # As an ECO does it: the state is written, and then announced.
        frappe.db.set_value(REVISION, part_name, "state", "Released")
        extensions.state_written(REVISION, part_name, "Draft", "Released")
        self.assertEqual(frappe.get_doc(FILE, self.plate["cad_file"]).configurations[0].item_revision, part_name)

    def test_a_copy_and_a_part_that_were_given_up_let_go_of_the_file(self):
        self.send(entry(self.plate, derived=[self.copy("step one")]))
        first = frappe.db.get_value(FILE, self.plate["cad_file"], "step_document")
        old_part = self.plate["configurations"][0]["item_revision"]
        self.release(self.plate)
        frappe.set_user("Administrator")
        frappe.get_doc(DOCUMENT, first).release()
        frappe.set_user(self.mia)
        answer = connector.revise(self.plate["cad_file"], **HERE)
        self.send(entry(answer, b"two", base_version=1, derived=[self.copy("step two")]))
        second = frappe.db.get_value(FILE, self.plate["cad_file"], "step_document")
        frappe.set_user("Administrator")
        for doctype, name, state in ((DOCUMENT, second, "Obsolete"),
                                     (REVISION, answer["configurations"][0]["item_revision"], "Cancelled")):
            frappe.db.set_value(doctype, name, "state", state)
            extensions.state_written(doctype, name, "Draft", state)
        file = frappe.get_doc(FILE, self.plate["cad_file"])
        self.assertEqual((file.step_document, file.configurations[0].item_revision), (first, old_part))
        part_name = new_revision(old_part)
        self.assertEqual(frappe.get_doc(FILE, file.name).configurations[0].item_revision, part_name)

    def test_a_viewer_cannot_revise(self):
        frappe.set_user("Administrator")
        frappe.set_user(user_with("PLM Viewer"))
        with self.assertRaises(frappe.PermissionError):
            connector.revise(self.plate["cad_file"], **HERE)
