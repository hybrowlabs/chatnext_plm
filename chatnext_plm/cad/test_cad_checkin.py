# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Runs on a site: bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_checkin"""

import hashlib
import uuid
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from chatnext_plm import extensions
from chatnext_plm.cad.api import connector
from chatnext_plm.cad.integration import checkin_queue, links, release
from chatnext_plm.cad.test_cad_connector import HERE, allow_new_parts, part, submitted_change
from chatnext_plm.cad.test_cad_permissions import user_with

DOCUMENT, REVISION, REFERENCE = "PLM Document", "PLM Item Revision", "PLM CAD Reference"
LOCK, CHECKIN = "PLM CAD Checkout", "PLM CAD Check-in"


def upload(answer, content):
    # Frappe stores equal content once, under the first name. Other tests must not lend their name.
    content = answer["file_name"].encode() + b" " + content
    file = frappe.get_doc({
        "doctype": "File", "file_name": f"{frappe.generate_hash()}-{answer['file_name']}", "is_private": 1,
        "attached_to_doctype": DOCUMENT, "attached_to_name": answer["document"], "content": content}).insert()
    return {"file_url": file.file_url, "sha256": hashlib.sha256(content).hexdigest()}


def entry(answer, content=b"one", base_version=0, **changed):
    return {"cad_file": answer["cad_file"], "file_name": answer["file_name"], "base_version": base_version,
            **upload(answer, content), **changed}


def use(answer, **changed):
    return {"cad_file": answer["cad_file"], "configuration": "Default", "qty": 1, "kind": "Component", **changed}


def manifest(*files):
    return {"schema": 1, "comment": "Longer plate", "files": list(files)}


