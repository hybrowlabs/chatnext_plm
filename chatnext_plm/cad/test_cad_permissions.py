# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Runs on a site: bench --site <test site> run-tests --module chatnext_plm.cad.test_cad_permissions

Every PLM role, against real documents of Chatnext PLM, in single reads and in lists.
"""

import frappe
from frappe.tests import IntegrationTestCase

from chatnext_plm.cad.logic import file_names

DOCUMENT = "PLM Document"
FILE, LINK, LOCK, CHECKIN = "PLM CAD File", "PLM CAD Reference", "PLM CAD Checkout", "PLM CAD Check-in"
SEES_ALL = ("PLM Engineer", "PLM Approver", "PLM Manager", "PLM Planner", "PLM Quality Manager",
            "PLM Document Controller", "PLM Administrator", "System Manager")
SEES_RELEASED = ("PLM Viewer",)
SEES_NOTHING = ("PLM Supplier", "PLM Sync", "Stock User")
SUPERVISORS = ("PLM Manager", "PLM Administrator", "System Manager")


def user_with(role, prefix="cad"):
    email = "{}-{}@example.com".format(prefix, role.lower().replace(" ", "-"))
    if not frappe.db.exists("User", email):
        frappe.get_doc({"doctype": "User", "email": email, "first_name": role, "send_welcome_email": 0,
                        "roles": [{"role": role}]}).insert()
    return email


def document(title, release=False):
    doc = frappe.get_doc({"doctype": DOCUMENT, "title": title, "doc_type": "Drawing"}).insert()
    if release:
        file = frappe.get_doc({"doctype": "File", "file_name": title + ".txt", "is_private": 1,
                               "attached_to_doctype": DOCUMENT, "attached_to_name": doc.name,
                               "content": title}).insert()
        doc.check_out()
        doc.check_in(file.file_url, "First")
        doc.release()
    return doc.name


def cad_file(name, cad_type, doc):
    values = {"doctype": FILE, "file_name": name, "cad_type": cad_type, "document": doc}
    return frappe.get_doc(values).insert().name


def link(parent, child):
    return frappe.get_doc({
        "doctype": LINK, "parent_file": parent[0], "parent_document": parent[1], "parent_version": 1,
        "child_file": child[0], "child_document": child[1], "child_version": 1, "configuration": "Default",
        "kind": "Component"}).insert().name


def lock(doc):
    return frappe.get_doc({"doctype": LOCK, "document": doc, "user": "Administrator", "computer": "PC-1",
                           "folder": "C:\\Work", "checked_out_on": frappe.utils.now()}).insert().name


class TestPermissions(IntegrationTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        for role in (*SEES_ALL, *SEES_RELEASED, *SEES_NOTHING):
            user_with(role)
        released, second, draft = document("Released", True), document("Second", True), document("Draft")
        files = {name: (cad_file(f"{name}-site-test.sldprt", "Part", doc), doc)
                 for name, doc in (("released", released), ("second", second), ("draft", draft))}
        cls.files, cls.draft_document, cls.released_document = files, draft, released
        both = link(files["released"], files["second"])
        cls.released_names = {FILE: {files["released"][0], files["second"][0]}, LINK: {both},
                              LOCK: {lock(released)}}
        hidden = {link(files["released"], files["draft"]), link(files["draft"], files["second"])}
        cls.draft_names = {FILE: {files["draft"][0]}, LINK: hidden, LOCK: {lock(draft)}}

    def tearDown(self):
        frappe.set_user("Administrator")

    def listed(self, doctype):
        try:
            return set(frappe.get_list(doctype, pluck="name", limit=0))
        except frappe.PermissionError:
            return set()

    def check(self, role, sees_released, sees_draft):
        user = user_with(role)
        frappe.set_user(user)
        for doctype in (FILE, LINK, LOCK):
            released, draft = self.released_names[doctype], self.draft_names[doctype]
            listed = self.listed(doctype)
            for names, seen in ((released, sees_released), (draft, sees_draft)):
                self.assertEqual(listed & names, names if seen else set(), (role, doctype))
                for name in names:
                    doc = frappe.get_doc(doctype, name)
                    self.assertIs(bool(frappe.has_permission(doctype, "read", doc)), seen, (role, name))
                    for right in ("write", "delete", "create", "share", "print", "email"):
                        self.assertFalse(frappe.has_permission(doctype, right, doc), (role, right, name))
        frappe.set_user("Administrator")

    def test_roles_that_read_drafts_see_every_record(self):
        for role in SEES_ALL:
            with self.subTest(role=role):
                self.check(role, True, True)

    def test_a_viewer_sees_only_records_of_released_documents(self):
        for role in SEES_RELEASED:
            with self.subTest(role=role):
                self.check(role, True, False)

    def test_suppliers_the_sync_user_and_other_users_see_nothing(self):
        for role in SEES_NOTHING:
            with self.subTest(role=role):
                self.check(role, False, False)

    def test_the_client_api_refuses_a_hidden_record(self):
        frappe.set_user(user_with("PLM Viewer"))
        from frappe.client import get

        self.assertEqual(get(FILE, self.files["released"][0])["document"], self.released_document)
        with self.assertRaises(frappe.PermissionError):
            get(FILE, self.files["draft"][0])

    def test_only_engineers_and_managers_see_the_place_of_a_checkout(self):
        from frappe.client import get

        place = {"computer": "PC-1", "folder": "C:\\Work"}
        name = next(iter(self.released_names[LOCK]))
        for role in (*SEES_ALL, *SEES_RELEASED):
            with self.subTest(role=role):
                frappe.set_user(user_with(role))
                expected = place if role in ("PLM Engineer", *SUPERVISORS) else {}
                record = get(LOCK, name)
                self.assertEqual({field: record[field] for field in place if record.get(field)}, expected)
                (row,) = frappe.get_list(LOCK, {"name": name}, ["name", *place])
                self.assertEqual({field: row[field] for field in place if row.get(field)}, expected)

    def test_a_user_permission_on_documents_applies_here_too(self):
        user = user_with("PLM Engineer", "limited")
        frappe.get_doc({"doctype": "User Permission", "user": user, "allow": DOCUMENT,
                        "for_value": self.released_document}).insert()
        frappe.set_user(user)
        ours = self.released_names[FILE] | self.draft_names[FILE]
        self.assertEqual(self.listed(FILE) & ours, {self.files["released"][0]})
        self.assertEqual(self.listed(LINK) & (self.released_names[LINK] | self.draft_names[LINK]), set())
        self.assertFalse(frappe.get_doc(FILE, self.files["second"][0]).has_permission("read"))

    def test_a_check_in_is_seen_by_its_owner_and_supervisors(self):
        owner = user_with("PLM Engineer", "owner")
        frappe.set_user(owner)
        doc = frappe.get_doc({"doctype": CHECKIN, "request_id": frappe.generate_hash(), "manifest": "{}"})
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        doc.insert(ignore_permissions=True)  # gate: allow ignore-permissions, the server writes these
        self.assertEqual(self.listed(CHECKIN), {doc.name})
        for role in (*SEES_ALL, *SEES_RELEASED, *SEES_NOTHING):
            frappe.set_user(user_with(role))
            seen = role in SUPERVISORS
            self.assertIs(doc.name in self.listed(CHECKIN), seen, role)
            self.assertIs(bool(frappe.has_permission(CHECKIN, "read", doc)), seen, role)

    def test_only_the_plm_administrator_changes_the_settings(self):
        for role in (*SEES_ALL, *SEES_RELEASED, *SEES_NOTHING):
            frappe.set_user(user_with(role))
            settings = frappe.get_single("PLM CAD Settings")
            self.assertIs(bool(settings.has_permission("write")), role == "PLM Administrator", role)
            self.assertIs(bool(settings.has_permission("read")), role in SUPERVISORS, role)

    def test_the_install_filled_the_settings(self):
        settings = frappe.get_single("PLM CAD Settings")
        self.assertEqual([row.property_name for row in settings.property_map],
                         ["PartNo", "Revision", "Description", "Material", "Finish", "Weight"])
        self.assertEqual((settings.default_unit, settings.max_file_mb, settings.bom_type, settings.step_copy,
                          settings.lowest_addin_version), ("Nos", 200, "Engineering", 1, "1.0.0"))

    def test_the_database_refuses_a_second_file_name_and_a_second_lock(self):
        with self.assertRaises(frappe.UniqueValidationError):
            cad_file("RELEASED-Site-Test.SLDPRT", "Part", document("Other"))
        with self.assertRaises(frappe.UniqueValidationError):
            lock(self.released_document)

    def test_names_that_differ_only_in_an_accent_are_two_files(self):
        names = ("Träger-site-test.sldprt", "Trager-site-test.sldprt",
                 "Maß-site-test.sldprt", "Mass-site-test.sldprt")
        made = {name: cad_file(name, "Part", document(name)) for name in names}
        for name in names:
            found = frappe.get_all(FILE, {"file_key": file_names.key(name)}, pluck="name")
            self.assertEqual(found, [made[name]])

    def test_library_parts_need_no_document_and_may_be_many(self):
        for number in (1, 2):
            frappe.get_doc({"doctype": FILE, "file_name": f"bolt-{number}-site-test.sldprt",
                            "cad_type": "Part", "is_library": 1}).insert()

    def test_a_document_in_use_cannot_be_deleted(self):
        with self.assertRaises(frappe.LinkExistsError):
            frappe.delete_doc(DOCUMENT, self.draft_document)
