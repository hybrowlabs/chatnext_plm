# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Exercise the PLM Document controller against a minimal stub of ``frappe``."""
import copy
import datetime
import importlib
import sys
import types
import unittest

from tests.fake_frappe import notification_log


class _Throw(Exception):
    pass


class _Row(dict):
    __getattr__ = dict.get


def _install_stub(roles, user):
    frappe = types.ModuleType("frappe")
    frappe.session = types.SimpleNamespace(user=user)
    frappe.PermissionError = PermissionError
    frappe.get_roles = lambda u=None: roles
    frappe.whitelist = lambda *a, **k: (lambda fn: fn)
    frappe.get_hooks = lambda name: []
    frappe._ = lambda s: s

    def throw(msg, exc=None):
        raise (exc or _Throw)(msg)

    frappe.throw = throw
    frappe.mail = []
    frappe.locked = []
    frappe.sendmail = lambda **message: frappe.mail.append(message)
    names = {"other@example.com": "Omar Other"}
    frappe.db = types.SimpleNamespace(get_value=lambda doctype, name, field: names.get(name),
                                      get_single_value=lambda doctype, field: 0)

    # One File per path; "mine" decides whether the caller may read it.
    frappe.files = {"/files/a.pdf": True, "/files/b.pdf": True, "/private/files/theirs.pdf": False}
    frappe.get_all = lambda doctype, filters=None, pluck=None, **kw: (
        [filters["file_url"]] if filters.get("file_url") in frappe.files else [])

    def get_doc(doctype, name):
        return types.SimpleNamespace(
            owner="someone@example.com", attached_to_doctype=None, attached_to_name=None,
            get_full_path=lambda: "/nowhere", get_content=lambda encodings=None: name.encode(),
            has_permission=lambda ptype: frappe.files[name])

    frappe.get_doc = get_doc

    model = types.ModuleType("frappe.model")
    document = types.ModuleType("frappe.model.document")

    class Document:
        def __init__(self, **kw):
            self.flags = types.SimpleNamespace(plm_internal=False)
            self.versions = []
            self.saved = 0
            self.__dict__.update(kw)

        def get(self, k):
            return getattr(self, k, None)

        def append(self, name, row):
            getattr(self, name).append(_Row(row))

        def check_permission(self, ptype):
            pass

        def reload(self):
            # What the database holds, for tests that pass a record the browser altered.
            stored = getattr(frappe, "stored", {}).get(self.__dict__.get("name"), {})
            self.__dict__.update(copy.deepcopy(stored))
            if getattr(self.flags, "for_update", False):
                frappe.locked.append(self.name)

        def save(self):
            self.saved += 1

    document.Document = Document
    utils = types.ModuleType("frappe.utils")
    utils.now_datetime = lambda: "2026-01-01 00:00:00"
    utils.get_url_to_form = lambda doctype, name: "https://site/%s" % name
    frappe.utils = utils
    frappe.model = model
    model.document = document
    sys.modules.update({"frappe": frappe, "frappe.model": model,
                        "frappe.model.document": document, "frappe.utils": utils,
                        **notification_log([])})
    # ``from package import module`` reads the package attribute before sys.modules.
    sys.modules.pop("chatnext_plm.notifications", None)
    sys.modules.pop("chatnext_plm.extensions", None)
    vars(sys.modules.get("chatnext_plm", frappe)).pop("extensions", None)
    sys.modules.pop("chatnext_plm.chatnext_plm.notifications", None)
    for name in ("cad_files", "version_files"):
        sys.modules.pop("chatnext_plm.integration." + name, None)
        package = sys.modules.get("chatnext_plm.integration")
        if package and name in vars(package):
            delattr(package, name)
    sys.modules.pop("chatnext_plm.chatnext_plm.doctype.plm_document.plm_document", None)
    return importlib.import_module("chatnext_plm.chatnext_plm.doctype.plm_document.plm_document")


