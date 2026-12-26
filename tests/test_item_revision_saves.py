# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Inserting and saving a PLM Item Revision through every step of the controller."""

import json
import pathlib
import sys
import types

from tests.fake_frappe import NOW, FrappeTest, Row

DOCTYPE = "PLM Item Revision"
CONTROLLER = "chatnext_plm.doctype.plm_item_revision.plm_item_revision"
FIELDS = [Row(field) for field in json.loads((
    pathlib.Path(__file__).resolve().parent.parent
    / "chatnext_plm/chatnext_plm/doctype/plm_item_revision/plm_item_revision.json").read_text())["fields"]]


class RevisionCase(FrappeTest):
    """``self.table`` holds what is stored. A save runs the controller in the order Frappe does."""

    def setUp(self):
        super().setUp()
        case = self

        class Document:
            meta = types.SimpleNamespace(fields=FIELDS, get_label=lambda name: name)

            def __init__(self, **values):
                self.__dict__.update({"doctype": DOCTYPE, "flags": Row(), "documents": [], "name": None}, **values)

            def __getattr__(self, key):  # an empty field; only reached when it is not set
                if key.startswith("__") or key not in {f.fieldname for f in FIELDS}:
                    raise AttributeError(key)
                return None

            def get(self, key):
                return getattr(self, key, None)

            def set(self, key, value):
                setattr(self, key, value)

            def append(self, key, row):
                getattr(self, key).append(Row(row))

            def as_dict(self):
                return Row({k: v for k, v in self.__dict__.items() if k != "flags"})

            def is_new(self):
                return not case.stored(self.name)

            def get_doc_before_save(self):
                return self.before

            def check_permission(self, ptype):
                case.frappe.has_permission(DOCTYPE, ptype, self.name, throw=True)

            def add_comment(self, kind, text):
                case.frappe.comments.append((self.name, text))

            def db_set(self, key, value, **kwargs):
                setattr(self, key, value)
                case.stored(self.name)[key] = value

            def insert(self):
                self.autoname()
                self.save()

            def save(self):
                new, stored = self.is_new(), case.stored(self.name)
                self.before = Row(stored, documents=list(stored["documents"])) if stored else None
                self.validate()
                self.before_save()
                if new:
                    case.table.append(Row())
                    stored = case.table[-1]
                stored.update({k: v for k, v in self.as_dict().items() if k != "before"})
                self.on_update()

        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = Document
        naming = types.ModuleType("frappe.model.naming")
        naming.make_autoname = lambda series, doc=None: "PN-NEW"
        sys.modules.update({"frappe.model": model, "frappe.model.document": document,
                            "frappe.model.naming": naming})
        self.table = self.frappe.tables[DOCTYPE] = []
        self.frappe.roles = ["PLM Engineer"]
        self.controller = self.load(CONTROLLER)
        self.new = self.controller.PLMItemRevision
        plain = self.frappe.get_doc
        self.frappe.get_doc = lambda doctype, name: (
            self.open(name) if doctype == DOCTYPE else plain(doctype, name))
        self.frappe.new_doc = lambda doctype: self.new()

    def stored(self, name):
        return next((row for row in self.table if row["name"] == name), None)

    def open(self, name):
        row = self.stored(name)
        return self.new(**dict(row, documents=list(row["documents"])))

    def store(self, name, state="Released", **values):
        part, revision = name.rsplit("-", 1)
        self.table.append(Row(dict(
            name=name, part_number=part, revision=revision, state=state, title=part, stock_uom="Nos",
            item_group="Products", documents=[], sync_status="Not Synced", adopted=0, sync_attempts=0,
            is_template=0), **values))
        return self.stored(name)

    def refused(self, message):
        return self.assertRaisesRegex(self.frappe.ValidationError, message)


class TestInsert(RevisionCase):
    def insert(self, **values):
        doc = self.new(**dict({"part_number": "P", "stock_uom": "Nos"}, **values))
        doc.insert()
        return self.stored(doc.name)

    def test_the_label_follows_the_other_revisions_of_the_part(self):
        self.store("Q-F")
        self.store("P-B", "Cancelled")
        self.assertEqual(self.insert()["name"], "P-C")

    def test_a_chosen_label_is_kept(self):
        self.assertEqual(self.insert(revision="D")["name"], "P-D")

    def test_the_scheme_of_the_part_is_used(self):
        self.assertEqual(self.insert(revision_scheme="numeric")["name"], "P-1")

    def test_a_new_record_starts_as_a_draft_whatever_was_sent(self):
        row = self.insert(state="Released", released_on="2020-01-01", eco="E", previous_revision="P-0",
                          erpnext_item="ITEM", sync_status="Synced")
        self.assertEqual([row[f] for f in ("state", "released_on", "eco", "previous_revision", "erpnext_item",
                                           "sync_status")], ["Draft", None, None, None, None, "Not Synced"])

    def test_another_part_does_not_stand_in_the_way(self):
        self.store("Q-A")
        self.assertEqual(self.insert()["name"], "P-A")
        with self.refused("Part Q already exists"):
            self.insert(part_number="Q")

    def test_the_variant_setup_is_checked(self):
        with self.refused("needs at least one attribute"):
            self.insert(is_template=1)
        with self.refused("must be a JSON object"):
            self.insert(attribute_values="[1]")
        # Its state is set to Draft later, so it is no way around the check.
        with self.refused("needs at least one attribute"):
            self.insert(is_template=1, state="Cancelled")

    def test_a_variant_needs_a_template_and_a_free_combination(self):
        red = {"variant_of": "T", "attribute_values": '{"Color": "Red"}'}
        with self.refused("Template revision not found"):
            self.insert(**red)
        self.store("T-A", is_template=1, attributes="Color")
        self.store("U-A", variant_of="OTHER", attribute_values='{"Color": "Red"}')
        self.insert(**red)
        with self.refused("combination already exists on P-A"):
            self.insert(part_number="W", **red)

    def test_adopting_keeps_the_state_and_the_date_of_a_released_part(self):
        self.frappe.flags.plm_adopting = True
        self.assertEqual(self.insert(state="Released")["released_on"], NOW)
        self.assertEqual(self.insert(part_number="Q", state="Released", released_on="2020")["released_on"], "2020")
        self.assertIsNone(self.insert(part_number="R", state="Draft").get("released_on"))


