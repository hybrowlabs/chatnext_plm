# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""PLM Item Revision: schema, workflow consistency and controller behaviour."""
import ast
import datetime
import importlib
import json
import pathlib
import sys
import types
import unittest

from chatnext_plm import permissions_matrix as pm
from chatnext_plm.logic import revision as rev

ROOT = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm"
DT = json.loads((ROOT / "chatnext_plm/doctype/plm_item_revision/plm_item_revision.json").read_text())


def _workflow():
    for w in json.loads((ROOT / "fixtures/workflow.json").read_text()):
        if w["document_type"] == "PLM Item Revision":
            return w
    raise AssertionError("workflow missing")


class TestSchema(unittest.TestCase):
    def test_state_options_match_logic(self):
        field = next(f for f in DT["fields"] if f["fieldname"] == "state")
        self.assertEqual(tuple(field["options"].split("\n")), rev.STATES)

    def test_sync_fields_are_permlevel_one(self):
        by = {f["fieldname"]: f for f in DT["fields"]}
        for name in ("erpnext_item", "sync_status", "sync_error"):
            self.assertEqual(by[name].get("permlevel"), 1)

    def test_permissions_match_matrix(self):
        self.assertEqual(DT["permissions"], pm.permission_rows("PLM Item Revision"))

    def test_workflow_transitions_are_legal(self):
        wf = _workflow()
        states = {s["state"] for s in wf["states"]}
        self.assertEqual(states, set(rev.STATES))
        for t in wf["transitions"]:
            self.assertTrue(rev.can_transition(t["state"], t["next_state"]), t)
            self.assertIn(t["allowed"], pm.ROLES)

    def test_workflow_fixtures_registered(self):
        fx = {f["dt"]: f["filters"][0][2] for f in
              __import__("ast").literal_eval(self._hooks_fixtures())}
        self.assertIn("PLM Item Revision Workflow", fx["Workflow"])
        wf = _workflow()
        names = {s["name"] for s in json.loads((ROOT / "fixtures/workflow_state.json").read_text())}
        self.assertLessEqual({s["state"] for s in wf["states"]}, names)
        actions = {a["name"] for a in json.loads((ROOT / "fixtures/workflow_action_master.json").read_text())}
        self.assertLessEqual({t["action"] for t in wf["transitions"]}, actions)

    @staticmethod
    def _hooks_fixtures():
        import ast
        tree = ast.parse((ROOT / "hooks.py").read_text())
        for n in tree.body:
            if isinstance(n, ast.Assign) and n.targets[0].id == "fixtures":
                return ast.unparse(n.value)


class _Doc:
    """Minimal stand-in for frappe's Document."""
    def __init__(self, **kw):
        self.flags = types.SimpleNamespace(plm_internal=False)
        self.documents = []
        self.__dict__.update(kw)

    def get(self, k):
        return getattr(self, k, None)

    def set(self, k, v):
        setattr(self, k, v)

    def append(self, name, row):
        getattr(self, name).append(types.SimpleNamespace(**row))


class _ControllerCase(unittest.TestCase):
    def setUp(self):
        self.existing = []
        self.inserted = []
        fr = types.ModuleType("frappe")
        fr.whitelist = lambda *a, **k: (lambda fn: fn)
        fr._ = lambda s: s

        class Throw(Exception):
            pass

        def throw(msg, *a, **k):
            raise Throw(msg)
        fr.throw = throw
        fr.Throw = Throw
        fr.get_all = lambda dt, filters=None, pluck=None, **k: list(self.existing)
        fr.flags = {}
        fr.get_roles = lambda *a: []
        fr.has_permission = lambda *a, **k: True
        outer = self

        def new_doc(dt):
            d = _Doc(doctype=dt)
            d.insert = lambda: (setattr(d, "name", "NEW"), outer.inserted.append(d))
            return d
        fr.new_doc = new_doc
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = _Doc
        naming = types.ModuleType("frappe.model.naming")
        self.series_used, self.numbers, self.taken, self.setting = [], ["PN-00001"], set(), None

        def make_autoname(series, doc=None):
            self.series_used.append(series)
            return self.numbers.pop(0)
        naming.make_autoname = make_autoname
        self.items = {}  # ERPNext Items, by code
        fr.db = types.SimpleNamespace(
            get_single_value=lambda dt, field: self.setting,
            get_value=lambda dt, name, fields, as_dict=False: self.items.get(name),
            exists=lambda dt, f: (dt, f["part_number"] if isinstance(f, dict) else f) in self.taken)
        utils = types.ModuleType("frappe.utils")
        utils.now_datetime = lambda: "now"
        self.mods = {"frappe": fr, "frappe.model": model, "frappe.model.document": document,
                     "frappe.model.naming": naming, "frappe.utils": utils}
        self._saved = {k: sys.modules.get(k) for k in self.mods}
        sys.modules.update(self.mods)
        name = "chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision"
        sys.modules.pop(name, None)
        self.mod = importlib.import_module(name)
        self.fr = fr

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

