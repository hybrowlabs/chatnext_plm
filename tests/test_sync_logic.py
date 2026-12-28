# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import ast
import json
import os
import unittest

from chatnext_plm.logic import custom_fields as cf
from chatnext_plm.logic import sync
from chatnext_plm.logic.bom import BOMCycleError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rev(**kw):
    base = {"name": "PN-1-A", "part_number": "PN-1", "revision": "A", "title": "Bracket",
            "item_group": "Products", "stock_uom": "Nos", "state": "Released"}
    base.update(kw)
    return base


class TestItemSync(unittest.TestCase):
    def test_create(self):
        p = sync.plan_item_sync(rev())
        self.assertEqual(p["action"], "create")
        self.assertEqual(p["values"]["item_code"], "PN-1")
        self.assertEqual(p["values"]["plm_item_revision"], "PN-1-A")

    def test_only_released(self):
        self.assertEqual(sync.plan_item_sync(rev(state="Draft"))["action"], "blocked")

    def test_missing_fields_block_create(self):
        self.assertEqual(sync.plan_item_sync(rev(stock_uom=None))["action"], "blocked")

    def test_idempotent(self):
        first = sync.plan_item_sync(rev())["values"]
        self.assertEqual(sync.plan_item_sync(rev(), dict(first))["action"], "noop")

    def test_revision_bump_updates_in_place(self):
        item = sync.plan_item_sync(rev())["values"]
        p = sync.plan_item_sync(rev(name="PN-1-B", revision="B", title="Bracket v2"), item)
        self.assertEqual(p["action"], "update")
        self.assertEqual(p["values"]["plm_revision_label"], "B")
        self.assertEqual(p["values"]["item_name"], "Bracket v2")
        self.assertNotIn("stock_uom", p["values"])

    def test_another_unit_blocks_the_sync(self):
        item = sync.plan_item_sync(rev())["values"]
        p = sync.plan_item_sync(rev(stock_uom="Kg"), item)
        self.assertEqual(p["action"], "blocked")
        self.assertIn("Stock UOM", p["errors"][0])

    def test_an_item_with_another_code_keeps_it(self):
        item = dict(sync.plan_item_sync(rev())["values"], item_code="STO-1")
        p = sync.plan_item_sync(rev(title="Bracket v2"), item)
        self.assertEqual(sorted(p["values"]), ["description", "item_name"])

    def test_reenable_after_obsolete(self):
        item = dict(sync.plan_item_sync(rev())["values"], disabled=1)
        p = sync.plan_item_sync(rev(), item)
        self.assertEqual(p["values"], {"disabled": 0})


class TestItemWeight(unittest.TestCase):
    def test_a_mass_is_sent_in_kg(self):
        values = sync.plan_item_sync(rev(mass_kg=1.5))["values"]
        self.assertEqual((values["weight_per_unit"], values["weight_uom"]), (1.5, "Kg"))

    def test_a_changed_mass_updates_the_item_once(self):
        item = sync.plan_item_sync(rev(mass_kg=1.5))["values"]
        self.assertEqual(sync.plan_item_sync(rev(mass_kg=1.5), item)["action"], "noop")
        self.assertEqual(sync.plan_item_sync(rev(mass_kg=2), item)["values"], {"weight_per_unit": 2})

    def test_no_mass_leaves_the_weight_of_the_item(self):
        item = dict(sync.plan_item_sync(rev())["values"], weight_per_unit=3, weight_uom="Gram")
        values = sync.plan_item_sync(rev(mass_kg=0))["values"]
        self.assertFalse({"weight_per_unit", "weight_uom"} & set(values))
        self.assertEqual(sync.plan_item_sync(rev(mass_kg=0), item)["action"], "noop")


class TestObsolete(unittest.TestCase):
    item = {"disabled": 0}

    def test_newer_released_keeps_item(self):
        self.assertEqual(sync.plan_item_obsolete(self.item, True)["action"], "noop")

    def test_disable(self):
        p = sync.plan_item_obsolete(self.item, False)
        self.assertEqual(p["values"]["disabled"], 1)

    def test_blockers(self):
        p = sync.plan_item_obsolete(self.item, False, open_work_orders=2, stock_qty=4)
        self.assertEqual(p["action"], "blocked")
        self.assertEqual(len(p["blockers"]), 2)

    def test_already_disabled(self):
        self.assertEqual(sync.plan_item_obsolete({"disabled": 1}, False)["action"], "noop")


