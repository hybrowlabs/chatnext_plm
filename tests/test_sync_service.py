# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The service applies Item and BOM plans to ERPNext, and only once."""

import sys
import types
from unittest import mock

from tests.fake_frappe import FrappeTest, Row

REVISION, BOM = "PLM Item Revision", "PLM BOM"


class Record(Row):
    series = False  # "Naming Series" in Stock Settings

    def __init__(self, store, values):
        super().__init__(values)
        self.__dict__["store"] = store

    def as_dict(self):
        return dict(self)

    def insert(self, **kwargs):
        doctype = self["doctype"]
        if self.series and doctype == "Item" and not kwargs.get("set_name"):  # as ERPNext does
            self["item_code"] = "STO-ITEM-%d" % len(self.__dict__["store"][doctype])
        self.setdefault("name", kwargs.get("set_name") or self.get("item_code") or "ERP-%s-%d" % (doctype, len(self.__dict__["store"][doctype])))
        self.setdefault("creation", len(self.__dict__["store"][doctype]) + 1)
        self.__dict__["store"][doctype].append(self)

    def save(self, **kwargs):
        self.__dict__["row"].update(self)

    def submit(self):
        self["docstatus"] = 1

    def add_comment(self, kind, text):
        """The timeline is not part of these tests."""


def erpnext_copy(template, variant):
    """Stands in for ERPNext's copy: the fields that Item Variant Settings lists by default."""
    variant.update({field: value for field, value in template.items() if field in (
        "item_group", "stock_uom", "disabled", "has_batch_no", "uoms", "sales_uom", "weight_per_unit")})