class TestController(_ControllerCase):
    def test_autoname_first_revision_generates_part_number(self):
        d = self.mod.PLMItemRevision(part_number=None, revision=None, revision_scheme="alpha")
        d.doctype = "PLM Item Revision"
        d.autoname()
        self.assertEqual(d.name, "PN-00001-A")

    def generate(self):
        d = self.mod.PLMItemRevision(part_number=None, revision=None, revision_scheme="alpha")
        d.doctype = "PLM Item Revision"
        d.autoname()
        return d

    def test_the_part_number_series_comes_from_settings(self):
        self.generate()
        self.setting, self.numbers = "ACME-.####", ["ACME-0001"]
        self.assertEqual(self.generate().name, "ACME-0001-A")
        self.assertEqual(self.series_used, ["PN-.#####", "ACME-.####"])

    def test_generated_numbers_skip_existing_parts_and_erpnext_items(self):
        self.numbers = ["PN-00001", "PN-00002", "PN-00003"]
        self.taken = {("PLM Item Revision", "PN-00001"), ("Item", "PN-00002")}
        self.assertEqual(self.generate().name, "PN-00003-A")

    def test_generating_gives_up_instead_of_looping_forever(self):
        self.numbers = ["PN-1"] * 2000
        self.taken = {("Item", "PN-1")}
        with self.assertRaises(self.fr.Throw):
            self.generate()

    def test_autoname_next_revision(self):
        self.existing = ["A", "B"]
        d = self.mod.PLMItemRevision(part_number="PN-7", revision=None, revision_scheme="alpha")
        d.doctype = "PLM Item Revision"
        d.autoname()
        self.assertEqual(d.name, "PN-7-C")

    def test_new_record_forced_to_draft_unless_adopting(self):
        d = self.mod.PLMItemRevision(state="Released", released_on=None)
        d.is_new = lambda: True
        d.validate()
        self.assertEqual(d.state, "Draft")
        self.fr.flags["plm_adopting"] = True
        d = self.mod.PLMItemRevision(state="Released", released_on=None)
        d.is_new = lambda: True
        d.validate()
        self.assertEqual(d.state, "Released")
        self.assertEqual(d.released_on, "now")

    def test_user_cannot_supply_server_owned_values_on_a_new_record(self):
        forged = dict(erpnext_item="UNRELATED-ITEM", sync_status="Synced", adopted=1, eco="ECO-1",
                      previous_revision="PN-9-A")
        d = self.mod.PLMItemRevision(state="Draft", released_on=None, **forged)
        d.is_new = lambda: True
        d.validate()
        self.assertEqual([d.get(f) for f in forged], [None, "Not Synced", 0, None, None])

    def test_saving_cannot_change_server_owned_values(self):
        stored = dict(state="Draft", stock_uom="Nos", part_number="PN-7", erpnext_item=None,
                      sync_status="Not Synced", adopted=0)
        d = self.mod.PLMItemRevision(**dict(stored, erpnext_item="UNRELATED-ITEM", adopted=1))
        d.meta = types.SimpleNamespace(fields=[])
        d._guard(_Doc(**stored))
        self.assertEqual((d.erpnext_item, d.adopted), (None, 0))
        d = self.mod.PLMItemRevision(**dict(stored, part_number="PN-8"))
        d.meta = types.SimpleNamespace(get_label=lambda f: f)
        with self.assertRaises(self.fr.Throw):
            d._guard(_Doc(**stored))

    def hand_typed(self, existing_states, **flags):
        self.fr.get_all = lambda dt, filters=None, pluck=None, **k: list(existing_states)
        d = self.mod.PLMItemRevision(doctype="PLM Item Revision", part_number="PN-7",
                                     state="Draft", released_on=None)
        d.flags.__dict__.update(flags)
        d.is_new = lambda: True
        d.validate()
        return d

    def test_a_typed_part_number_cannot_add_a_revision_to_a_live_part(self):
        for states in (["Draft"], ["Released"], ["In Review"], ["Obsolete"],
                       ["Cancelled", "Released"]):
            with self.assertRaises(self.fr.Throw, msg=states):
                self.hand_typed(states)

    def test_a_typed_part_number_is_fine_for_a_new_or_cancelled_part(self):
        for states in ([], ["Cancelled"]):
            self.assertEqual(self.hand_typed(states).state, "Draft")

    def item(self, revision=None, state=None):
        self.items["PN-7"] = types.SimpleNamespace(plm_item_revision=revision,
                                                   plm_lifecycle_state=state)

    def test_a_part_cannot_take_the_number_of_an_item_plm_does_not_manage(self):
        self.item()
        with self.assertRaisesRegex(self.fr.Throw, "Adopt it"):
            self.hand_typed([])
        self.hand_typed(["Released"], plm_internal=True)  # as new_revision() does

    def test_a_part_may_take_an_item_the_sync_would_update(self):
        for owner in ({"revision": "PN-7-A"}, {"state": "Obsolete"}):
            self.item(**owner)
            self.assertEqual(self.hand_typed(["Cancelled"]).state, "Draft")

    def test_the_server_can_still_add_revisions(self):
        self.hand_typed(["Released"], plm_internal=True)

    def test_part_number_is_optional_on_the_form_and_not_duplicated(self):
        field = next(f for f in DT["fields"] if f["fieldname"] == "part_number")
        self.assertFalse(field.get("reqd"))
        self.assertEqual(field.get("no_copy"), 1)

    def test_new_revision_requires_released_source(self):
        src = _Doc(part_number="PN-7", state="Draft", revision="A", name="PN-7-A",
                   revision_scheme="alpha", check_permission=lambda p: None)
        self.fr.get_doc = lambda dt, n: src
        with self.assertRaises(self.fr.Throw):
            self.mod.new_revision("PN-7-A")

    def test_new_revision_says_why_an_imported_label_has_no_next_one(self):
        src = _Doc(part_number="PN-7", state="Released", revision="1", name="PN-7-1",
                   revision_scheme="alpha", check_permission=lambda p: None)
        self.fr.get_doc = lambda dt, n: src
        self.fr.get_all = lambda dt, filters=None, pluck=None, **k: ["Released"] if pluck == "state" else ["1"]
        with self.assertRaisesRegex(self.fr.Throw, "Revision 1 does not fit"):
            self.mod.new_revision("PN-7-1")

    def part_with_documents(self, documents):
        """get_all for a Released part; documents are (name, supersedes, state)."""
        def get_all(dt, filters=None, pluck=None, **k):
            if dt == "PLM Document":
                wanted = filters["supersedes"][1]
                return [{"name": n, "state": state} for n, old, state in documents if old in wanted]
            return ["Released"] if pluck == "state" else ["A"]
        return get_all

    def revised_links(self, linked, documents):
        src = _Doc(part_number="PN-7", state="Released", revision="A", name="PN-7-A",
                   revision_scheme="alpha", check_permission=lambda p: None)
        src.documents = [types.SimpleNamespace(document=d, usage="Primary") for d in linked]
        self.existing = ["A"]
        self.fr.get_doc = lambda dt, n: src
        self.fr.get_all = self.part_with_documents(documents)
        self.mod.new_revision("PN-7-A")
        self.assertEqual([r.document for r in src.documents], linked)  # the old one keeps its links
        return [r.document for r in self.inserted[-1].documents]

    def test_new_revision_links_the_released_successor_of_a_document(self):
        chain = [("D2", "D1", "Obsolete"), ("D3", "D2", "Released"), ("D4", "D3", "Draft")]
        self.assertEqual(self.revised_links(["D1", "X"], chain), ["D3", "X"])

    def test_new_revision_keeps_a_document_without_a_released_successor(self):
        self.assertEqual(self.revised_links(["D1"], [("D2", "D1", "Draft")]), ["D1"])

    def test_new_revision_links_a_successor_only_once(self):
        self.assertEqual(self.revised_links(["D1", "D2"], [("D2", "D1", "Released")]), ["D2"])

    def test_new_revision_creates_draft_with_next_label(self):
        src = _Doc(part_number="PN-7", state="Released", revision="A", name="PN-7-A", title="t",
                   description="", item_group=None, stock_uom="Nos", revision_scheme="alpha",
                   check_permission=lambda p: None)
        src.documents = [types.SimpleNamespace(document="PLMDOC-1", usage="Primary")]
        self.existing = ["A"]
        self.fr.get_doc = lambda dt, n: src
        self.fr.get_all = self.part_with_documents([])
        self.mod.new_revision("PN-7-A")
        new = self.inserted[0]
        self.assertEqual(new.revision, "B")
        self.assertEqual(new.previous_revision, "PN-7-A")
        self.assertEqual(new.documents[0].document, "PLMDOC-1")

    def test_new_revision_keeps_template_and_variant_setup(self):
        setup = dict(is_template=0, variant_of="PN-1", attributes=None,
                     attribute_values='{"Colour": "Red"}')
        src = _Doc(part_number="PN-7", state="Released", revision="A", name="PN-7-A",
                   revision_scheme="alpha", check_permission=lambda p: None, **setup)
        self.fr.get_doc = lambda dt, n: src
        self.fr.get_all = self.part_with_documents([])
        self.mod.new_revision("PN-7-A")
        self.assertEqual({f: self.inserted[0].get(f) for f in setup}, setup)

    def test_state_guard_blocks_edit_of_released(self):
        before = _Doc(state="Released", stock_uom="Nos", erpnext_item=None, title="a", documents=[],
                      previous_revision=None, eco=None, released_on=None, revision="A")
        d = self.mod.PLMItemRevision(state="Released", stock_uom="Nos", erpnext_item=None, title="b",
                                     previous_revision=None, eco=None, released_on=None, revision="A")
        d.meta = types.SimpleNamespace(fields=[types.SimpleNamespace(fieldname="title", fieldtype="Data")],
                                       get_label=lambda f: f)
        with self.assertRaises(self.fr.Throw):
            d._guard(before)

    def part(self, state, item_group, **values):
        d = self.mod.PLMItemRevision(
            doctype="PLM Item Revision", name="PN-7-A", state=state, item_group=item_group,
            stock_uom="Nos", erpnext_item=None, previous_revision=None, eco=None, released_on=None,
            revision="A", documents=[], **values)
        d.meta = types.SimpleNamespace(
            fields=[types.SimpleNamespace(fieldname="item_group", fieldtype="Link")],
            get_label=lambda f: f)
        return d

    def test_a_part_needs_an_item_group_before_review(self):
        draft = self.part("Draft", None)
        with self.assertRaisesRegex(self.fr.Throw, "PN-7-A.*Item Group"):
            self.part("In Review", None)._guard(draft)
        self.part("In Review", "Products")._guard(draft)
        for state in ("Draft", "Cancelled"):
            self.part(state, None)._guard(draft)

    def test_a_part_is_not_released_without_an_item_group(self):
        self.assertIn("Item Group", self.mod.release_guard(self.part("Released", None)))
        self.assertIsNone(self.mod.release_guard(self.part("Released", "Products")))
        self.assertIsNone(self.mod.release_guard(_Doc(doctype="PLM BOM", name="B")))

    def test_a_manager_fills_an_empty_item_group_after_release(self):
        released = self.part("Released", None)
        self.fr.get_roles = lambda *a: ["PLM Engineer"]
        with self.assertRaises(self.fr.Throw):
            self.part("Released", "Products")._guard(released)
        self.fr.get_roles = lambda *a: ["PLM Manager"]
        self.part("Released", "Products")._guard(released)
        with self.assertRaises(self.fr.Throw):  # filled in once, not changed
            self.part("Released", "Raw Material")._guard(self.part("Released", "Products"))

    def test_a_manager_fills_nothing_in_before_or_after_the_release(self):
        self.fr.get_roles = lambda *a: ["PLM Manager"]
        for state in ("In Review", "Obsolete"):
            with self.subTest(state=state), self.assertRaisesRegex(self.fr.Throw, "read-only"):
                self.part(state, "Products")._guard(self.part(state, None))

    def test_the_release_asks_for_the_item_group(self):
        hooks = ast.parse((ROOT / "hooks.py").read_text())
        guards = next(ast.literal_eval(node.value) for node in hooks.body
                      if isinstance(node, ast.Assign) and node.targets[0].id == "plm_release_guards")
        self.assertIn(self.mod.__name__ + ".release_guard", guards)

    def test_a_released_date_sent_back_as_text_is_not_an_edit(self):
        stored = datetime.datetime(2026, 12, 25, 9, 8, 12, 5000)
        released = self.part("Released", "Products")
        released.released_on = stored
        after = self.part("Released", "Products")
        after.released_on = str(stored)
        after._guard(released)
        after.released_on = "2026-12-01 09:00:00"
        with self.assertRaisesRegex(self.fr.Throw, "released_on"):
            after._guard(released)

    def test_state_guard_blocks_swapped_document_on_released(self):
        def record(document, usage):
            d = self.mod.PLMItemRevision(
                state="Released", stock_uom="Nos", erpnext_item=None, previous_revision=None,
                eco=None, released_on=None, revision="A",
                documents=[_Doc(document=document, usage=usage)])
            d.meta = types.SimpleNamespace(fields=[], get_label=lambda f: f)
            return d
        before = record("PLMDOC-1", "Primary")
        for changed in (record("PLMDOC-2", "Primary"), record("PLMDOC-1", "Reference")):
            with self.assertRaises(self.fr.Throw):
                changed._guard(before)
        record("PLMDOC-1", "Primary")._guard(before)


