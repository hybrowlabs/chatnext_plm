# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Every extension hook, filled by the stub add-in in tests/stub_addin."""

import ast
import importlib
import pathlib
import unittest

from chatnext_plm.logic import cad, impact
from tests.fake_frappe import FrappeTest, Row
from tests.stub_addin import handlers, hooks as addin
from tests.test_eco_release_controller import ECOControllerCase

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = ROOT / "chatnext_plm"
HOOK_NAMES = sorted(name for name in vars(addin) if name.startswith("plm_"))


def install(frappe):
    """``frappe.get_hooks`` and ``get_attr`` as if the stub add-in were installed."""
    def get_hooks(name):
        value = getattr(addin, name, [])
        if isinstance(value, dict):
            return {key: [path] for key, path in value.items()}
        return value

    def get_attr(path):
        module, name = path.rsplit(".", 1)
        return getattr(importlib.import_module(module), name)

    frappe.get_hooks, frappe.get_attr = get_hooks, get_attr
    handlers.calls.clear()
    handlers.answers.clear()


class Saved(Row):
    """A document with the state it had before this save."""

    def __init__(self, before, **values):
        super().__init__(values)
        self.__dict__["before"] = before

    def get_doc_before_save(self):
        return self.__dict__["before"]


def calls(hook):
    return [c[1:] for c in handlers.calls if c[0] == hook]


