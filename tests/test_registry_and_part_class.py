# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The PLM Extension Registry and PLM Part Class controllers (#428)."""
import sys
import types

from tests.fake_frappe import FrappeTest, Row


class TestExtensionRegistry(FrappeTest):
    def registry(self, webhooks=(), extensions=()):
        model = types.ModuleType("frappe.model.document")
        model.Document = object
        sys.modules["frappe.model.document"] = model
        module = self.load("chatnext_plm.doctype.plm_extension_registry.plm_extension_registry")
        doc = module.PLMExtensionRegistry()
        doc.webhooks, doc.extensions = list(webhooks), list(extensions)
        return doc

    def test_each_add_on_row_shows_whether_it_is_installed(self):
        self.frappe.get_installed_apps = lambda: ["frappe", "addon", "silent"]
        versions = {"addon.__version__": "1.2.0"}
        self.frappe.get_attr = versions.__getitem__
        doc = self.registry(extensions=[Row(app_name="addon"), Row(app_name="silent"),
                                        Row(app_name="gone", version="0.1")])
        doc.onload()
        self.assertEqual([(row.status, row.version) for row in doc.extensions],
                         [("Installed", "1.2.0"), ("Installed", None), ("Not Installed", None)])

    def test_saving_does_not_keep_a_status_that_was_typed_in(self):
        self.frappe.get_installed_apps = lambda: ["frappe"]
        self.frappe.get_attr = {"gone.__version__": "9.9"}.__getitem__  # left on the disk, not on this site
        doc = self.registry(extensions=[Row(app_name="gone", status="Installed", version="1.0")])
        doc.validate()
        self.assertEqual((doc.extensions[0].status, doc.extensions[0].version), ("Not Installed", None))

    def test_a_webhook_url_must_be_https_without_a_user_name(self):
        self.frappe.get_installed_apps = lambda: []
        self.registry(webhooks=[Row(idx=1, url="https://hooks.example.com/plm")]).validate()
        for url in ("http://hooks.example.com", "https://user@hooks.example.com", ""):
            with self.assertRaises(self.frappe.ValidationError, msg=url):
                self.registry(webhooks=[Row(idx=1, url=url)]).validate()


class TestPartClass(FrappeTest):
    def part_class(self, *attributes):
        nestedset = types.ModuleType("frappe.utils.nestedset")
        nestedset.NestedSet = object
        sys.modules["frappe.utils.nestedset"] = nestedset
        self.frappe.utils.escape_html = lambda text: text.replace("<", "&lt;")
        module = self.load("chatnext_plm.doctype.plm_part_class.plm_part_class")
        doc = module.PLMPartClass()
        doc.attributes = [Row(row, as_dict=lambda row=row: row) for row in attributes]
        return doc

    def test_a_loop_of_classes_ends_and_only_their_own_attributes_count(self):
        self.frappe.tables = {
            "PLM Part Class": [{"name": "A", "parent_plm_part_class": "B"}, {"name": "B", "parent_plm_part_class": "A"}],
            "PLM Part Class Attribute": [
                {"parent": part_class, "parenttype": "PLM Part Class", "attribute_name": "Of " + part_class}
                for part_class in ("A", "B", "C")]}
        rows = self.load("chatnext_plm.part_classes").schema_of("A")
        self.assertEqual([row["attribute_name"] for row in rows], ["Of B", "Of A"])

    def test_a_sound_attribute_list_saves(self):
        self.part_class({"attribute_name": "Length", "attribute_type": "Float"}).validate()

    def test_the_refusal_names_every_fault_with_the_name_escaped(self):
        doc = self.part_class({"attribute_name": "<b>", "attribute_type": "Data"},
                              {"attribute_name": "<b>", "attribute_type": "Select"})
        with self.assertRaises(self.frappe.ValidationError) as refused:
            doc.validate()
        self.assertIn("listed twice", str(refused.exception))
        self.assertIn("needs options", str(refused.exception))
        self.assertNotIn("<b>", str(refused.exception).replace("<br>", ""))
