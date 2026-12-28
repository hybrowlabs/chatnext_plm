# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Run adopt_existing against a small in-memory stand-in for the database."""

import copy
import importlib
import sys
import types
import unittest
from unittest import mock


class Row(dict):
    __getattr__ = dict.get


def fake_frappe(tables):
    frappe = types.ModuleType("frappe")
    frappe.flags = {}
    frappe._ = lambda s: s
    frappe.PermissionError = PermissionError
    frappe.ValidationError = type("ValidationError", (Exception,), {})
    frappe.NameError = type("NameError", (Exception,), {})
    frappe.refuse = {}  # {name of a PLM record: the error its insert raises}
    frappe.queries = []
    frappe.local = types.SimpleNamespace(message_log=["earlier"])
    frappe.get_message_log = lambda: list(frappe.local.message_log)
    frappe.whitelist = lambda *a, **k: (lambda fn: fn)
    frappe.get_roles = lambda: ["PLM Manager"]
    frappe.inserted, frappe.updates = [], []

    def get_all(doctype, filters=None, fields=None, pluck=None, **kw):
        frappe.queries.append(doctype)
        rows = [Row(r) for r in tables.get(doctype, [])]
        for key, value in (filters or {}).items():
            allowed = value[1] if isinstance(value, list) else [value]
            rows = [r for r in rows if r.get(key) in allowed]
        return [r.get(pluck) for r in rows] if pluck else rows

    def get_doc(data):
        def insert(**kw):
            row = dict(data)
            if row["doctype"] == "PLM Item Revision":
                row["name"] = "%s-%s" % (row["part_number"], row["revision"])
            if row["name"] in frappe.refuse:
                error = frappe.refuse[row["name"]]
                frappe.local.message_log.append(str(error))
                raise error
            frappe.inserted.append(data)
            tables.setdefault(row["doctype"], []).append(row)
            doc.name = row.get("name")

        doc = types.SimpleNamespace(insert=insert)
        return doc

    def get_value(doctype, name, field):
        return next(r.get(field) for r in tables[doctype] if r.get("name") == name)

    frappe.get_all, frappe.get_doc = get_all, get_doc
    frappe.utils = types.SimpleNamespace(now_datetime=lambda: "2026-01-01 00:00:00",
                                         strip_html=lambda text: text)
    def set_value(doctype, name, values, value=None, **kw):
        values = values if isinstance(values, dict) else {values: value}
        frappe.updates.append((doctype, name, values))
        for row in tables.get(doctype, []):
            wanted = name if isinstance(name, dict) else {"name": name}
            if all(row.get(field) == value for field, value in wanted.items()):
                row.update(values)

    def savepoint(name):
        frappe.saved = copy.deepcopy(tables), len(frappe.updates)

    def rollback(save_point=None):
        if not save_point:
            return  # the tests say themselves what was committed
        tables.clear()
        tables.update(frappe.saved[0])
        del frappe.updates[frappe.saved[1]:]

    def throw(message, exc=None):
        raise (exc or frappe.ValidationError)(message)

    background = types.ModuleType("frappe.utils.background_jobs")
    frappe.jobs = set()  # ids of the jobs that are queued or running
    background.is_job_enqueued = lambda job_id: job_id in frappe.jobs
    frappe.background = background
    frappe.throw = throw
    frappe.db = types.SimpleNamespace(
        exists=lambda doctype, filters: bool(get_all(doctype, filters)), get_value=get_value, set_value=set_value, savepoint=savepoint, rollback=rollback,
        DataError=type("DataError", (Exception,), {}))
    return frappe


def erp_tables():
    item = {"item_group": "Products", "stock_uom": "Nos"}
    return {
        "Item": [dict(item, item_code="FG", disabled=0), dict(item, item_code="OLD", disabled=1)],
        "BOM": [{"name": "ERP-BOM-1", "item": "FG", "docstatus": 1, "is_active": 1,
                 "is_default": 1, "quantity": 1}],
        "BOM Item": [{"parent": "ERP-BOM-1", "parenttype": "BOM", "item_code": "BOUGHT",
                      "qty": 2, "uom": "Nos"}],
    }