if __name__ == "__main__":
    unittest.main()


class TestRevisionRecord(unittest.TestCase):
    def test_variant_view_parses_fields(self):
        from chatnext_plm.logic import revision_record as rr
        view = rr.variant_view({"name": "T-A", "part_number": "T", "state": "Released",
                                "is_template": 1, "attributes": "Colour\n Size \n\n",
                                "attribute_values": None})
        self.assertEqual(view["attributes"], ["Colour", "Size"])
        self.assertEqual(view["attribute_values"], {})
        self.assertTrue(view["is_template"])
        v = rr.variant_view({"variant_of": "T", "attribute_values": '{"Colour": "Red"}'})
        self.assertEqual(v["attribute_values"], {"Colour": "Red"})
        with self.assertRaises(ValueError):
            rr.parse_attribute_values("[1]")

    def test_view_works_with_variant_validation(self):
        from chatnext_plm.logic import revision_record as rr, variants
        tmpl = rr.variant_view({"part_number": "T", "state": "Released", "is_template": 1,
                                "attributes": "Colour"})
        var = rr.variant_view({"name": "V-A", "variant_of": "T", "attribute_values": {"Colour": "Red"}})
        self.assertEqual(variants.validate_variant(var, tmpl), [])
        bad = rr.variant_view({"name": "V-A", "variant_of": "T", "attribute_values": {}})
        self.assertTrue(variants.validate_variant(bad, tmpl))


