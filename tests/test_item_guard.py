# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Guards on an ERPNext Item that PLM manages."""
import sys
import unittest

from tests.fake_frappe import FrappeTest, Row


class Item:
    """Stands in for an Item being saved; *before* is the stored row."""

    def __init__(self, values, before):
        self.values, self.before = values, before

    def is_new(self):
        return self.before is None

    def get(self, field):
        return self.values.get(field)

    def get_doc_before_save(self):
        return None if self.before is None else Row(self.before)

    def has_value_changed(self, field):
        return self.before is None or self.before.get(field) != self.values.get(field)


LINKED = {"plm_item_revision": "PN-1-A", "item_name": "Bracket"}


class TestItemGuard(FrappeTest):
    def setUp(self):
        super().setUp()
        sys.modules.pop("chatnext_plm.integration.guards", None)  # bind to this stub
        self.guards = self.load("integration.guards")

    def validate(self, before, **changes):
        self.guards.item_validate(Item(dict(before or {}, **changes), before))

    def test_controlled_field_cannot_be_edited(self):
        with self.assertRaises(Exception):
            self.validate(LINKED, item_name="Other")

    def test_clearing_the_link_is_refused(self):
        for empty in ("", None):
            with self.assertRaises(Exception):
                self.validate(LINKED, plm_item_revision=empty)

    def test_a_managed_item_cannot_be_renamed_or_merged_away(self):
        managed = Item(dict(LINKED), dict(LINKED))
        for merge in (False, True):
            with self.assertRaisesRegex(Exception, "cannot be renamed"):
                self.guards.item_before_rename(managed, "before_rename", "PN-1", "PN-2", merge)

    def test_a_managed_item_can_get_its_part_number_as_code(self):
        """ERPNext may have named it by a series before PLM set the code itself."""
        self.frappe.tables["PLM Item Revision"] = [{"name": "PN-1-A", "part_number": "PN-1"}]
        managed = Item(dict(LINKED), dict(LINKED))
        for merge in (False, True):
            self.guards.item_before_rename(managed, "before_rename", "STO-1", "PN-1", merge)
            with self.assertRaisesRegex(Exception, "cannot be renamed"):
                self.guards.item_before_rename(managed, "before_rename", "STO-1", "PN-1-A", merge)

    def test_a_merge_may_delete_only_the_item_it_moved(self):
        self.frappe.tables["PLM Item Revision"] = [{"name": "PN-1-A", "part_number": "PN-1"}]
        old, other = (Item(dict(LINKED, name=name), dict(LINKED)) for name in ("STO-1", "STO-2"))
        self.guards.item_before_rename(old, "before_rename", "STO-1", "PN-1", False)
        with self.assertRaisesRegex(self.frappe.ValidationError, "cannot be deleted"):
            self.guards.item_on_trash(old)  # a plain rename deletes nothing
        self.guards.item_before_rename(old, "before_rename", "STO-1", "PN-1", True)
        self.guards.item_on_trash(old)
        with self.assertRaisesRegex(self.frappe.ValidationError, "cannot be deleted"):
            self.guards.item_on_trash(other)

    def test_unmanaged_item_can_be_renamed(self):
        self.guards.item_before_rename(Item({"item_name": "Bolt"}, {}), "before_rename", "B", "C", False)

    def test_rename_is_guarded_by_a_hook(self):
        from chatnext_plm import hooks

        self.assertEqual(hooks.doc_events["Item"]["before_rename"],
                         "chatnext_plm.integration.guards.item_before_rename")

    def test_only_an_unmanaged_item_can_be_deleted(self):
        with self.assertRaisesRegex(self.frappe.ValidationError, "cannot be deleted"):
            self.guards.item_on_trash(Item(dict(LINKED), dict(LINKED)))
        self.guards.item_on_trash(Item({"item_name": "Bolt"}, {}))

    def test_unmanaged_item_stays_editable(self):
        self.validate({"item_name": "Bolt"}, item_name="Nut")


if __name__ == "__main__":
    unittest.main()
