# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Variant Items keep their PLM values when ERPNext copies the template to them (#885)."""
import types

from tests.fake_frappe import FrappeTest, Row

REVISION = "PLM Item Revision"
STORED = {"name": "TEE-R", "variant_of": "TEE", "plm_item_revision": "TEE-R-A", "item_name": "Tee red",
          "description": "Red", "item_group": "Shirts", "stock_uom": "Nos", "disabled": 1,
          "plm_revision_label": "A", "plm_lifecycle_state": "Obsolete",
          "weight_per_unit": 0.2, "weight_uom": "Kg", "brand": "Old",
          "reorder_levels": [{"warehouse": "Stores", "warehouse_reorder_level": 0}]}
COPIED = {"item_group": "Products", "disabled": 0, "description": "Tee", "weight_per_unit": 0.0,
          "weight_uom": None, "brand": "New",
          "reorder_levels": [{"warehouse": "Stores", "warehouse_reorder_level": 5}]}


class Item(Row):
    def __init__(self, values, before=None):
        super().__init__(values)
        self.__dict__["before"] = before and Row(before)

    def set(self, field, value):
        self[field] = value

    def is_new(self):
        return self.__dict__["before"] is None

    def get_doc_before_save(self):
        return self.__dict__["before"]


class TestVariantItems(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.local = types.SimpleNamespace()
        self.revision = {"name": "TEE-R-A", "state": "Obsolete", "mass_kg": 0.2}
        self.frappe.tables = {REVISION: [self.revision]}
        self.items = self.load("integration.variant_items")
        self.template = Item({"name": "TEE", "has_variants": 1}, {"name": "TEE"})

    def copy(self, **stored):
        """What a variant holds after ERPNext wrote the template's fields on it and saved it."""
        before = dict(STORED, **stored)
        variant = Item(dict(before, **COPIED), before)
        self.items.before_validate(variant)
        self.items.on_update(variant)
        return variant

    def test_a_variant_keeps_its_plm_values_and_takes_the_others(self):
        self.items.before_validate(self.template)
        for _ in range(2):  # saving one variant does not end the save of the template
            self.assertEqual(dict(self.copy()), dict(STORED, brand="New"))

    def test_the_weight_of_a_part_without_a_mass_comes_from_the_template(self):
        self.revision["mass_kg"] = 0
        self.items.before_validate(self.template)
        variant = self.copy()
        self.assertEqual((variant.weight_per_unit, variant.item_group), (0.0, "Shirts"))

    def test_the_background_job_for_many_variants_counts_too(self):
        self.frappe.local.job = Row(method="erpnext.stock.doctype.item.item.update_variants")
        self.assertEqual(self.copy().item_group, "Shirts")
        self.frappe.local.job = Row(method="another.job")
        self.assertEqual(self.copy().item_group, "Products")

    def test_an_edit_of_the_variant_itself_is_not_changed(self):
        """integration/guards.py refuses it, with a message."""
        self.assertEqual(self.copy().item_group, "Products")
        self.items.before_validate(self.template)
        self.items.on_update(self.template)
        self.assertEqual(self.copy().item_group, "Products")

    def test_a_variant_of_another_template_is_not_changed(self):
        self.items.before_validate(self.template)
        self.assertEqual(self.copy(variant_of="CAP").item_group, "Products")

    def test_a_variant_that_plm_does_not_manage_is_left_to_erpnext(self):
        self.items.before_validate(self.template)
        self.assertEqual(self.copy(plm_item_revision=None).item_group, "Products")

    def test_a_new_variant_keeps_what_it_is_made_with(self):
        self.items.before_validate(self.template)
        variant = Item(dict(STORED))
        self.items.before_validate(variant)
        self.assertEqual(dict(variant), STORED)

    def test_the_hooks_are_set(self):
        from chatnext_plm import hooks
        for event in ("before_validate", "on_update"):
            self.assertEqual(hooks.doc_events["Item"][event], "chatnext_plm.integration.variant_items." + event)


class TestDisableObsoleteVariants(FrappeTest):
    def queued(self, state="Obsolete", **item):
        revision = {"name": "TEE-R-A", "state": state, "sync_status": "Synced", "sync_attempts": 5}
        self.frappe.tables = {REVISION: [revision], "Item": [dict(STORED, disabled=0, **item)]}
        self.load("patches.disable_obsolete_variants").execute()
        return revision["sync_status"], revision["sync_attempts"]

    def test_only_an_enabled_item_of_an_obsolete_variant_is_retried(self):
        self.assertEqual(self.queued(), ("Failed", 0))
        for change in ({"variant_of": None}, {"plm_lifecycle_state": "Released"}, {"state": "Released"}):
            with self.subTest(change):
                self.assertEqual(self.queued(**change), ("Synced", 5))