class TestSave(RevisionCase):
    def change(self, name, **values):
        doc = self.open(name)
        for field, value in values.items():
            doc.set(field, value)
        doc.save()
        return self.stored(name)

    def test_a_draft_can_be_edited_and_stays_what_it_is(self):
        self.store("P-A")
        self.store("P-B", "Draft", eco="E", previous_revision="P-A")
        row = self.change("P-B", title="Plate")
        self.assertEqual([row[f] for f in ("title", "state", "eco", "previous_revision")],
                         ["Plate", "Draft", "E", "P-A"])

    def test_a_released_revision_is_read_only(self):
        self.store("P-A", documents=[Row(document="D1", usage="Drawing")])
        with self.refused("read-only"):
            self.change("P-A", title="Other")
        for documents in ([], [Row(document="D1", usage="Model")], [Row(document="D2", usage="Drawing")]):
            with self.subTest(documents), self.refused("read-only"):
                self.change("P-A", documents=documents)

    def test_what_was_approved_is_what_is_released(self):
        self.store("P-A", "Draft", material_spec="Steel", item_group=None)
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": eco, "parenttype": "PLM ECO", "item_revision_to": "P-A"} for eco in ("E0", "E1")]
        change = {"name": "E1", "state": "Draft"}
        self.frappe.tables["PLM ECO"] = [{"name": "E0", "state": "Cancelled"}, change]
        for state, advice in (("Submitted", "reject"), ("In Approval", "reject"), ("Approved", "cancel")):
            change["state"] = state
            for field, value in (("material_spec", "Lead"), ("documents", [Row(document="D")])):
                with self.subTest(state=state, field=field), self.refused("change E1 .* %s the change" % advice):
                    self.change("P-A", **{field: value})
        # The release needs the group, and the workflow still moves the part.
        for field, value in (("item_group", "Products"), ("state", "In Review"), ("state", "Draft")):
            self.assertEqual(self.change("P-A", **{field: value})[field], value)
        with self.refused("E1"):
            self.change("P-A", item_group="Services")
        for state in ("Draft", "Rejected", "Cancelled", "Released"):
            change["state"] = state
            self.assertEqual(self.change("P-A", material_spec=state).material_spec, state)

    def test_a_part_on_a_submitted_change_is_not_released_or_cancelled_alone(self):
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "item_revision_to": "P-A"}]
        for state, refused in (("In Approval", True), ("Approved", True), ("Draft", False), ("Rejected", False)):
            self.frappe.tables["PLM ECO"] = [{"name": "E1", "state": state}]
            for target in ("Released", "Cancelled"):
                self.table.clear()
                self.store("P-A", "In Review")
                with self.subTest(state=state, target=target):
                    if refused:
                        with self.refused("change E1, which is %s" % state):
                            self.change("P-A", state=target)
                    else:
                        self.assertEqual(self.change("P-A", state=target)["state"], target)

    def test_an_empty_usage_equals_a_missing_one(self):
        self.store("P-A", documents=[Row(document="D1", usage=None), Row(document="D1", usage="Model")])
        self.change("P-A", documents=[Row(document="D1", usage="Model"), Row(document="D1", usage="")])

    def test_the_release_writes_what_a_person_may_not(self):
        self.store("P-A", "In Review")
        doc = self.open("P-A")
        doc.eco, doc.state, doc.flags.plm_internal = "E", "Released", True
        doc.save()
        self.assertEqual(self.stored("P-A")["eco"], "E")
        with self.refused("eco cannot be edited directly"):
            self.change("P-A", eco="E2")

    def test_a_sync_that_ran_while_the_form_was_open_is_kept(self):
        row = self.store("P-A", "Draft")
        doc = self.open("P-A")
        row.update(erpnext_item="P", sync_status="Synced")
        self.frappe.tables["Item"] = [{"name": "P", "stock_uom": "Nos"}]
        doc.save()
        self.assertEqual((row["erpnext_item"], row["sync_status"]), ("P", "Synced"))

    def test_no_revision_asks_for_another_unit_than_the_item_has(self):
        self.frappe.tables["Item"] = [{"name": "X", "stock_uom": "Box"}, {"name": "P", "stock_uom": "Nos"}]
        self.store("X-A", erpnext_item="X", stock_uom="Box")
        self.store("P-A", erpnext_item="P")
        self.store("P-B", "Draft")
        self.change("P-B", title="Other")
        with self.refused("P is stocked in Nos"):
            self.change("P-B", stock_uom="Kg")
        # The save that releases is made by the server and is checked as well.
        self.store("P-C", "In Review", stock_uom="Kg")
        doc = self.open("P-C")
        doc.state, doc.flags.plm_internal = "Released", True
        with self.refused("P is stocked in Nos"):
            doc.save()

    def test_class_values_are_checked_until_the_release_only(self):
        broken = {"class_attributes": '{"Size": 1}'}
        self.store("P-A", "Draft")
        with self.refused("Set a Part Class"):
            self.change("P-A", **broken)
        self.store("Q-A", "In Review", **broken)
        with self.refused("Set a Part Class"):
            self.change("Q-A", state="Released")
        self.store("R-A", **broken)
        self.assertEqual(self.change("R-A", state="Obsolete")["state"], "Obsolete")

    def test_a_state_can_only_move_along_the_workflow(self):
        self.store("P-A", "Draft")
        with self.refused("illegal transition Draft -> Obsolete"):
            self.change("P-A", state="Obsolete")

    def test_the_release_retires_the_revision_before_it_and_no_other_part(self):
        self.frappe.get_hooks = lambda name: ["app.told"] if name == "plm_lifecycle_events" else []
        told = []
        self.frappe.get_attr = lambda path: lambda *event: told.append(event)
        for name, state in (("P-A", "Released"), ("Q-A", "Released"), ("P-B", "In Review")):
            self.store(name, state)
        self.change("P-B", state="Released")
        self.assertEqual({r["name"]: r["state"] for r in self.table},
                         {"P-A": "Obsolete", "Q-A": "Released", "P-B": "Released"})
        self.assertEqual(self.stored("P-B")["released_on"], NOW)
        self.assertEqual(told, [(DOCTYPE, "P-A", "Released", "Obsolete")])
        self.assertEqual(self.frappe.comments, [("P-A", "State changed from Released to Obsolete.")])

    def test_only_the_release_sets_the_release_date(self):
        self.store("P-A", "Draft")
        self.assertIsNone(self.change("P-A", state="In Review").get("released_on"))
        self.store("Q-A", released_on="2020")
        self.frappe.roles = ["PLM Manager"]
        self.assertEqual(self.change("Q-A", lifecycle_phase="Service")["released_on"], "2020")