def variant_tables():
    """A template that sorts after its three variants, which each have a BOM."""
    colours = ("Red", "Blue", "Green")
    unit = {"stock_uom": "Nos"}
    items = [dict(unit, item_code="V-" + c, name="V-" + c, item_group="Variants", variant_of="Z") for c in colours]
    items.append(dict(unit, item_code="Z", name="Z", item_group="Templates", has_variants=1))
    row = {"parenttype": "Item", "attribute": "Colour"}
    return {
        "Item": items,
        "Item Variant Attribute": [dict(row, parent="V-" + c, attribute_value=c) for c in colours]
        + [dict(row, parent="Z", attribute_value=None)],
        "BOM": [{"name": "BOM-V-" + c, "item": "V-" + c, "docstatus": 1, "is_active": 1, "is_default": 1, "quantity": 1}
                for c in colours],
        "BOM Item": [{"parent": "BOM-V-" + c, "parenttype": "BOM", "item_code": "BOUGHT", "qty": 2, "uom": "Nos"}
                     for c in colours],
    }


class TestAdoptApi(unittest.TestCase):
    def run_adopt(self, frappe, **kw):
        with mock.patch.dict(sys.modules, {
                "frappe": frappe, "frappe.utils.background_jobs": frappe.background}):
            for name in ("chatnext_plm.integration.adopt", "chatnext_plm.integration.guards"):
                sys.modules.pop(name, None)
            return importlib.import_module("chatnext_plm.integration.adopt").adopt_existing(**kw)

    def test_dry_run_writes_nothing(self):
        frappe = fake_frappe(erp_tables())
        result = self.run_adopt(frappe)
        self.assertEqual((result["revisions"], result["boms"]), (2, 1))
        self.assertEqual((frappe.inserted, frappe.updates), ([], []))

    def test_adopts_and_links_both_ways(self):
        frappe = fake_frappe(erp_tables())
        self.run_adopt(frappe, dry_run=0)
        states = {name: values.get("plm_lifecycle_state")
                  for dt, name, values in frappe.updates if dt == "Item"}
        self.assertEqual(states, {"FG": "Released", "OLD": "Obsolete"})
        boms = [d for d in frappe.inserted if d["doctype"] == "PLM BOM"]
        self.assertEqual(boms[0]["lines"][0]["component_type"], "Item")
        self.assertIn(("BOM", "ERP-BOM-1", {"plm_bom": "BOM-FG-A-MBOM", "plm_revision_label": "A"}),
                      frappe.updates)
        self.assertFalse(any(frappe.flags.values()))

    def test_a_phantom_line_is_a_phantom_on_both_sides(self):
        tables = erp_tables()
        tables["BOM Item"].append(dict(tables["BOM Item"][0], item_code="KIT", is_phantom_item=1))
        frappe = fake_frappe(tables)
        self.run_adopt(frappe, dry_run=0)
        (bom,) = [d for d in frappe.inserted if d["doctype"] == "PLM BOM"]
        self.assertEqual([line["is_phantom"] for line in bom["lines"]], [0, 1])
        self.assertEqual([line.get("plm_is_phantom") for line in tables["BOM Item"]], [None, 1])

    def test_only_a_released_revision_gets_a_release_time(self):
        frappe = fake_frappe(erp_tables())
        self.run_adopt(frappe, dry_run=0)
        written = {name: values for doctype, name, values in frappe.updates if doctype == "PLM Item Revision"}
        self.assertEqual(sorted((values["state"], "released_on" in values) for values in written.values()),
                         [("Obsolete", False), ("Released", True)])

    def test_a_bom_that_is_not_active_is_adopted_as_obsolete(self):
        for active, state in ((1, "Released"), (0, "Obsolete")):
            tables = erp_tables()
            tables["BOM"][0]["is_active"] = active
            self.run_adopt(fake_frappe(tables), dry_run=0)
            self.assertEqual([row["state"] for row in tables["PLM BOM"]], [state])

    def test_draft_boms_and_boms_of_other_groups_are_not_adopted(self):
        tables = erp_tables()
        bom = tables["BOM"][0]
        tables["Item"].append({"item_code": "OTHER", "item_group": "Raw", "stock_uom": "Nos", "disabled": 0})
        tables["BOM"][:0] = [dict(bom, name="ERP-DRAFT", docstatus=0), dict(bom, name="ERP-OTHER", item="OTHER")]
        line = tables["BOM Item"][0]
        tables["BOM Item"] += [dict(line, parent=name) for name in ("ERP-DRAFT", "ERP-OTHER")]
        frappe = fake_frappe(tables)
        result = self.run_adopt(frappe, dry_run=0, item_group="Products")
        self.assertEqual(result["skipped_rows"], [])
        self.assertEqual([(row["erpnext_bom"], len(row["lines"])) for row in tables["PLM BOM"]], [("ERP-BOM-1", 1)])

    def test_revisions_are_inserted_in_the_first_workflow_state(self):
        # Frappe rejects a new document that does not start there; the state is set afterwards.
        frappe = fake_frappe(erp_tables())
        self.run_adopt(frappe, dry_run=0)
        revisions = [d for d in frappe.inserted if d["doctype"] == "PLM Item Revision"]
        self.assertEqual({d["state"] for d in revisions}, {"Draft"})
        states = {name: values["state"] for dt, name, values in frappe.updates
                  if dt == "PLM Item Revision"}
        self.assertEqual(sorted(states.values()), ["Obsolete", "Released"])

    def test_a_bom_plm_refuses_is_skipped_and_the_rest_is_adopted(self):
        tables = erp_tables()
        tables["BOM"].append(dict(tables["BOM"][0], name="ERP-BOM-2", item="OLD"))
        tables["BOM Item"].append(dict(tables["BOM Item"][0], parent="ERP-BOM-2"))
        frappe = fake_frappe(tables)
        reason = "BOM cycle detected: FG-A -> OLD-A -> FG-A"
        frappe.refuse = {"BOM-FG-A-MBOM": frappe.ValidationError(reason)}
        result = self.run_adopt(frappe, dry_run=0)
        self.assertEqual((result["revisions"], result["boms"], result["skipped"]), (2, 1, 1))
        self.assertEqual(result["skipped_rows"],
                         [{"doctype": "BOM", "name": "ERP-BOM-1", "cause": "refused", "reason": reason}])
        self.assertEqual([b.get("plm_bom") for b in tables["BOM"]], [None, "BOM-OLD-A-MBOM"])
        self.assertEqual(frappe.local.message_log, ["earlier"])

    def test_an_item_plm_refuses_keeps_no_link_to_plm(self):
        for kind in ("NameError", "DataError"):
            with self.subTest(kind=kind):
                frappe = fake_frappe(erp_tables())
                error = getattr(frappe, kind, None) or getattr(frappe.db, kind)
                frappe.refuse = {"FG-A": error(), "BOM-FG-A-MBOM": frappe.ValidationError("Could not find FG-A")}
                result = self.run_adopt(frappe, dry_run=0)
                self.assertEqual((result["revisions"], result["boms"], result["skipped"]), (1, 0, 2))
                self.assertEqual(result["skipped_rows"][0]["reason"], kind)
                self.assertEqual([name for doctype, name, _values in frappe.updates if doctype == "Item"], ["OLD"])

    def test_a_record_refused_after_its_insert_is_taken_back(self):
        tables = erp_tables()
        frappe = fake_frappe(tables)
        frappe.refuse = {"BOM-FG-A-MBOM": frappe.ValidationError("Could not find FG-A")}
        write = frappe.db.set_value

        def set_value(doctype, name, values, **kw):
            if (doctype, name) == ("Item", "FG"):
                raise frappe.db.DataError("Data too long")
            write(doctype, name, values, **kw)

        frappe.db.set_value = set_value
        result = self.run_adopt(frappe, dry_run=0)
        self.assertEqual(result["revisions"], 1)
        self.assertIn({"doctype": "Item", "name": "FG", "cause": "refused", "reason": "Data too long"}, result["skipped_rows"])
        self.assertEqual([r["name"] for r in tables["PLM Item Revision"]], ["OLD-A"])
        self.assertNotIn("FG-A", [name for _doctype, name, _values in frappe.updates])

    def test_an_error_that_is_not_a_refusal_still_stops_the_run(self):
        frappe = fake_frappe(erp_tables())
        frappe.refuse = {"FG-A": RuntimeError("Lost connection")}
        with self.assertRaises(RuntimeError):
            self.run_adopt(frappe, dry_run=0)
        self.assertFalse(any(frappe.flags.values()))

    def test_the_lines_of_all_boms_are_read_together(self):
        tables = erp_tables()
        tables["BOM"] += [dict(tables["BOM"][0], name="ERP-BOM-%d" % n) for n in range(2, 9)]
        frappe = fake_frappe(tables)
        self.run_adopt(frappe)
        self.assertEqual(frappe.queries.count("BOM Item"), 1)

    def test_it_does_not_write_beside_a_background_run(self):
        frappe = fake_frappe(erp_tables())
        frappe.jobs.add("plm_adopt_catalogue")
        with self.assertRaisesRegex(frappe.ValidationError, "still running"):
            self.run_adopt(frappe, dry_run=0)
        self.assertEqual(frappe.inserted, [])
        self.assertEqual(self.run_adopt(frappe)["revisions"], 2)  # a preview may

    def test_a_template_and_its_variants_are_adopted_together_once(self):
        tables = variant_tables()
        items = copy.deepcopy(tables["Item"])
        attributes = copy.deepcopy(tables["Item Variant Attribute"])
        frappe = fake_frappe(tables)
        result = self.run_adopt(frappe, dry_run=0)
        self.assertEqual((result["revisions"], result["boms"], result["skipped"]), (4, 3, 0))
        rows = {r["name"]: r for r in tables["PLM Item Revision"]}
        self.assertEqual((rows["Z-A"]["is_template"], rows["Z-A"]["attributes"]), (1, "Colour"))
        self.assertEqual([(rows[n]["variant_of"], rows[n]["attribute_values"], rows[n]["erpnext_item"])
                          for n in ("V-Red-A", "V-Blue-A")],
                         [("Z", '{"Colour": "Red"}', "V-Red"), ("Z", '{"Colour": "Blue"}', "V-Blue")])
        # ERPNext keeps its records: only the links to PLM are new.
        self.assertEqual(tables["Item Variant Attribute"], attributes)
        kept = [{k: v for k, v in row.items() if not k.startswith("plm_")} for row in tables["Item"]]
        self.assertEqual(kept, items)
        again = self.run_adopt(frappe, dry_run=0)
        self.assertEqual((again["revisions"], again["boms"]), (0, 0))

    def test_a_later_run_finds_the_template_in_plm(self):
        tables = variant_tables()
        frappe = fake_frappe(tables)
        result = self.run_adopt(frappe, item_group="Variants")
        self.assertEqual((result["revisions"], {row["cause"] for row in result["skipped_rows"]}),
                         (0, {"no template", "no parent"}))
        self.run_adopt(frappe, dry_run=0, item_group="Templates")
        self.assertEqual(self.run_adopt(frappe, dry_run=0, item_group="Variants")["revisions"], 3)

    def test_the_variants_of_a_refused_template_are_refused_and_name_it(self):
        tables = variant_tables()
        frappe = fake_frappe(tables)
        missing = frappe.ValidationError("Could not find Item Revision")
        frappe.refuse = {"BOM-V-%s-A-MBOM" % colour: missing for colour in ("Red", "Blue", "Green")}
        frappe.refuse["Z-A"] = frappe.ValidationError("Bad title")
        result = self.run_adopt(frappe, dry_run=0)
        self.assertEqual(result["revisions"], 0)
        reasons = {row["name"]: row["reason"] for row in result["skipped_rows"] if row["doctype"] == "Item"}
        self.assertEqual(reasons.pop("Z"), "Bad title")
        self.assertEqual(set(reasons.values()), {"Its template Z is not Released in PLM."})

    def test_non_managers_are_refused(self):
        frappe = fake_frappe(erp_tables())
        frappe.get_roles = lambda: ["PLM Viewer"]
        with self.assertRaises(PermissionError):
            self.run_adopt(frappe, dry_run=0)


if __name__ == "__main__":
    unittest.main()