class TestBomSync(unittest.TestCase):
    bom = {"name": "BOM-PN-1-A", "state": "Released", "quantity": 1, "revision": "A",
           "lines": [{"component": "R1", "qty": 2, "uom": "Nos", "scrap_percent": 5},
                     {"component": "I9", "qty": 1}]}
    mapping = {"R1": "PN-2", "I9": "I9"}

    def test_create_payload(self):
        p = sync.plan_bom_sync(self.bom, self.mapping.get, "PN-1")
        self.assertEqual(p["action"], "create")
        self.assertEqual([i["item_code"] for i in p["payload"]["items"]], ["PN-2", "I9"])
        self.assertEqual(p["payload"]["items"][0]["plm_scrap_percent"], 5.0)
        self.assertEqual(p["payload"]["is_default"], 1)
        self.assertIsNone(p["previous"])

    def test_unresolved_blocks_whole_sync(self):
        p = sync.plan_bom_sync(self.bom, {"R1": "PN-2"}.get, "PN-1")
        self.assertEqual(p["action"], "blocked")
        self.assertIn("I9", p["errors"][0])

    def test_a_unit_without_a_conversion_blocks_the_whole_sync(self):
        p = sync.plan_bom_sync(self.bom, self.mapping.get, "PN-1", conversion=lambda uom, code: (None, "Kg"))
        self.assertEqual((p["action"], p["payload"]), ("blocked", None))
        self.assertIn("PN-2 from Nos to Kg", p["errors"][0])

    def test_the_conversion_factor_is_sent(self):
        p = sync.plan_bom_sync(self.bom, self.mapping.get, "PN-1", conversion=lambda uom, code: (12.0, "Kg"))
        # The second line has no unit, so ERPNext takes the stock unit.
        self.assertEqual([i.get("conversion_factor") for i in p["payload"]["items"]], [12.0, None])

    def test_already_synced_is_noop(self):
        p = sync.plan_bom_sync(self.bom, self.mapping.get, "PN-1", existing_bom="BOM-0001")
        self.assertEqual(p["action"], "noop")

    def test_parent_not_synced(self):
        self.assertEqual(sync.plan_bom_sync(self.bom, self.mapping.get, None)["action"], "blocked")

    def test_previous_deactivated_unless_work_orders(self):
        p = sync.plan_bom_sync(self.bom, self.mapping.get, "PN-1", previous_bom="BOM-0001")
        self.assertEqual(p["previous"], {"name": "BOM-0001", "is_default": 0, "is_active": 0})
        p = sync.plan_bom_sync(self.bom, self.mapping.get, "PN-1", previous_bom="BOM-0001",
                               previous_has_open_work_orders=True)
        self.assertEqual(p["previous"], {"name": "BOM-0001", "is_default": 0})

    def test_empty_and_draft_blocked(self):
        self.assertEqual(sync.plan_bom_sync(dict(self.bom, lines=[]), self.mapping.get, "X")["action"], "blocked")
        self.assertEqual(sync.plan_bom_sync(dict(self.bom, state="Draft"), self.mapping.get, "X")["action"], "blocked")


class TestOrder(unittest.TestCase):
    def test_children_first(self):
        boms = [
            {"name": "B-top", "item_revision": "TOP", "lines": [{"component": "SUB1"}, {"component": "SUB2"}, {"component": "RAW"}]},
            {"name": "B-sub1", "item_revision": "SUB1", "lines": [{"component": "SUB2"}]},
            {"name": "B-sub2", "item_revision": "SUB2", "lines": [{"component": "RAW"}]},
        ]
        order = sync.sync_order(boms)
        self.assertEqual(order, ["B-sub2", "B-sub1", "B-top"])

    def test_cycle(self):
        boms = [{"name": "a", "item_revision": "A", "lines": [{"component": "B"}]},
                {"name": "b", "item_revision": "B", "lines": [{"component": "A"}]}]
        with self.assertRaises(BOMCycleError):
            sync.sync_order(boms)
        with self.assertRaises(BOMCycleError):
            sync.sync_order([{"name": "a", "item_revision": "A", "lines": [{"component": "A"}]}])

    def test_an_item_with_the_name_of_a_revision_is_not_that_revision(self):
        item = {"component": "A", "component_type": "Item"}
        own = {"name": "a", "item_revision": "A", "lines": [item, {"component": "B"}]}
        other = {"name": "b", "item_revision": "B", "lines": [item]}
        self.assertEqual(sync.sync_order([own, other]), ["b", "a"])