class TestCheckin(IntegrationTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        allow_new_parts()
        cls.mia, cls.asha = user_with("PLM Engineer", "mia"), user_with("PLM Engineer", "asha")

    def setUp(self):
        self.prefix = frappe.generate_hash(length=6)
        frappe.set_user(self.mia)

    def tearDown(self):
        frappe.set_user("Administrator")

    def add(self, *names):
        return connector.register_files([part(f"{self.prefix}-{name}") for name in names], **HERE)["files"]

    def send(self, *files, request_id=None):
        """Queue a check-in and run its job here, as a worker would."""
        queued = connector.commit_checkin(request_id or str(uuid.uuid4()), manifest(*files))
        self.assertEqual(queued["status"], "Queued")
        checkin_queue.run(queued["name"])
        return connector.get_checkin(queued["name"])

    def version(self, answer):
        return frappe.db.get_value(DOCUMENT, answer["document"], "version") or 0

    def test_an_assembly_and_its_part_are_stored_with_their_link(self):
        frame, plate = self.add("Frame.sldasm", "Plate.sldprt")
        sent = entry(frame, children=[use(plate)]), entry(plate, b"plate")
        done = self.send(*sent)
        self.assertEqual((done["status"], done["error"]), ("Done", None))
        self.assertEqual(done["versions"], {frame["cad_file"]: 1, plate["cad_file"]: 1})
        link = frappe.get_all(REFERENCE, {"parent_file": frame["cad_file"]},
                              ["child_file", "child_version", "parent_version", "kind", "configuration"])
        self.assertEqual(link, [{"child_file": plate["cad_file"], "child_version": 1, "parent_version": 1,
                                 "kind": "Component", "configuration": "Default"}])
        self.assertFalse(frappe.db.exists(LOCK, {"document": plate["document"]}))
        row = frappe.get_doc(DOCUMENT, plate["document"]).versions[-1]
        self.assertEqual((row.sha256, row.comment, row.checked_in_by),
                         (sent[1]["sha256"], "Longer plate", self.mia))

    def test_an_assembly_writes_its_bom_and_leaves_lines_added_by_hand(self):
        frame, plate, bolt = self.add("Frame.sldasm", "Plate.sldprt", "Bolt.sldprt")
        done = self.send(
            entry(frame, children=[use(plate, qty=2), use(bolt)], update_bom=True, keep_checked_out=True),
            entry(plate), entry(bolt))
        self.assertEqual((done["status"], done["error"], done["warnings"]), ("Done", None, []))
        bom = frappe.get_doc("PLM BOM", done["boms"][frame["cad_file"]])
        parts = [cad["configurations"][0]["item_revision"] for cad in (frame, plate, bolt)]
        self.assertEqual((bom.item_revision, bom.bom_type, bom.state, bom.owner),
                         (parts[0], "Engineering", "Draft", self.mia))
        self.assertEqual([(line.component, line.qty) for line in bom.lines], [(parts[1], 2), (parts[2], 1)])
        bom.lines[0].notes, line_id = "Glue", bom.lines[0].bom_line_id
        bom.append("lines", {"component_type": "Item", "component": self.item(), "qty": 0.5})
        bom.save()
        done = self.send(entry(frame, b"two", base_version=1, update_bom=True, keep_checked_out=True,
                               children=[use(plate, qty=3, version=1)]))
        self.assertEqual((done["status"], done["error"]), ("Done", None))
        bom.reload()
        self.assertEqual([(line.component_type, line.qty) for line in bom.lines],
                         [("PLM Item Revision", 3), ("Item", 0.5)])
        self.assertEqual((bom.lines[0].notes, bom.lines[0].bom_line_id), ("Glue", line_id))
        before = bom.modified
        self.send(entry(frame, b"three", base_version=2, update_bom=True, children=[use(plate, qty=3, version=1)]))
        self.assertEqual(frappe.db.get_value("PLM BOM", bom.name, "modified"), before)

    def test_a_manufacturing_bom_is_copied_once(self):
        frame, plate = self.add("Frame.sldasm", "Plate.sldprt")
        part = frame["configurations"][0]["item_revision"]
        with self.assertRaises(frappe.ValidationError):
            connector.create_manufacturing_bom(part)
        self.send(entry(frame, children=[use(plate, qty=2)], update_bom=True), entry(plate))
        name = connector.create_manufacturing_bom(part)["name"]
        bom = frappe.get_doc("PLM BOM", name)
        self.assertEqual((bom.bom_type, bom.state, [line.qty for line in bom.lines]),
                         ("Manufacturing", "Draft", [2]))
        self.assertEqual(connector.create_manufacturing_bom(part), {"name": name})

    def test_a_part_is_released_only_after_its_file_is_checked_in(self):
        (plate,) = self.add("Plate.sldprt")
        frappe.set_user("Administrator")
        revision = frappe.get_doc("PLM Item Revision", plate["configurations"][0]["item_revision"])
        (held,) = release.guard(revision)
        self.assertIn(plate["file_name"], held)
        with self.assertRaisesRegex(frappe.ValidationError, "is checked out by"):
            extensions.guard_release(revision.doctype, revision.name)
        frappe.set_user(self.mia)
        self.send(entry(plate))
        self.assertEqual(release.guard(revision), [])

    def item(self):
        name = f"{self.prefix}-GREASE"
        user = frappe.session.user
        frappe.set_user("Administrator")
        frappe.get_doc({"doctype": "Item", "item_code": name, "stock_uom": "Nos", "item_group":
                        frappe.db.get_single_value("PLM CAD Settings", "default_item_group")}).insert()
        frappe.set_user(user)
        return name

    def test_nothing_is_stored_when_the_last_file_fails(self):
        frame, plate = self.add("Frame.sldasm", "Plate.sldprt")
        sent = (entry(frame, children=[use(plate)]), entry(plate, properties={"Description": "New title"}))
        title = frappe.db.get_value(REVISION, plate["configurations"][0]["item_revision"], "title")
        with patch.object(links, "write", side_effect=RuntimeError("stopped")):
            failed = self.send(*sent)
        self.assertEqual((failed["status"], failed["versions"]), ("Failed", {}))
        self.assertNotIn("stopped", failed["error"])
        self.assertEqual((self.version(frame), self.version(plate)), (0, 0))
        self.assertFalse(frappe.db.exists(REFERENCE, {"parent_file": frame["cad_file"]}))
        self.assertEqual(
            frappe.db.get_value(REVISION, plate["configurations"][0]["item_revision"], "title"), title)
        self.assertEqual(frappe.db.get_value(DOCUMENT, plate["document"], "checked_out_by"), self.mia)
        self.assertEqual(self.send(*sent)["status"], "Done")

    def test_a_damaged_upload_is_refused_with_every_other_file(self):
        first, second = self.add("A.sldprt", "B.sldprt")
        failed = self.send(entry(first), entry(second, sha256="a" * 64))
        self.assertEqual(failed["status"], "Failed")
        self.assertIn("was damaged during upload", failed["error"])
        self.assertEqual((self.version(first), self.version(second)), (0, 0))

    def test_the_same_request_is_stored_once(self):
        (plate,) = self.add("A.sldprt")
        request_id, sent = str(uuid.uuid4()), entry(plate)
        done = self.send(sent, request_id=request_id)
        self.assertEqual(connector.commit_checkin(request_id.upper(), manifest(sent)), done)
        checkin_queue.run(done["name"])
        self.assertEqual(self.version(plate), 1)
        self.assertEqual(frappe.db.count(CHECKIN, {"request_id": request_id}), 1)

    def test_a_kept_file_stays_with_the_same_person_and_computer(self):
        (plate,) = self.add("A.sldprt")
        self.assertEqual(self.send(entry(plate, keep_checked_out=True))["status"], "Done")
        lock = frappe.get_all(LOCK, {"document": plate["document"]}, ["user", "computer", "folder"])
        self.assertEqual(lock, [{"user": self.mia, **HERE}])
        self.assertEqual(self.send(entry(plate, b"two", base_version=1))["versions"], {plate["cad_file"]: 2})

    def test_an_old_copy_and_a_lost_lock_are_refused(self):
        (plate,) = self.add("A.sldprt")
        self.send(entry(plate, keep_checked_out=True))
        self.assertEqual(self.send(entry(plate, b"old", base_version=0))["status"], "Failed")
        frappe.set_user(self.asha)
        self.assertEqual(self.send(entry(plate, b"hers", base_version=1))["status"], "Failed")
        self.assertEqual(self.version(plate), 1)

    def test_a_path_without_an_upload_is_refused(self):
        (plate,) = self.add("A.sldprt")
        failed = self.send(entry(plate, file_url="/private/files/never-sent.sldprt"))
        self.assertEqual((failed["status"], self.version(plate)), ("Failed", 0))

    def test_properties_fill_the_part_and_name_a_wrong_number(self):
        (plate,) = self.add("A.sldprt")
        done = self.send(entry(plate, properties={
            "Description": "Base plate", "Weight": "1250 g", "PartNo": "WRONG", "Revision": "A"}))
        revision = frappe.get_doc(REVISION, plate["configurations"][0]["item_revision"])
        self.assertEqual((revision.title, revision.mass_kg), ("Base plate", 1.25))
        (warning,) = done["warnings"]
        self.assertIn("WRONG", warning)
        self.assertIn(revision.part_number, warning)

    def test_the_same_weight_is_not_a_change_the_next_time(self):
        (plate,) = self.add("A.sldprt")
        part_revision = plate["configurations"][0]
        same = {"Weight": "12.345 lb", "PartNo": part_revision["part_number"],
                "Revision": part_revision["revision"]}
        self.send(entry(plate, properties=same, keep_checked_out=True))
        modified = frappe.db.get_value(REVISION, part_revision["item_revision"], "modified")
        done = self.send(entry(plate, b"two", base_version=1, properties=same))
        self.assertEqual((done["status"], done["warnings"]), ("Done", []))
        self.assertEqual(frappe.db.get_value(REVISION, part_revision["item_revision"], "modified"), modified)

    def test_a_hidden_part_is_not_described_in_a_warning(self):
        plate, other = self.add("A.sldprt", "B.sldprt")
        part_revision = plate["configurations"][0]
        frappe.set_user("Administrator")
        # Mia keeps the file but loses the part, as when someone limits her parts later.
        limit = frappe.get_doc({
            "doctype": "User Permission", "user": self.mia, "allow": REVISION,
            "for_value": other["configurations"][0]["item_revision"], "apply_to_all_doctypes": 0,
            "applicable_for": REVISION}).insert()
        self.addCleanup(lambda: frappe.delete_doc("User Permission", limit.name, ignore_permissions=True))
        frappe.set_user(self.mia)
        done = self.send(entry(plate, properties={"Description": "New", "PartNo": "x"}))
        self.assertEqual(done["status"], "Done")
        (warning,) = done["warnings"]
        self.assertNotIn(part_revision["part_number"], warning)
        self.assertNotIn(part_revision["item_revision"], warning)

    def test_a_part_on_a_submitted_change_does_not_stop_the_check_in(self):
        (plate,) = self.add("A.sldprt")
        part_revision = plate["configurations"][0]
        change = submitted_change(part_revision["item_revision"], self.prefix)
        frappe.set_user(self.mia)
        done = self.send(entry(plate, properties={
            "Description": "New", "PartNo": part_revision["part_number"], "Revision": part_revision["revision"]}))
        self.assertEqual((done["status"], self.version(plate)), ("Done", 1))
        (warning,) = done["warnings"]
        self.assertIn(change, warning)
        self.assertNotEqual(frappe.db.get_value(REVISION, part_revision["item_revision"], "title"), "New")

    def test_a_plan_writes_nothing_and_says_what_happens(self):
        (plate,) = self.add("A.sldprt")
        new = f"{self.prefix}-New.sldasm"
        before = [frappe.db.count(doctype) for doctype in (DOCUMENT, REVISION, CHECKIN, REFERENCE, LOCK)]
        known, unknown = connector.plan_checkin({"files": [
            {"file_name": plate["file_name"], "sha256": "b" * 64, "base_version": 0},
            {"file_name": new, "sha256": "c" * 64, "children": [{"file_name": plate["file_name"]}]}]})["files"]
        self.assertEqual((known["action"], unknown["action"]), ("check_in", "register"))
        self.assertEqual(known["properties"]["PartNo"], plate["configurations"][0]["part_number"])
        self.assertEqual(
            [frappe.db.count(doctype) for doctype in (DOCUMENT, REVISION, CHECKIN, REFERENCE, LOCK)], before)

    def test_another_engineer_cannot_read_or_reuse_a_check_in(self):
        (plate,) = self.add("A.sldprt")
        request_id, sent = str(uuid.uuid4()), entry(plate)
        done = self.send(sent, request_id=request_id)
        frappe.set_user(self.asha)
        with self.assertRaises(frappe.ValidationError):
            connector.get_checkin(done["name"])
        with self.assertRaises(frappe.ValidationError):
            connector.commit_checkin(request_id, manifest(sent))

    def test_a_viewer_is_refused(self):
        frappe.set_user("Administrator")
        frappe.set_user(user_with("PLM Viewer"))
        for call in (lambda: connector.plan_checkin({"files": []}), lambda: connector.get_checkin("X"),
                     lambda: connector.commit_checkin(str(uuid.uuid4()), manifest())):
            with self.assertRaises(frappe.PermissionError):
                call()