class TestSyncService(FrappeTest):
    def setUp(self):
        super().setUp()
        names = "erpnext", "erpnext.controllers", "erpnext.controllers.item_variant"
        sys.modules.update({name: types.ModuleType(name) for name in names})
        sys.modules[names[-1]].copy_attributes_to_variant = erpnext_copy
        sys.modules.pop("chatnext_plm.integration.service", None)
        sys.modules.pop("chatnext_plm.integration.guards", None)
        self.frappe.tables = self.store = {
            REVISION: [self.revision("FG-A", "FG"), self.revision("RM-A", "RM", erpnext_item="RM")],
            BOM: [{"name": "B1", "item_revision": "FG-A", "state": "Released", "quantity": 1,
                   "lines": [{"component": "RM-A", "qty": 2, "uom": "Nos", "scrap_percent": 5}]}],
            "Item": [], "BOM": [], "Work Order": [],
        }
        self.frappe.db.sql = lambda *a, **k: [{"actual_qty": None}]  # no Bin yet
        self.frappe.get_doc = self.get_doc
        self.frappe.copy_doc = lambda doc: Record(self.store, doc)
        self.frappe.get_message_log = lambda: []
        self.frappe.db.savepoint = self.frappe.db.rollback = lambda *a, **k: None
        self.frappe.defaults = types.SimpleNamespace(get_user_default=lambda key: None)
        self.service = self.load("integration.service")
        # The stand-in keeps the lines inside the BOM; tests/test_bom_drift_job.py covers the comparison.
        self.load("integration.bom_drift").difference = lambda name, erp_bom: ""

    @staticmethod
    def revision(name, part, **extra):
        return dict({"name": name, "part_number": part, "revision": "A", "state": "Released",
                     "title": part, "item_group": "Products", "stock_uom": "Nos"}, **extra)

    def get_doc(self, doctype, name=None):
        if isinstance(doctype, dict):
            return Record(self.store, doctype)
        row = next(r for r in self.store[doctype] if r["name"] == name)
        record = Record(self.store, row)
        record.__dict__["row"] = row
        return record

    def status(self, doctype, name):
        return self.frappe.db.get_value(doctype, name, ["sync_status", "sync_error"], as_dict=True)

    def test_item_is_created_once_and_linked(self):
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "create")
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "noop")
        self.assertEqual([i["item_code"] for i in self.store["Item"]], ["FG"])
        self.assertEqual(self.store[REVISION][0]["erpnext_item"], "FG")
        self.assertEqual(self.status(REVISION, "FG-A").sync_status, "Synced")

    def test_a_description_that_erpnext_cleans_is_written_once(self):
        self.clean_descriptions()
        self.store[REVISION][0]["description"] = "Nut & washer"
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "create")
        self.assertEqual(self.store["Item"][0]["description"], "Nut &amp; washer")
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "noop")

    def test_a_description_that_repeats_the_title_is_not_cleaned(self):
        self.clean_descriptions()
        self.store[REVISION][0].update(title="Nut & washer", description="Nut & washer")
        self.service.sync_item_revision("FG-A")
        self.assertEqual(self.store["Item"][0]["description"], "Nut & washer")

    def test_a_part_keeps_its_number_where_items_are_named_by_a_series(self):
        with mock.patch.object(Record, "series", True):
            self.service.sync_item_revision("FG-A")
        self.assertEqual([(i["name"], i["item_code"]) for i in self.store["Item"]], [("FG", "FG")])

    def test_the_next_revision_uses_the_item_of_an_earlier_one_whatever_its_code(self):
        self.store["Item"].append({"name": "STO-1", "item_code": "STO-1", "stock_uom": "Nos"})
        self.store[REVISION] += [
            self.revision("FG-0", "FG", state="Obsolete", erpnext_item="deleted since"),
            self.revision("FG-1", "FG", state="Obsolete", erpnext_item="STO-1")]
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "update")
        [item] = self.store["Item"]
        self.assertEqual((item["item_code"], item["plm_item_revision"]), ("STO-1", "FG-A"))
        self.assertEqual(self.store[REVISION][0]["erpnext_item"], "STO-1")
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "noop")

    def test_a_variant_points_to_the_item_of_its_template_whatever_its_code(self):
        self.add_template_and_variant()
        self.store["Item"].append({"name": "STO-1", "item_code": "STO-1", "stock_uom": "Nos"})
        self.store[REVISION][-2]["erpnext_item"] = "STO-1"
        self.service.sync_item_revision("TEE-R-L-A")
        self.assertEqual(self.store["Item"][1]["variant_of"], "STO-1")

    def add_template_and_variant(self):
        self.store[REVISION] += [
            self.revision("TEE-A", "TEE", is_template=1, attributes="Colour\nSize"),
            self.revision("TEE-R-L-A", "TEE-R-L", variant_of="TEE",
                          attribute_values='{"Colour": "Red", "Size": "L"}')]

    def test_template_and_variant_become_erpnext_template_and_variant(self):
        self.add_template_and_variant()
        self.service.sync_item_revision("TEE-A")
        self.service.sync_item_revision("TEE-R-L-A")
        template, variant = self.store["Item"]
        self.assertEqual(template["has_variants"], 1)
        self.assertEqual(template["attributes"], [{"attribute": "Colour"}, {"attribute": "Size"}])
        self.assertEqual(variant["variant_of"], "TEE")
        self.assertEqual(variant["attributes"], [{"attribute": "Colour", "attribute_value": "Red"},
                                                 {"attribute": "Size", "attribute_value": "L"}])
        self.assertEqual(self.service.sync_item_revision("TEE-A")["action"], "noop")
        self.assertEqual(self.service.sync_item_revision("TEE-R-L-A")["action"], "noop")

    def test_a_new_variant_starts_with_the_fields_of_its_template_and_its_own_plm_values(self):
        for unit, uoms, sales_uom in (("Nos", [{"uom": "Box", "conversion_factor": 12}], "Box"), ("Kg", [], None)):
            with self.subTest(unit):
                self.store["Item"].clear()
                del self.store[REVISION][2:]
                self.add_template_and_variant()
                self.store[REVISION][-1].update(item_group="Shirts", stock_uom=unit)
                self.service.sync_item_revision("TEE-A")
                self.store["Item"][0].update(has_batch_no=1, disabled=1, weight_per_unit=0.3, sales_uom="Box",
                                             uoms=[{"uom": "Box", "conversion_factor": 12}])
                self.service.sync_item_revision("TEE-R-L-A")
                variant = self.store["Item"][1]
                self.assertEqual([variant[f] for f in ("has_batch_no", "weight_per_unit", "uoms", "sales_uom")],
                                 [1, 0.3, uoms, sales_uom])
                self.assertEqual([variant[f] for f in ("item_code", "item_group", "stock_uom", "disabled")],
                                 ["TEE-R-L", "Shirts", unit, 0])
                self.assertEqual(len(variant["attributes"]), 2)

    def test_a_variant_item_that_exists_is_not_filled_from_the_template_again(self):
        self.add_template_and_variant()
        self.service.sync_item_revision("TEE-A")
        self.service.sync_item_revision("TEE-R-L-A")
        self.store["Item"][0]["has_batch_no"] = 1
        self.store[REVISION][-1]["title"] = "Red tee"
        self.assertEqual(self.service.sync_item_revision("TEE-R-L-A")["action"], "update")
        self.assertNotIn("has_batch_no", self.store["Item"][1])

    def test_a_template_that_cannot_be_saved_does_not_mark_later_variants_as_copies(self):
        self.add_template_and_variant()
        self.service.sync_item_revision("TEE-A")
        template = self.store[REVISION][-2]
        flag = self.service.TEMPLATE_FLAG

        def refused(record, **kwargs):  # after the before_validate hook of the template has run
            self.frappe.flags[flag] = "TEE"
            raise self.frappe.ValidationError
        for change, sync in (({"title": "Tee shirt"}, self.service.sync_item_revision),
                             ({"state": "Obsolete"}, self.service.obsolete_item_revision)):
            template.update(change)
            with self.subTest(change), mock.patch.object(Record, "save", refused):
                with self.assertRaises(self.frappe.ValidationError):
                    sync("TEE-A")
                self.assertIsNone(self.frappe.flags[flag])

    def test_a_variant_waits_for_its_template_item(self):
        self.add_template_and_variant()
        self.assertEqual(self.service.sync_item_revision("TEE-R-L-A")["action"], "blocked")
        self.assertEqual(self.store["Item"], [])
        self.assertIn("Template", self.status(REVISION, "TEE-R-L-A").sync_error)

    def test_attribute_rows_are_not_rewritten_on_an_existing_item(self):
        self.add_template_and_variant()
        self.service.sync_item_revision("TEE-A")
        self.store[REVISION][-2]["title"] = "Tee shirt"
        result = self.service.sync_item_revision("TEE-A")
        self.assertEqual(result["action"], "update")
        self.assertNotIn("attributes", result["values"])
        self.assertNotIn("has_variants", result["values"])

    def test_an_item_plm_does_not_manage_is_left_alone(self):
        self.store["Item"].append({"name": "FG", "item_code": "FG", "description": "Hand made"})
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "blocked")
        self.assertEqual(self.store["Item"], [{"name": "FG", "item_code": "FG", "description": "Hand made"}])
        self.assertEqual(self.status(REVISION, "FG-A").sync_status, "Failed")

    def test_an_item_with_either_plm_mark_is_managed(self):
        for mark in ("plm_item_revision", "plm_lifecycle_state"):
            with self.subTest(mark):
                self.setUp()
                self.store["Item"].append({"name": "FG", "item_code": "FG", "stock_uom": "Nos", mark: "x"})
                self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "update")

    def test_an_item_that_was_deleted_is_made_again(self):
        self.store[REVISION][0]["erpnext_item"] = "GONE"
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "create")
        self.assertEqual(self.store[REVISION][0]["erpnext_item"], "FG")

    def test_another_unit_is_refused_and_the_item_is_left_as_it_is(self):
        item = {"name": "FG", "item_code": "FG", "stock_uom": "Kg", "plm_item_revision": "FG-0"}
        self.store["Item"].append(dict(item))
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "blocked")
        self.assertEqual(self.store["Item"], [item])
        self.assertIn("Stock UOM cannot change", self.status(REVISION, "FG-A").sync_error)

    def test_a_variant_that_has_its_item_does_not_wait_for_the_template(self):
        self.add_template_and_variant()
        self.store["Item"].append({"name": "TEE-R-L", "item_code": "TEE-R-L", "stock_uom": "Nos",
                                   "variant_of": "TEE", "plm_item_revision": "TEE-R-L-0"})
        self.assertEqual(self.service.sync_item_revision("TEE-R-L-A")["action"], "update")

    def test_a_cancelled_bom_is_made_again(self):
        self.service.sync_item_revision("FG-A")
        self.service.sync_bom("B1")
        self.store["BOM"][0]["docstatus"] = 2
        self.assertEqual(self.service.sync_bom("B1")["action"], "create")
        self.assertEqual(self.store[BOM][0]["erpnext_bom"], self.store["BOM"][1]["name"])

    def test_the_unit_of_the_item_counts_where_a_line_names_none(self):
        self.store["Item"] = [{"name": "I-N", "stock_uom": "Nos"}, {"name": "I-K", "stock_uom": "Kg"}]
        self.store["UOM"] = [{"name": "Nos", "must_be_whole_number": 1}, {"name": "Kg"}]
        whole = self.service.takes_whole_numbers
        self.assertEqual([whole(None, "I-N"), whole(None, "I-K"), whole("Kg", "I-N")], [True, False, False])

    def test_bom_waits_for_the_parent_item(self):
        self.assertEqual(self.service.sync_bom("B1")["action"], "blocked")
        self.assertEqual(self.store["BOM"], [])
        self.assertIn("Parent item", self.status(BOM, "B1").sync_error)

    def test_bom_is_submitted_once_with_resolved_lines(self):
        self.service.sync_item_revision("FG-A")
        self.assertEqual(self.service.sync_released_boms(["B1"])["B1"]["action"], "create")
        self.assertEqual(self.service.sync_bom("B1")["action"], "noop")
        (bom,) = self.store["BOM"]
        self.assertEqual((bom["item"], bom["docstatus"], bom["plm_bom"]), ("FG", 1, "B1"))
        self.assertEqual([(l["item_code"], l["qty"], l["plm_scrap_percent"]) for l in bom["items"]],
                         [("RM", 2.0, 5.0)])
        self.assertEqual(self.store[BOM][0]["erpnext_bom"], bom["name"])

    def test_a_phantom_line_is_a_phantom_in_erpnext_if_its_item_has_a_bom(self):
        self.service.sync_item_revision("FG-A")
        self.store["Item"].append({"name": "RM"})
        self.store[BOM][0]["lines"][0]["is_phantom"] = 1
        for default_bom, phantom in ((None, None), ("BOM-RM", 1)):
            self.store["Item"][-1]["default_bom"] = default_bom
            self.store["BOM"].clear()
            self.assertEqual(self.service.sync_bom("B1")["action"], "create")
            self.assertEqual(self.store["BOM"][0]["items"][0].get("is_phantom_item"), phantom)

    def test_a_bom_is_made_in_the_company_of_its_plant_or_else_of_its_part(self):
        self.store["Company"] = [{"name": "North", "default_currency": "SEK"},
                                 {"name": "South", "default_currency": "INR"}]
        self.store["Warehouse"] = [{"name": "Line 2", "company": "South"}]
        part, plm_bom = self.store[REVISION][0], self.store[BOM][0]
        self.service.sync_item_revision("FG-A")
        for company, plant, wanted in ((None, None, (None, None)), ("North", None, ("North", "SEK")),
                                       (None, "Line 2", ("South", "INR")), ("North", "Line 2", ("South", "INR"))):
            with self.subTest(company=company, plant=plant):
                part["company"], plm_bom["plant"], plm_bom["erpnext_bom"] = company, plant, None
                self.service.sync_bom("B1")
                made = self.store["BOM"][-1]
                self.assertEqual((made.get("company"), made.get("currency")), wanted)
                # Without a company the keys stay away, so that Frappe fills in the default.
                self.assertEqual("company" in made, bool(wanted[0]))

    def two_companies(self, part_company=None, components=(), rate=0.5):
        """Gate (USD) is the default company, North uses EUR; components are (Item, currency of its BOM)."""
        self.store["Company"] = [{"name": "Gate", "default_currency": "USD"},
                                 {"name": "North", "default_currency": "EUR"}]
        self.frappe.defaults = types.SimpleNamespace(get_user_default=lambda key: "Gate")
        utils, self.rates = types.ModuleType("erpnext.setup.utils"), []
        utils.get_exchange_rate = lambda *pair, args: self.rates.append((*pair, args)) or rate
        patcher = mock.patch.dict(sys.modules, {
            "erpnext": types.ModuleType("erpnext"), "erpnext.setup": types.ModuleType("erpnext.setup"),
            "erpnext.setup.utils": utils})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.service.sync_item_revision("FG-A")
        self.store[REVISION][0]["company"] = part_company
        self.store[BOM][0]["lines"] = [{"component": item, "component_type": "Item", "qty": 1}
                                       for item, _ in components] or self.store[BOM][0]["lines"]
        for item, currency in components:
            self.store["Item"].append({"name": item, "default_bom": currency and "BOM-" + item})
            self.store["BOM"].append({"name": "BOM-" + item, "item": item, "currency": currency, "docstatus": 1})

    def money(self):
        self.assertEqual(self.service.sync_bom("B1")["action"], "create")
        made = self.store["BOM"][-1]
        return made.get("company"), made.get("currency"), made.get("conversion_rate")

    def test_a_bom_takes_the_currency_of_the_boms_of_its_components(self):
        for company, currency, wanted in (("North", "USD", ("North", "USD", 0.5)), (None, "EUR", (None, "EUR", 0.5)),
                                          ("North", "EUR", ("North", "EUR", None)), (None, "USD", (None, "USD", None))):
            with self.subTest(company=company, currency=currency):
                self.setUp()
                self.two_companies(company, [("SUB", currency), ("BOLT", None)])
                self.assertEqual(self.money(), wanted)
        self.setUp()
        self.two_companies("North", [("SUB", "USD")])
        self.money()
        self.assertEqual(self.rates, [("USD", "EUR", "for_buying")])

    def assert_refused(self, *words):
        """Nothing is made, the old default stays, and the status names the reason."""
        before = [dict(bom) for bom in self.store["BOM"]]
        self.assertEqual(self.service.sync_bom("B1")["action"], "blocked")
        self.assertEqual(self.store["BOM"], before)
        status = self.status(BOM, "B1")
        self.assertEqual(status.sync_status, "Failed")
        for word in words:
            self.assertIn(word, status.sync_error)

    def test_components_in_different_currencies_stop_the_sync(self):
        self.two_companies("North", [("SUB", "USD"), ("SUB-2", "EUR")])
        self.assert_refused("different currencies: SUB (USD), SUB-2 (EUR).", "then retry")

    def test_a_missing_exchange_rate_stops_the_sync(self):
        self.two_companies("North", [("SUB", "USD")], rate=0.0)
        self.assert_refused("no exchange rate from USD to EUR")

    def used_bom(self, **line):
        self.store[BOM].append({"name": "B0", "item_revision": "FG-0", "state": "Obsolete"})
        self.store["BOM"].append({"name": "OLD", "item": "FG", "is_default": 1, "is_active": 1, "docstatus": 1,
                                  "plm_bom": "B0", "company": "Gate", "currency": "USD"})
        self.store["BOM Item"] = [dict({"parent": "TOP", "parenttype": "BOM", "bom_no": "OLD", "docstatus": 1}, **line)]
        self.store["BOM Update Log"] = []
        self.frappe.db.savepoint = lambda name: None

    def test_the_next_bom_keeps_the_company_of_one_that_other_boms_use(self):
        self.two_companies("North")
        self.used_bom()
        self.assertEqual(self.money(), ("Gate", "USD", None))
        self.assertEqual(len(self.replacements()), 1)

    def test_a_bom_that_no_other_uses_makes_way_for_the_company_of_the_part(self):
        self.two_companies("North")
        self.used_bom(docstatus=2)
        self.assertEqual(self.money(), ("North", "EUR", None))

    def test_a_used_bom_and_components_in_different_currencies_stop_the_sync(self):
        self.two_companies("North", [("SUB", "EUR")])
        self.used_bom()
        self.assert_refused("use OLD in USD", "SUB (EUR)")

    def test_a_plant_bom_ignores_the_used_bom_for_all_plants(self):
        self.two_companies()
        self.used_bom()
        self.store["Warehouse"] = [{"name": "Line 2", "company": "North"}]
        self.store[BOM][0]["plant"] = "Line 2"
        self.assertEqual(self.money(), ("North", "EUR", None))

    def test_an_item_with_the_name_of_a_revision_stays_that_item(self):
        self.store[REVISION][0]["erpnext_item"] = "FG"
        self.store["Item"] += [{"name": "RM"}, {"name": "RM-A"}]
        self.store[BOM][0]["lines"] = [{"component": "RM-A", "component_type": "Item", "qty": 2},
                                       {"component": "RM-A", "component_type": REVISION, "qty": 3}]
        self.assertEqual(self.service.sync_bom("B1")["action"], "create")
        self.assertEqual([(i["item_code"], i["qty"]) for i in self.store["BOM"][0]["items"]],
                         [("RM-A", 2.0), ("RM", 3.0)])

    def stock_component(self, general=None, **item):
        """RM as an Item stocked in Kg, and ERPNext's general conversion to it."""
        self.store["Item"].append(dict({"name": "RM", "stock_uom": "Kg", "is_stock_item": 1}, **item))
        module = types.ModuleType("erpnext.stock.doctype.item.item")
        module.get_uom_conv_factor = lambda uom, stock_uom: general
        parts = module.__name__.split(".")
        stubs = {".".join(parts[:i]): types.ModuleType(parts[i - 1]) for i in range(1, len(parts))}
        patcher = mock.patch.dict(sys.modules, {**stubs, module.__name__: module})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.service.sync_item_revision("FG-A")

    def factor(self):
        self.assertEqual(self.service.sync_bom("B1")["action"], "create")
        return self.store["BOM"][0]["items"][0]["conversion_factor"]

    def own_unit(self, parent, factor):
        self.store.setdefault("UOM Conversion Detail", []).append(
            {"parenttype": "Item", "parent": parent, "uom": "Nos", "conversion_factor": factor})

    def test_a_line_erpnext_cannot_convert_stops_the_sync_until_it_can(self):
        self.stock_component()
        self.assertEqual(self.service.sync_bom("B1")["action"], "blocked")
        self.assertEqual(self.store["BOM"], [])
        self.assertIn("RM from Nos to Kg", self.status(BOM, "B1").sync_error)
        self.own_unit("RM", 0.5)
        self.assertEqual(self.factor(), 0.5)

    def test_the_units_of_the_item_come_before_the_general_ones(self):
        self.stock_component(general=3.0)
        self.assertEqual(self.service.unit_conversion("Nos", "RM"), (3.0, "Kg"))
        self.own_unit("RM", 0.5)
        self.assertEqual(self.factor(), 0.5)

    def test_a_variant_uses_the_units_of_a_template_stocked_alike(self):
        self.stock_component(variant_of="T")
        self.own_unit("T", 0.5)
        template = {"name": "T", "stock_uom": "Gram"}
        self.store["Item"].append(template)
        self.assertEqual(self.service.unit_conversion("Nos", "RM"), (None, "Kg"))
        template["stock_uom"] = "Kg"
        self.assertEqual(self.factor(), 0.5)

    def test_the_units_of_a_variant_come_before_those_of_its_template(self):
        self.stock_component(variant_of="T")
        self.store["Item"].append({"name": "T", "stock_uom": "Kg"})
        self.own_unit("T", 2.0)
        self.own_unit("RM", 0.5)
        self.assertEqual(self.factor(), 0.5)

    def test_an_item_without_stock_needs_no_conversion(self):
        self.stock_component(is_stock_item=0)
        self.assertEqual(self.factor(), 1.0)

    def test_adjust_qty_rounds_up_for_whole_number_units(self):
        self.store["UOM"] = [{"name": "Nos", "must_be_whole_number": 1}]
        self.frappe.singles[("PLM Settings", "scrap_sync_mode")] = "Adjust Qty"
        self.service.sync_item_revision("FG-A")
        self.service.sync_bom("B1")
        self.assertEqual(self.store["BOM"][0]["items"][0]["qty"], 3.0)

    def test_a_new_bom_retires_the_previous_default(self):
        self.service.sync_item_revision("FG-A")
        self.store["BOM"].append({"name": "OLD", "item": "FG", "is_default": 1, "is_active": 1,
                                  "docstatus": 1, "plm_bom": "B0"})
        self.service.sync_bom("B1")
        old = self.store["BOM"][0]
        self.assertEqual((old["is_default"], old["is_active"]), (0, 0))

    def test_an_open_subcontracting_order_keeps_the_previous_bom_active(self):
        self.store["Subcontracting Order"] = [{"name": "SC-1", "docstatus": 1, "status": "Open"}]
        self.store["Subcontracting Order Item"] = [{"parent": "SC-1", "bom": "OLD", "docstatus": 1}]
        self.release_over_an_old_bom(bom_no=None)
        self.assertEqual((self.store["BOM"][0]["is_default"], self.store["BOM"][0]["is_active"]), (0, 1))

    def release_over_an_old_bom(self, **parent_line):
        self.service.sync_item_revision("FG-A")
        self.store[BOM].append({"name": "B0", "item_revision": "FG-0", "state": "Obsolete"})
        self.store["BOM"].append({"name": "OLD", "item": "FG", "is_default": 1, "is_active": 1,
                                  "docstatus": 1, "plm_bom": "B0"})
        self.store["BOM Item"] = [dict({"parent": "TOP", "parenttype": "BOM", "item_code": "FG",
                                        "bom_no": "OLD", "docstatus": 1}, **parent_line)]
        self.store["BOM Update Log"] = []
        return self.service.sync_bom("B1")

    def test_the_operations_of_the_old_bom_stay_and_a_refusal_is_told(self):
        """What is taken over is tested in tests/test_production_setup.py."""
        told = []
        self.load("chatnext_plm.notifications").production_settings_left_out = (
            lambda bom, message: told.append((bom.name, message)))
        operations = [{"operation": "Weld", "time_in_mins": 30}]
        for extra in ({}, {"track_semi_finished_goods": 1}):
            with self.subTest(extra):
                self.store["BOM"][:] = [dict({
                    "name": "OLD", "item": "FG", "docstatus": 1, "plm_bom": "B0", "with_operations": 1,
                    "operations": operations}, **extra)]
                self.store[BOM][0]["erpnext_bom"] = None
                self.release_over_an_old_bom()
                new = self.frappe.db.get_value("BOM", self.store[BOM][0]["erpnext_bom"], "operations")
                self.assertEqual(new, None if extra else operations)
        [(name, message)] = told
        self.assertEqual(name, "B1")
        self.assertIn("without the operations and other production settings of OLD", message)

    def replacements(self):
        return [(d["update_type"], d["current_bom"], d["new_bom"], d["docstatus"])
                for d in self.store["BOM Update Log"]]

    def test_the_boms_above_move_to_the_new_bom(self):
        self.assertEqual(self.release_over_an_old_bom()["action"], "create")
        new = self.store[BOM][0]["erpnext_bom"]
        self.assertEqual(self.replacements(), [("Replace BOM", "OLD", new, 1)])
        self.assertEqual(self.status(BOM, "B1").sync_status, "Synced")

    def test_the_subcontracting_bom_of_the_part_moves_too(self):
        self.store["Subcontracting BOM"] = [{"name": "SB-1", "finished_good_bom": "OLD", "is_active": 1}]
        self.release_over_an_old_bom()
        self.assertEqual(self.store["Subcontracting BOM"][0]["finished_good_bom"], self.store[BOM][0]["erpnext_bom"])

    def test_nothing_is_replaced_when_no_submitted_bom_uses_the_old_one(self):
        for line in ({"bom_no": None}, {"docstatus": 2}, {"parenttype": "Other"}):
            with self.subTest(line):
                self.setUp()
                self.release_over_an_old_bom(**line)
                self.assertEqual(self.replacements(), [])

    def test_a_bom_of_another_plant_or_made_by_hand_is_left_in_use(self):
        for field, value in (("plant", "Pune"), ("plm_bom", None)):
            with self.subTest(field):
                self.setUp()
                self.release_over_an_old_bom(bom_no="OTHER")
                self.store[BOM].append({"name": "B9", "plant": "Pune"})
                self.store["BOM"].append(
                    {"name": "OTHER", "item": "FG", "docstatus": 1, "plm_bom": "B9" if value else None})
                self.service.sync_bom("B1")
                self.assertEqual(self.replacements(), [])

    def test_a_retry_moves_the_boms_that_an_earlier_sync_left(self):
        self.release_over_an_old_bom(bom_no=None)
        self.store["BOM Item"][0]["bom_no"] = "OLD"
        self.assertEqual(self.service.sync_bom("B1")["action"], "noop")
        self.assertEqual(len(self.replacements()), 1)

    def test_the_boms_above_do_not_move_to_a_bom_that_differs(self):
        """ERPNext would refuse to cancel it then."""
        self.release_over_an_old_bom(bom_no=None)
        self.store["BOM Item"][0]["bom_no"] = "OLD"
        self.load("integration.bom_drift").difference = lambda name, erp_bom: "RM qty"
        self.assertEqual(self.service.sync_bom("B1")["action"], "blocked")
        self.assertEqual(self.replacements(), [])
        self.assertIn("differs from PLM: RM qty", self.status(BOM, "B1").sync_error)

    def test_a_bom_that_is_not_the_default_replaces_nothing(self):
        self.release_over_an_old_bom(bom_no=None)
        self.store["BOM Item"][0]["bom_no"] = "OLD"
        self.store["BOM"][-1]["is_default"] = 0
        self.service.sync_bom("B1")
        self.assertEqual(self.replacements(), [])

    def test_a_refused_replacement_keeps_the_new_bom_and_is_reported(self):
        def refuse(record, **kwargs):
            if record["doctype"] == "BOM Update Log":
                raise self.frappe.ValidationError("Amend <b>TOP</b>")
            return insert(record, **kwargs)
        insert, self.frappe.utils.strip_html = Record.insert, lambda text: text.replace("<b>", "").replace("</b>", "")
        with mock.patch.object(Record, "insert", refuse):
            result = self.release_over_an_old_bom()
        self.assertEqual(result["action"], "blocked")
        status = self.status(BOM, "B1")
        self.assertEqual(status.sync_status, "Failed")
        self.assertIn("replaced BOM OLD: Amend TOP", status.sync_error)
        self.assertTrue(self.store[BOM][0]["erpnext_bom"])