class TestHooks(FrappeTest):
    def setUp(self):
        super().setUp()
        install(self.frappe)
        self.ext = self.load("extensions")

    def test_the_stub_fills_every_hook_the_app_reads(self):
        self.assertEqual(len(HOOK_NAMES), 13)
        source = "".join(p.read_text() for p in APP.rglob("*.py"))
        for name in HOOK_NAMES:
            self.assertIn('"%s"' % name, source, name)

    def test_this_app_imports_no_add_in(self):
        for path in APP.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith("tests"), path)

    def test_release_guards_refuse_with_their_reasons(self):
        doc = Saved(Row(state="In Review"), doctype="PLM Item Revision", name="P-A", state="Released")
        self.ext.validate_document(doc)
        self.assertEqual(calls("release_guard"), [("P-A",)])
        handlers.answers["release_guard"] = ["No <certificate>"]
        with self.assertRaisesRegex(self.frappe.ValidationError, "No &lt;certificate&gt;"):
            self.ext.validate_document(doc)

    def test_release_guards_run_only_on_the_release_itself(self):
        for before, state in ((None, "Draft"), (Row(state="Released"), "Released"),
                              (Row(state="Draft"), "In Review")):
            self.ext.validate_document(
                Saved(before, doctype="PLM Item Revision", name="P-A", state=state))
        self.assertEqual(calls("release_guard"), [])

    def test_bom_validators_run_on_every_save(self):
        doc = Saved(None, doctype="PLM BOM", name="BOM-P-A", state="Draft")
        self.ext.validate_document(doc)
        self.assertEqual(calls("bom_validator"), [("BOM-P-A",)])
        handlers.answers["bom_validator"] = "Too many lines"
        with self.assertRaisesRegex(self.frappe.ValidationError, "Too many lines"):
            self.ext.validate_document(doc)

    def test_each_hook_runs_for_its_own_doctype(self):
        approvals = dict(approvals=[Row(decision="Approved")])
        for doctype in ("PLM Item Revision", "PLM Document", "PLM ECO", "PLM BOM"):
            self.ext.validate_document(Saved(Row(state="Draft", approvals=[Row(decision="Pending")]),
                                             doctype=doctype, name=doctype, state="Draft", **approvals))
        self.assertEqual(calls("bom_validator"), [("PLM BOM",)])
        self.assertEqual(calls("approval_gate"), [("PLM ECO", "me@example.com")])
        self.ext.validate_document(Saved(None, doctype="PLM ECO", name="NEW", state="Draft", **approvals))
        self.assertEqual(len(calls("approval_gate")), 1)

    def test_the_refusal_lists_each_reason_whole(self):
        handlers.answers["bom_validator"] = "Too many lines"
        with self.assertRaises(self.frappe.ValidationError) as refused:
            self.ext.validate_document(Saved(None, doctype="PLM BOM", name="B", state="Draft"))
        self.assertEqual(str(refused.exception), "Too many lines")
        handlers.answers["bom_validator"] = ["Too many lines", "No drawing"]
        with self.assertRaises(self.frappe.ValidationError) as refused:
            self.ext.validate_document(Saved(None, doctype="PLM BOM", name="B", state="Draft"))
        self.assertEqual(str(refused.exception), "Too many lines<br>No drawing")

    def test_a_first_save_is_announced_but_an_adoption_is_not(self):
        doc = Saved(None, doctype="PLM Item Revision", name="P-A", state="Draft")
        self.frappe.flags["plm_adopting"] = True
        self.ext.on_update(doc)
        self.assertEqual((calls("lifecycle"), self.frappe.enqueued), ([], []))
        self.frappe.flags["plm_adopting"] = False
        self.ext.on_update(doc)
        self.assertEqual(calls("lifecycle"), [("PLM Item Revision", "P-A", None, "Draft")])

    def test_a_handler_with_nothing_to_show_adds_no_block(self):
        self.frappe.tables["PLM Item Revision"] = [{"name": "P-A"}]
        self.frappe.get_attr = lambda path: lambda *args: None
        self.assertEqual(self.ext.impact_sections(Row(name="ECO-1")), [])
        self.assertEqual(self.ext.get_form_sections("PLM Item Revision", "P-A"), [])

    def test_approval_gates_run_when_a_decision_becomes_approved(self):
        def eco(old, new):
            return Saved(Row(state="In Approval", approvals=[Row(decision=old)]), doctype="PLM ECO",
                         name="ECO-1", state="In Approval", approvals=[Row(decision=new)])

        self.ext.validate_document(eco("Pending", "Rejected"))
        self.ext.validate_document(eco("Approved", "Approved"))
        self.assertEqual(calls("approval_gate"), [])
        handlers.answers["approval_gate"] = "Training is out of date"
        with self.assertRaisesRegex(self.frappe.ValidationError, "Training"):
            self.ext.validate_document(eco("Pending", "Approved"))
        self.assertEqual(calls("approval_gate"), [("ECO-1", "me@example.com")])

    def test_a_state_change_is_announced_and_queued_for_webhooks(self):
        self.ext.on_update(Saved(Row(state="Draft"), doctype="PLM Document", name="D1", state="Released"))
        self.ext.on_update(Saved(Row(state="Draft"), doctype="PLM Document", name="D1", state="Draft"))
        self.assertEqual(calls("lifecycle"), [("PLM Document", "D1", "Draft", "Released")])
        (job,) = self.frappe.enqueued
        self.assertTrue(job["enqueue_after_commit"])
        self.ext.deliver_webhook_event(job["handler"], job["payload"])
        ((payload,),) = calls("webhook")
        self.assertEqual(payload["to_state"], "Released")

    def test_the_webhook_job_runs_only_hooked_handlers(self):
        self.ext.deliver_webhook_event("tests.stub_addin.handlers.lifecycle", {})
        self.assertEqual(handlers.calls, [])

    def test_impact_providers_reach_the_stored_summary(self):
        text = impact.format_summary({"item_count": 0, "open_work_orders": [], "stock": {},
                                      "extensions": self.ext.impact_sections(Row(name="ECO-1"))})
        self.assertIn("Certificates:\n  - 1 certificate to renew", text)

    def test_download_transformers_change_the_served_bytes(self):
        self.assertEqual(self.ext.transform_download("D1", "a.stl", b"x"), b"x [copy]")

    def test_a_cad_preview_shows_only_the_transformed_file(self):
        api = self.load("api.cad")
        self.frappe.roles = ["PLM Engineer"]
        self.frappe.tables["PLM Document"] = [{"name": "D1", "version": 1, "versions": [
            Row(version=1, file="/private/files/a.obj", checked_in_by="me@example.com")]}]
        api.cad_files.read_version_file = lambda *a: b"v 0 0 0\nv 1 0 0\nl 1 2\n"
        api.extensions.transform_download = lambda *a: b"v 0 0 0\nv 9 0 0\nl 1 2\n"
        self.assertEqual(api.get_preview("D1")["geometry"]["segments"][3], 9.0)

    def test_cad_parsers_add_a_format_and_cannot_replace_one(self):
        extra = self.ext.cad_parsers()
        preview = cad.parse("/private/files/a.XYZ", b"", extra)
        self.assertEqual((preview["summary"]["format"], preview["summary"]["segment_count"]), ("XYZ", 1))
        self.assertEqual(cad.format_of("a.stl", {"stl": None}), "STL")
        with self.assertRaises(cad.CadError):
            cad.parse("a.xyz", b"")
        boot = Row()
        self.ext.extend_bootinfo(boot)
        self.assertEqual(boot.plm_cad_extensions, ["xyz"])

    def test_abac_checks_can_only_take_access_away(self):
        permissions = self.load("permissions")
        self.frappe.roles = ["PLM Engineer"]
        doc = Row(name="P-A", state="Draft")
        self.assertTrue(permissions.item_revision_has_permission(doc, "read"))
        handlers.answers["abac"] = False
        for check in (permissions.item_revision_has_permission, permissions.bom_has_permission,
                      permissions.document_has_permission, permissions.eco_has_permission):
            self.assertFalse(check(doc, "read"))
        self.assertTrue(permissions.eco_has_permission(doc, "read", "Administrator"))
        handlers.answers["abac"] = True
        self.frappe.roles = ["PLM Viewer"]
        self.assertFalse(permissions.item_revision_has_permission(doc, "read"))

    def test_form_sections_and_ai_context_need_read_access(self):
        self.frappe.tables["PLM Item Revision"] = [{"name": "P-A"}]
        self.assertEqual(self.ext.get_form_sections("PLM Item Revision", "P-A"),
                         [{"title": "Compliance", "rows": [["Status", "Checked"], ["Note", ""]]}])
        self.assertEqual(self.ext.get_ai_context("PLM Item Revision", "P-A"),
                         [{"title": "Origin", "rows": [["Part", "P-A"]]}])
        self.frappe.denied.add(("PLM Item Revision", "read"))
        for call in (self.ext.get_form_sections, self.ext.get_ai_context):
            with self.assertRaises(self.frappe.PermissionError):
                call("PLM Item Revision", "P-A")
        with self.assertRaises(self.frappe.ValidationError):
            self.ext.get_form_sections("User", "Administrator")

    def test_sync_extensions_run_inside_the_savepoint(self):
        steps = []
        self.frappe.db.savepoint = lambda name: steps.append("savepoint")
        self.frappe.db.rollback = lambda save_point=None: steps.append("rollback")
        self.frappe.log_error = lambda **kwargs: None
        self.frappe.tables["PLM Item Revision"] = [{"name": "P-A", "erpnext_item": "P"}]
        self.frappe.tables["Item"] = [{"name": "P"}]
        jobs = self.load("sync_jobs")
        targets = []
        jobs.write_log = lambda doctype, name, result, target=None: targets.append(target)
        jobs._handlers = lambda: {"PLM Item Revision": "tests.stub_addin.handlers.webhook"}
        self.assertEqual(jobs.run_one("PLM Item Revision", "P-A"), "Synced")
        self.assertEqual(calls("sync_extension"), [("PLM Item Revision", "P-A", "P")])

        def fail(*args):
            raise RuntimeError("extension failed")

        jobs.extensions.after_sync = fail
        self.assertEqual(jobs.run_one("PLM Item Revision", "P-A"), "Failed")
        self.assertEqual(steps, ["savepoint", "savepoint", "rollback"])
        # The log names the ERPNext record of a sync that worked, and none for one that did not.
        self.assertEqual(targets, ["P", None])

    def test_a_sync_whose_erpnext_record_is_gone_logs_no_target(self):
        # Retiring a BOM keeps its link, also when somebody force-deleted the ERPNext BOM.
        # Frappe refuses a log row that links to a missing record, which would stop the job.
        self.frappe.db.savepoint = lambda name: None
        self.frappe.tables["PLM BOM"] = [{"name": "B-A", "erpnext_bom": "BOM-P-001"}]
        self.frappe.tables["BOM"] = []
        jobs = self.load("sync_jobs")
        targets = []
        jobs.write_log = lambda doctype, name, result, target=None: targets.append(target)
        jobs._handlers = lambda: {"PLM BOM": "tests.stub_addin.handlers.webhook"}
        self.assertEqual(jobs.run_one("PLM BOM", "B-A"), "Synced")
        self.assertEqual(targets, [None])


class TestEcoRelease(ECOControllerCase):
    def setUp(self):
        super().setUp()
        install(self.frappe)
        self.frappe.roles = ["PLM Manager"]
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))

    def release(self):
        self.eco()
        return self.controller.release("ECO-1")

    def test_an_eco_release_announces_the_states_it_writes_directly(self):
        self.release()
        self.assertEqual(sorted(calls("lifecycle")), [
            ("PLM Item Revision", "P-A", "Released", "Obsolete"),
            ("PLM Item Revision", "P-B", "Draft", "Released")])

    def test_a_release_guard_stops_an_eco_release_before_any_state_changes(self):
        handlers.answers["release_guard"] = "Blocked"
        with self.assertRaisesRegex(self.frappe.ValidationError, "Blocked"):
            self.release()
        self.assertEqual(self.state_of("PLM Item Revision", "P-B"), "Draft")
        self.assertEqual(self.state_of("PLM Item Revision", "P-A"), "Released")


if __name__ == "__main__":
    unittest.main()