class TestStatusAndGuards(unittest.TestCase):
    def test_status_machine(self):
        s = sync.next_sync_status("Not Synced", "queue")
        self.assertEqual(sync.next_sync_status(s, "failure"), "Failed")
        self.assertEqual(sync.next_sync_status("Failed", "queue"), "Queued")
        self.assertEqual(sync.next_sync_status("Queued", "success"), "Synced")
        with self.assertRaises(ValueError):
            sync.next_sync_status("Not Synced", "success")

    def test_guard_item_edit(self):
        self.assertEqual(sync.guard_item_edit(["description"], False), [])
        self.assertEqual(sync.guard_item_edit(["description"], True, from_sync=True), [])
        self.assertEqual(sync.guard_item_edit(["standard_rate"], True), [])
        errs = sync.guard_item_edit(["description", "plm_bom", "disabled"], True)
        self.assertEqual(len(errs), 2)

    def test_delete_and_cancel(self):
        self.assertTrue(sync.guard_item_delete(True))
        self.assertFalse(sync.guard_item_delete(False))
        self.assertIsNone(sync.bom_cancel_effect(None))
        self.assertEqual(sync.bom_cancel_effect("B")["sync_status"], "Failed")


class TestCustomFields(unittest.TestCase):
    def test_fixture_matches_definition(self):
        with open(os.path.join(ROOT, "chatnext_plm", "fixtures", "custom_field.json")) as fh:
            self.assertEqual(json.load(fh), cf.custom_fields())

    def test_names_prefixed_and_read_only(self):
        for f in cf.custom_fields():
            self.assertTrue(f["fieldname"].startswith("plm_"))
            self.assertIn(f["dt"], ("Item", "BOM", "BOM Item"))
        data = [f for f in cf.custom_fields() if f["fieldtype"] != "Section Break"]
        self.assertTrue(all(f["read_only"] for f in data))

    def test_sync_written_fields_exist(self):
        have = {(f["dt"], f["fieldname"]) for f in cf.custom_fields()}
        for f in sync.ITEM_PLM_FIELDS:
            self.assertIn(("Item", f), have)
        for f in sync.BOM_PLM_FIELDS:
            self.assertIn(("BOM", f), have)

    def test_hooks_wired(self):
        with open(os.path.join(ROOT, "chatnext_plm", "hooks.py")) as fh:
            tree = ast.parse(fh.read())
        env = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
               if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        self.assertIn("validate", env["doc_events"]["Item"])
        self.assertIn("on_cancel", env["doc_events"]["BOM"])
        self.assertEqual(env["after_install"], ["chatnext_plm.install.after_install", "chatnext_plm.cad.install.fill_settings"])
        handlers = [v for d in env["doc_events"].values() for v in d.values()]
        for target in [t for v in handlers for t in ([v] if isinstance(v, str) else v)]:
            mod, func = target.rsplit(".", 1)
            with open(os.path.join(ROOT, *mod.split(".")) + ".py") as fh:
                src = fh.read()
            self.assertIn("def %s(" % func, src)


if __name__ == "__main__":
    unittest.main()


class TestTriggers(unittest.TestCase):
    def test_state_change_action(self):
        f = sync.state_change_action
        self.assertEqual(f("In Review", "Released"), "sync")
        self.assertEqual(f(None, "Released"), "sync")
        self.assertEqual(f("Released", "Obsolete"), "obsolete")
        self.assertIsNone(f("Draft", "Obsolete"))
        self.assertIsNone(f("Released", "Released"))
        self.assertIsNone(f("Draft", "In Review"))

    def test_release_jobs(self):
        rows = [{"item_revision_from": "A-A", "item_revision_to": "A-B", "bom_to": "BOM-A-B"},
                {"item_revision_from": "B-A", "item_revision_to": "B-B", "bom_to": None},
                {"item_revision_from": None, "item_revision_to": "C-A", "bom_to": "BOM-C-A"},
                {"item_revision_from": "A-A", "item_revision_to": "A-B", "bom_to": "BOM-A-B"}]
        jobs = sync.release_jobs(rows)
        self.assertEqual(jobs["items"], ["A-B", "B-B", "C-A"])
        self.assertEqual(jobs["boms"], ["BOM-A-B", "BOM-C-A"])
        self.assertEqual(jobs["obsolete"], ["A-A", "B-A"])
        self.assertEqual(sync.release_jobs([]), {"items": [], "boms": [], "obsolete": []})

    def test_hook_registered(self):
        with open(os.path.join(ROOT, "chatnext_plm", "hooks.py")) as fh:
            tree = ast.parse(fh.read())
        env = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
               if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        self.assertEqual(env["chatnext_plm_on_eco_release"], ["chatnext_plm.integration.triggers.on_eco_release",
                          "chatnext_plm.chatnext_plm.notifications.tell_planners",
                          "chatnext_plm.chatnext_plm.notifications.tell_reshare_after_eco",
                          "chatnext_plm.chatnext_plm.buyers.tell_after_eco"])
        self.assertIn("on_update", env["doc_events"]["PLM BOM"])