class TestPLMDocumentController(unittest.TestCase):
    def tearDown(self):
        for k in ("frappe", "frappe.model", "frappe.model.document", "frappe.utils",
                  *notification_log([])):
            sys.modules.pop(k, None)

    def _doc(self, mod, **kw):
        base = dict(name="PLMDOC-1", state="Draft", checked_out_by=None, versions=[], version=0)
        base.update(kw)
        return mod.PLMDocument(**base)

    def test_actions_work_on_the_stored_record_not_the_one_the_browser_sent(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        stored = dict(state="Draft", checked_out_by=None, versions=[], version=0,
                      external_visible=0)
        sys.modules["frappe"].stored = {"PLMDOC-1": stored}
        forged = dict(state="Released", external_visible=1, versions=[_Row(version=9)], version=9)
        calls = (("check_out", ()), ("check_in", ("/files/a.pdf",)), ("undo_check_out", ()))
        for action, args in calls:
            stored["checked_out_by"] = None if action == "check_out" else "eng@example.com"
            doc = self._doc(mod, __islocal=1, **forged)
            getattr(doc, action)(*args)
            self.assertNotIn("__islocal", vars(doc), action)
            self.assertEqual((doc.state, doc.external_visible), ("Draft", 0), action)
            self.assertNotIn(9, [v.version for v in doc.versions], action)

    def test_a_forged_lock_or_state_opens_no_action(self):
        mod = _install_stub(["PLM Document Controller"], "eng@example.com")
        sys.modules["frappe"].stored = {"PLMDOC-1": dict(
            state="Draft", checked_out_by="other@example.com", versions=[], version=0)}
        for action, forged in (("release", dict(checked_out_by=None, versions=[_Row(version=1)])),
                               ("make_obsolete", dict(state="Released")),
                               ("revise", dict(state="Released"))):
            doc = self._doc(mod, **forged)
            sys.modules["frappe"].has_permission = lambda *a, **k: True
            with self.assertRaises(_Throw, msg=action):
                getattr(doc, action)()
            self.assertEqual(doc.saved, 0, action)

    def test_full_cycle(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        doc = self._doc(mod)
        doc.check_out()
        self.assertEqual(doc.checked_out_by, "eng@example.com")
        self.assertEqual(doc.check_in("/files/a.pdf", "first"), 1)
        self.assertIsNone(doc.checked_out_by)
        doc.check_out()
        self.assertEqual(doc.check_in("/files/b.pdf"), 2)
        self.assertEqual(doc.file, "/files/b.pdf")
        self.assertEqual(len(doc.versions), 2)

    def test_engineer_cannot_release_controller_can(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        doc = self._doc(mod, versions=[_Row(version=1)])
        with self.assertRaises(PermissionError):
            doc.release()
        mod = _install_stub(["PLM Document Controller"], "dc@example.com")
        doc = self._doc(mod, versions=[_Row(version=1)])
        doc.release()
        self.assertEqual(doc.state, "Released")
        doc.make_obsolete()
        self.assertEqual(doc.state, "Obsolete")

    def test_only_a_draft_without_versions_can_be_deleted(self):
        mod = _install_stub(["PLM Manager"], "mgr@example.com")
        self._doc(mod).on_trash()
        for kept in (dict(versions=[_Row(version=1)]), dict(state="Released"), dict(state="Obsolete")):
            with self.assertRaisesRegex(_Throw, "can be deleted", msg=kept):
                self._doc(mod, **kept).on_trash()

    def test_a_draft_that_cannot_be_deleted_can_be_made_obsolete(self):
        mod = _install_stub(["PLM Document Controller"], "dc@example.com")
        doc = self._doc(mod, versions=[_Row(version=1)])
        with self.assertRaisesRegex(_Throw, "make it Obsolete"):
            doc.on_trash()
        doc.make_obsolete()
        self.assertEqual((doc.state, doc.saved), ("Obsolete", 1))

    def test_a_draft_that_somebody_works_on_is_not_made_obsolete(self):
        mod = _install_stub(["PLM Manager"], "mgr@example.com")
        doc = self._doc(mod, checked_out_by="eng@example.com", versions=[_Row(version=1)])
        with self.assertRaisesRegex(_Throw, "cancel its check-out"):
            doc.make_obsolete()
        self.assertEqual((doc.state, doc.saved), ("Draft", 0))

    def test_an_engineer_cannot_make_a_document_obsolete(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        doc = self._doc(mod, state="Released", versions=[_Row(version=1)])
        with self.assertRaises(PermissionError):
            doc.make_obsolete()
        self.assertEqual((doc.state, doc.saved), ("Released", 0))

    def test_a_check_out_cannot_be_taken_or_ended_by_another_engineer(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        doc = self._doc(mod, checked_out_by="other@example.com")
        for action, message in (("check_out", "Already checked out"), ("undo_check_out", "can cancel")):
            with self.assertRaisesRegex(_Throw, message):
                getattr(doc, action)()
        self.assertEqual((doc.checked_out_by, doc.saved), ("other@example.com", 0))

    def test_a_save_cannot_change_what_only_the_actions_may(self):
        mod = _install_stub(["PLM Manager"], "mgr@example.com")
        changes = dict(state="Released", checked_out_by="mgr@example.com", checked_out_on="2026-01-01",
                       version=4, file="/files/b.pdf", supersedes="PLMDOC-9")
        self.assertEqual(set(changes), set(mod.PROTECTED))
        for field, value in changes.items():
            doc = self._doc(mod, **{field: value})
            doc.get_doc_before_save = lambda: self._doc(mod)
            doc.meta = types.SimpleNamespace(get_label=str)
            with self.assertRaisesRegex(_Throw, "%s can only be changed" % field):
                doc._guard_changes()

    def test_a_checked_out_document_can_be_saved_from_its_form(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        since = datetime.datetime(2026, 12, 25, 9, 8, 12, 5000)
        doc = self._doc(mod, checked_out_on=str(since))  # the form sends a date as text
        doc.get_doc_before_save = lambda: self._doc(mod, checked_out_on=since)
        doc._guard_changes()

    def test_other_user_cannot_check_in_unless_manager(self):
        mod = _install_stub(["PLM Engineer"], "other@example.com")
        doc = self._doc(mod, checked_out_by="eng@example.com")
        with self.assertRaises(_Throw):
            doc.check_in("/files/a.pdf")
        mod = _install_stub(["PLM Manager"], "mgr@example.com")
        doc = self._doc(mod, checked_out_by="eng@example.com")
        self.assertEqual(doc.check_in("/files/a.pdf"), 1)


    def test_the_holder_is_told_when_someone_else_ends_their_check_out(self):
        for roles, act in ((["PLM Document Controller"], lambda d: d.undo_check_out()),
                           (["PLM Manager"], lambda d: d.check_in("/files/a.pdf"))):
            mod = _install_stub(roles, "other@example.com")
            doc = self._doc(mod, title="Housing", checked_out_by="eng@example.com")
            act(doc)
            self.assertIsNone(doc.checked_out_by)
            [mail] = sys.modules["frappe"].mail
            self.assertEqual(mail["recipients"], ["eng@example.com"])
            self.assertEqual((mail["reference_doctype"], mail["reference_name"]),
                             ("PLM Document", "PLMDOC-1"))
            self.assertIn("Omar Other", mail["subject"])
            self.assertIn("Housing", mail["subject"])

    def test_ending_your_own_check_out_sends_nothing(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        doc = self._doc(mod)
        doc.check_out()
        doc.undo_check_out()
        doc.check_out()
        doc.check_in("/files/a.pdf")
        self.assertEqual(sys.modules["frappe"].mail, [])

    def test_check_in_needs_a_file_the_caller_may_use(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        doc = self._doc(mod, checked_out_by="eng@example.com")
        for url in ("/files/missing.pdf", "/private/files/theirs.pdf", "notes.pdf"):
            with self.assertRaises(_Throw, msg=url):
                doc.check_in(url)
        self.assertEqual((doc.versions, doc.checked_out_by), ([], "eng@example.com"))
        self.assertEqual(doc.check_in("https://example.com/drawing.pdf"), 1)

    def _guarded(self, mod, **changes):
        row = dict(version=1, file="/files/a.pdf", checked_in_by="eng@example.com")
        before = self._doc(mod, title="t", doc_type="Other", versions=[_Row(row)])
        after = self._doc(mod, title="t", doc_type="Other", versions=[_Row(row, **changes)])
        after.get_doc_before_save = lambda: before
        after._guard_changes()

    def test_version_rows_cannot_be_edited(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        self._guarded(mod)
        for changes in ({"file": "/private/files/x.stl"}, {"checked_in_by": "o"}, {"cad_summary": "{}"}):
            with self.assertRaises(_Throw):
                self._guarded(mod, **changes)

    def test_a_released_document_is_saved_unchanged_but_not_exposed_by_an_engineer(self):
        # The database holds empty fields as None, and a form sends them as text.
        stored = dict(state="Released", title="t", description=None, external_visible=0,
                      versions=[_Row(version=1, file="/files/a.pdf", comment=None)])
        sent = dict(stored, description="", versions=[_Row(version=1, file="/files/a.pdf", comment="")])
        for role, visible, allowed in (("PLM Engineer", 0, True), ("PLM Engineer", 1, False),
                                       ("PLM Document Controller", 1, True)):
            mod = _install_stub([role], "eng@example.com")
            doc = self._doc(mod, **dict(sent, external_visible=visible))
            doc.get_doc_before_save = lambda: self._doc(mod, **stored)
            with self.subTest(role=role, visible=visible):
                if allowed:
                    doc._guard_changes()
                else:
                    with self.assertRaisesRegex(PermissionError, "can change who sees"):
                        doc._guard_changes()

    def test_a_document_without_versions_can_be_saved(self):
        mod = _install_stub(["PLM Engineer"], "eng@example.com")
        doc = self._doc(mod, versions=None)
        doc.get_doc_before_save = lambda: self._doc(mod)
        doc._guard_changes()


if __name__ == "__main__":
    unittest.main()
