# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Only the supplier can acknowledge a share, and only what was shared with them."""

import json
import pathlib
import sys
import types
import unittest

from tests.fake_frappe import FrappeTest, Row

CONTROLLER = "chatnext_plm.doctype.plm_supplier_share.plm_supplier_share"


class TestShareIntegrity(FrappeTest):
    def setUp(self):
        super().setUp()

        class Document(Row):
            def get_doc_before_save(self):
                return self.get("_before")

        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = Document
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.frappe.utils.today = lambda: "2026-01-20"
        self.frappe.tables["roles"] = {"s@example.com": ["PLM Supplier"],
                                       "other@example.com": ["PLM Supplier"],
                                       "staff@example.com": ["PLM Engineer"]}
        self.frappe.tables["PLM Item Revision"] = [
            {"name": name, "state": state} for name, state in (
                ("P-A", "Released"), ("P-B", "Released"), ("P-C", "Draft"), ("P-0", "Obsolete"))]
        self.cls = self.load(CONTROLLER).PLMSupplierShare

    def share(self, **changes):
        saved = Row(user="s@example.com", item_revision="P-A", shared_on="2026-01-01",
                    acknowledged=1, acknowledged_on="2026-01-02 00:00:00")
        return self.cls(dict(saved, _before=saved, **changes))

    def ack(self, doc):
        doc.validate()
        return doc.acknowledged, doc.acknowledged_on, doc.shared_on

    def test_a_new_share_starts_unacknowledged(self):
        doc = self.share()
        doc["_before"] = None
        self.assertEqual(self.ack(doc), (0, None, "2026-01-20"))

    def test_a_save_cannot_set_or_clear_the_acknowledgement(self):
        kept = (1, "2026-01-02 00:00:00", "2026-01-01")
        self.assertEqual(self.ack(self.share(acknowledged=0, acknowledged_on=None,
                                             shared_on="2020-01-01")), kept)
        doc = self.share()
        doc["_before"] = Row(doc["_before"], acknowledged=0, acknowledged_on=None)
        self.assertEqual(self.ack(doc), (0, None, "2026-01-01"))

    def test_sharing_something_else_needs_a_new_acknowledgement(self):
        for change in ({"item_revision": "P-B"}, {"user": "other@example.com"}):
            self.assertEqual(self.ack(self.share(**change)), (0, None, "2026-01-20"), change)

    def test_only_a_supplier_can_be_given_a_share(self):
        new = self.share(user="staff@example.com")
        new["_before"] = None
        for doc in (new, self.share(user="staff@example.com")):
            with self.assertRaises(self.frappe.ValidationError):
                doc.validate()

    def test_only_a_released_revision_can_be_shared(self):
        for revision in ("P-C", "P-0"):
            new = self.share(item_revision=revision)
            new["_before"] = None
            for doc in (new, self.share(item_revision=revision)):
                with self.assertRaisesRegex(self.frappe.ValidationError, "^Only a Released revision can be shared$"):
                    doc.validate()

    def test_a_share_stays_editable_after_its_revision_is_replaced(self):
        self.frappe.tables["PLM Item Revision"][0]["state"] = "Obsolete"
        self.assertEqual(self.ack(self.share(notes="kept")), (1, "2026-01-02 00:00:00", "2026-01-01"))

    def test_a_part_is_shared_with_a_supplier_only_once(self):
        self.frappe.tables["PLM Supplier Share"] = [
            {"name": "SH-1", "user": "s@example.com", "item_revision": "P-A"}]
        again = self.share(name="SH-2")
        again["_before"] = None
        moved = self.share(name="SH-2")
        moved["_before"] = Row(moved["_before"], item_revision="P-B")
        for doc in (again, moved):
            with self.assertRaises(self.frappe.ValidationError):
                doc.validate()
        self.share(name="SH-1").validate()
        other = self.share(name="SH-2", user="other@example.com")
        other["_before"] = None
        other.validate()

    def test_two_shares_at_the_same_moment_meet_the_unique_key(self):
        added = []
        self.frappe.db.add_unique = lambda *args: added.append(args)
        self.load(CONTROLLER).on_doctype_update()
        self.assertEqual(added, [("PLM Supplier Share", ["user", "item_revision"])])
        with self.assertRaisesRegex(self.frappe.ValidationError, "P-A is already shared with s@example.com"):
            self.share().show_unique_validation_message(Exception("Duplicate entry"))

    def test_an_existing_duplicate_stays_editable(self):
        self.frappe.tables["PLM Supplier Share"] = [
            {"name": n, "user": "s@example.com", "item_revision": "P-A"} for n in ("SH-1", "SH-2")]
        self.share(name="SH-2", notes="kept").validate()

    def test_an_old_share_stays_editable_after_the_role_is_gone(self):
        self.frappe.tables["roles"]["s@example.com"] = []
        self.share(notes="kept").validate()


