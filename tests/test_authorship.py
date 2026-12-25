# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Whoever created a record stays its author, and a plain save cannot approve its own request."""
import json
import sys
import types
from pathlib import Path

from tests.fake_frappe import FrappeTest, Row

APP = Path(__file__).resolve().parents[1] / "chatnext_plm"
ME, OTHER = "me@example.com", "other@example.com"


class Record(Row):
    def __init__(self, before=None, **values):
        super().__init__(values)
        self.__dict__["before"] = before

    def get_doc_before_save(self):
        return self.__dict__["before"]


class TestAuthorship(FrappeTest):
    def setUp(self):
        super().setUp()
        flows = json.loads((APP / "fixtures" / "workflow.json").read_text())
        self.flows = {w["document_type"]: w for w in flows}
        self.roles = {"PLM Quality Manager", "PLM Manager"}
        self.workflow = types.ModuleType("frappe.model.workflow")
        self.workflow.get_workflow_name = lambda doctype: self.flows.get(doctype, {}).get("name")
        self.workflow.get_transitions = lambda doc: [
            t for t in self.flows[doc.doctype]["transitions"]
            if t["state"] == doc.state and t["allowed"] in self.roles]
        self.workflow.has_approval_access = lambda user, doc, t: (
            user == "Administrator" or t.get("allow_self_approval") or user != doc.get("owner"))
        sys.modules["frappe.model"] = types.ModuleType("frappe.model")
        sys.modules["frappe.model.workflow"] = self.workflow
        self.addCleanup(sys.modules.pop, "frappe.model.workflow", None)
        self.authorship = self.load("chatnext_plm.authorship")

    def save(self, doctype, old, new, owner=ME, **sent):
        before = Record(doctype=doctype, state=old, owner=owner, creation="2026-01-01")
        doc = Record(before, **dict(before, state=new, **sent))
        self.authorship.keep_author(doc)
        self.authorship.refuse_own_approval(doc)
        return doc

    def refused(self, *args, **kwargs):
        with self.assertRaises(self.frappe.PermissionError):
            self.save(*args, **kwargs)

    def test_a_save_cannot_decide_on_the_callers_own_request(self):
        self.refused("PLM ECR", "Submitted", "Approved")
        self.refused("PLM ECR", "Submitted", "Rejected")
        self.refused("PLM Item Revision", "In Review", "Released")

    def test_naming_someone_else_as_the_author_does_not_help(self):
        self.refused("PLM ECR", "Submitted", "Approved", **{"creation": "2020-01-01"})
        before = Record(doctype="PLM ECR", state="Submitted", owner=ME, creation="2026-01-01")
        doc = Record(before, doctype="PLM ECR", state="Approved", owner=OTHER, creation="2020-01-01")
        self.authorship.keep_author(doc)
        self.assertEqual((doc.owner, doc.creation), (ME, "2026-01-01"))
        with self.assertRaises(self.frappe.PermissionError):
            self.authorship.refuse_own_approval(doc)

    def test_the_author_is_checked_on_the_stored_record(self):
        before = Record(doctype="PLM ECR", state="Submitted", owner=ME)
        with self.assertRaises(self.frappe.PermissionError):
            self.authorship.refuse_own_approval(
                Record(before, doctype="PLM ECR", state="Approved", owner=OTHER))

    def test_someone_elses_request_can_be_decided(self):
        self.save("PLM ECR", "Submitted", "Approved", owner=OTHER)
        self.save("PLM Item Revision", "In Review", "Released", owner=OTHER)

    def test_steps_the_workflow_leaves_to_the_author_still_work(self):
        self.save("PLM ECR", "Submitted", "Draft")
        self.save("PLM ECR", "Submitted", "Submitted")
        self.save("PLM Item Revision", "Released", "Obsolete")

    def test_a_site_that_allows_self_approval_keeps_it(self):
        for transition in self.flows["PLM ECR"]["transitions"]:
            transition["allow_self_approval"] = 1
        self.save("PLM ECR", "Submitted", "Approved")

    def test_a_site_without_the_workflow_and_new_records_are_left_alone(self):
        self.flows = {}
        self.save("PLM ECR", "Submitted", "Approved")
        doc = Record(None, doctype="PLM ECR", state="Draft", owner=ME)
        self.authorship.keep_author(doc)
        self.authorship.refuse_own_approval(doc)
        self.assertEqual(doc.owner, ME)

    def test_administrator_is_exempt_as_in_frappe(self):
        self.frappe.session.user = "Administrator"
        self.save("PLM ECR", "Submitted", "Approved", owner="Administrator")

    def test_the_records_with_an_author_rule_are_covered_before_they_validate(self):
        from chatnext_plm import hooks

        module = "chatnext_plm.chatnext_plm.authorship."
        for doctype in ("PLM ECR", "PLM Item Revision"):
            self.assertEqual(hooks.doc_events[doctype]["before_validate"],
                             [module + "keep_author", module + "refuse_own_approval"])
        # An ECO has its own rule, which also covers the named requester.
        self.assertEqual(hooks.doc_events["PLM ECO"]["before_validate"], module + "keep_author")