class TestReleasedRevision(_ControllerCase):
    def released(self, **kw):
        values = dict(state="Released", stock_uom="Nos", erpnext_item=None, previous_revision=None,
                      eco=None, released_on=None, revision="A", lifecycle_phase="Production")
        d = self.mod.PLMItemRevision(**dict(values, **kw))
        d.meta = types.SimpleNamespace(
            fields=[types.SimpleNamespace(fieldname="lifecycle_phase", fieldtype="Select")],
            get_label=lambda f: f)
        return d

    def test_only_a_manager_moves_the_lifecycle_phase_of_a_released_part(self):
        changed, before = self.released(lifecycle_phase="Service"), self.released()
        self.fr.get_roles = lambda: ["PLM Engineer"]
        with self.assertRaises(self.fr.Throw):
            changed._guard(before)
        self.fr.get_roles = lambda: ["PLM Manager"]
        changed._guard(before)

    def test_the_save_that_releases_still_checks_the_class_values(self):
        d = self.released()
        d.is_new = lambda: False
        d.get_doc_before_save = lambda: self.released(state="In Review")
        d._validate_variant = d._guard = d.check_unit = lambda *a: None
        checked = []
        saved, self.mod.part_classes.validate_part = self.mod.part_classes.validate_part, checked.append
        try:
            d.validate()
        finally:
            self.mod.part_classes.validate_part = saved
        self.assertEqual(checked, [d])
