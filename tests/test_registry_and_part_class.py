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