class TestNewRevision(RevisionCase):
    def test_it_continues_the_part_and_remembers_where_it_came_from(self):
        self.store("Q-A", "Draft")
        self.store("Q-F")
        self.store("P-A", title="Plate")
        self.assertEqual(self.controller.new_revision("P-A"), "P-B")
        row = self.stored("P-B")
        self.assertEqual((row["title"], row["state"], row["previous_revision"]), ("Plate", "Draft", "P-A"))
        with self.refused("already has a revision in Draft"):
            self.controller.new_revision("P-A")

    def test_it_keeps_the_scheme(self):
        self.store("P-1", revision_scheme="numeric")
        self.assertEqual(self.controller.new_revision("P-1"), "P-2")

    def test_it_needs_read_access_to_the_source_and_the_right_to_create(self):
        self.store("P-A")
        for refusal in ("read", "create"):
            self.frappe.denied = {(DOCTYPE, refusal)}
            with self.subTest(refusal), self.assertRaises(self.frappe.PermissionError):
                self.controller.new_revision("P-A")
        self.assertEqual(len(self.table), 1)

    def test_documents_that_replace_each_other_do_not_loop(self):
        self.frappe.tables["PLM Document"] = [
            {"name": "D1", "state": "Obsolete", "supersedes": "D3"},
            {"name": "D2", "state": "Released", "supersedes": "D1"},
            {"name": "D3", "state": "Draft", "supersedes": "D2"}]
        self.assertEqual(self.controller._current_document("D1"), "D2")

    def test_a_comparison_needs_read_access_to_both(self):
        self.store("P-A")
        self.store("P-B", "Draft", title="Plate")
        self.assertEqual([c["field"] for c in self.controller.compare_revisions("P-A", "P-B")["fields"]],
                         ["title", "state"])
        for pair in (("P-A", "P-B"), ("P-B", "P-A")):
            allowed = self.frappe.has_permission
            self.frappe.has_permission = lambda doctype, ptype, name, throw: (
                self.frappe.throw("no", self.frappe.PermissionError) if name == "P-A" else True)
            with self.subTest(pair), self.assertRaises(self.frappe.PermissionError):
                self.controller.compare_revisions(*pair)
            self.frappe.has_permission = allowed