class TestDuplicatesPatch(FrappeTest):
    """The key cannot be added while duplicates exist, so the patch runs before the DocTypes sync."""

    def run_patch(self, exists=True):
        self.frappe.db.table_exists = lambda doctype: exists
        deleted = []
        self.frappe.delete_doc = lambda doctype, name, **options: deleted.append(name)
        self.load("patches.remove_duplicate_shares").execute()
        return deleted

    def test_the_acknowledged_share_stays_else_the_oldest(self):
        self.frappe.tables["PLM Supplier Share"] = [
            {"name": name, "user": user, "item_revision": part, "acknowledged": acknowledged, "creation": day}
            for name, user, part, acknowledged, day in (
                ("SH-1", "s", "P-A", 0, "2026-01-01"), ("SH-2", "s", "P-A", 1, "2026-01-02"),
                ("SH-4", "s", "P-B", 0, "2026-01-04"), ("SH-3", "s", "P-B", 0, "2026-01-03"),
                ("SH-5", "t", "P-A", 0, "2026-01-05"))]
        self.assertEqual(sorted(self.run_patch()), ["SH-1", "SH-4"])

    def test_a_site_from_before_shares_is_left_alone(self):
        self.assertEqual(self.run_patch(exists=False), [])

    def test_it_runs_before_the_doctypes_sync(self):
        patches = (pathlib.Path(__file__).parents[1] / "chatnext_plm/patches.txt").read_text()
        before = patches.split("[post_model_sync]")[0]
        self.assertIn("chatnext_plm.patches.remove_duplicate_shares", before)


class TestUserMerge(FrappeTest):
    """Merging two users moves the shares of one to the other, where the unique key would stop them."""

    def rename(self, **options):
        self.frappe.tables["PLM Supplier Share"] = [
            {"name": name, "user": user, "item_revision": part, "acknowledged": acknowledged, "creation": day}
            for name, user, part, acknowledged, day in (
                ("SH-1", "old", "P-A", 0, "2026-01-01"), ("SH-2", "new", "P-A", 1, "2026-01-02"),
                ("SH-3", "old", "P-B", 0, "2026-01-03"), ("SH-4", "third", "P-B", 0, "2026-01-01"))]
        deleted = []
        self.frappe.delete_doc = lambda doctype, name, **_: deleted.append(name)
        self.load("chatnext_plm.shares").before_user_rename(None, "before_rename", "old", "new", **options)
        return deleted

    def test_only_a_part_that_both_users_have_loses_a_share(self):
        self.assertEqual(self.rename(merge=True), ["SH-1"])

    def test_a_plain_rename_deletes_nothing(self):
        self.assertEqual(self.rename(merge=False), [])

    def test_the_merge_calls_it(self):
        hooks = self.load("hooks")
        self.assertEqual(hooks.doc_events["User"], {
            "before_rename": "chatnext_plm.chatnext_plm.shares.before_user_rename"})


class TestOwnSharesOnly(FrappeTest):
    """The list condition and the record rule; hooks.py binds both to the DocType."""

    def setUp(self):
        super().setUp()
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = object
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.frappe.db.escape = lambda value: "'%s'" % value.replace("'", "\\'")
        self.frappe.tables["roles"] = {
            "s@example.com": ["PLM Supplier"], "o'neil@example.com": ["PLM Supplier"],
            "both@example.com": ["PLM Supplier", "PLM Manager"], "staff@example.com": ["PLM Manager"]}
        self.share = self.load(CONTROLLER)

    def test_a_supplier_lists_and_opens_only_their_own_shares(self):
        condition = "`tabPLM Supplier Share`.`user` = "
        self.assertEqual(self.share.permission_query_conditions("s@example.com"),
                         condition + "'s@example.com'")
        self.assertEqual(self.share.permission_query_conditions("o'neil@example.com"),
                         condition + "'o\\'neil@example.com'")
        for ptype in ("read", "write"):
            self.assertTrue(self.share.has_permission({"user": "s@example.com"}, ptype, "s@example.com"))
            self.assertFalse(self.share.has_permission({"user": "x@example.com"}, ptype, "s@example.com"))

    def test_without_a_user_the_rules_are_for_whoever_is_signed_in(self):
        self.frappe.session.user, self.frappe.roles = "s@example.com", ["PLM Supplier"]
        self.assertIn("'s@example.com'", self.share.permission_query_conditions())
        self.assertFalse(self.share.has_permission({"user": "x@example.com"}))

    def test_staff_are_not_limited(self):
        for user in ("staff@example.com", "both@example.com"):
            self.assertEqual(self.share.permission_query_conditions(user), "")
            self.assertTrue(self.share.has_permission({"user": "x@example.com"}, "read", user))


class TestSupplierSearch(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables["Has Role"] = [
            {"role": "PLM Supplier", "parenttype": "User", "parent": p}
            for p in ("a@example.com", "b@example.com", "off@example.com")]
        self.frappe.tables["User"] = [
            {"name": "a@example.com", "full_name": "Acme Buyer", "enabled": 1},
            {"name": "b@example.com", "full_name": None, "enabled": 1},
            {"name": "off@example.com", "full_name": "Gone", "enabled": 0},
            {"name": "staff@example.com", "full_name": "Acme Staff", "enabled": 1}]
        self.frappe.roles = ["PLM Document Controller"]
        self.api = self.load("api.supplier")

    def search(self, txt=""):
        return [u for u, _ in self.api.supplier_users("User", txt, "name", 0, 20, {})]

    def test_only_enabled_suppliers_are_offered(self):
        self.assertEqual(self.search(), ["a@example.com", "b@example.com"])
        self.assertEqual(self.search("acme"), ["a@example.com"])

    def test_a_start_that_is_not_a_number_is_refused(self):
        with self.assertRaisesRegex(self.frappe.ValidationError, "whole number"):
            self.api.supplier_users("User", "", "name", "x", 20, {})

    def test_it_needs_the_right_to_create_a_share(self):
        self.frappe.roles = ["PLM Supplier"]
        with self.assertRaises(self.frappe.PermissionError):
            self.search()


class TestShareWithdrawal(unittest.TestCase):
    def test_whoever_can_share_can_withdraw(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        schema = json.loads((root / "chatnext_plm/chatnext_plm/doctype/plm_supplier_share"
                             "/plm_supplier_share.json").read_text())
        creators = {row["role"] for row in schema["permissions"] if row.get("create")}
        deleters = {row["role"] for row in schema["permissions"] if row.get("delete")}
        self.assertIn("PLM Document Controller", creators)
        self.assertLessEqual(creators, deleters)
        self.assertNotIn("PLM Supplier", deleters)


if __name__ == "__main__":
    unittest.main()
