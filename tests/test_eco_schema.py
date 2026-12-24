# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Structure checks for the ECO DocTypes and workflow; no site needed."""
import json
import os
import unittest

from chatnext_plm.logic import eco_logic

ROOT = os.path.join(os.path.dirname(__file__), "..", "chatnext_plm", "chatnext_plm")
DT = ["plm_eco", "plm_eco_type", "plm_eco_type_role", "plm_eco_item", "plm_eco_approval",
	"plm_eco_task"]


def load(folder):
	with open(os.path.join(ROOT, "doctype", folder, folder + ".json")) as fh:
		return json.load(fh)


def load_workflow():
	with open(os.path.join(ROOT, "..", "fixtures", "workflow.json")) as fh:
		return next(w for w in json.load(fh) if w["name"] == "PLM ECO Workflow")


class TestEcoSchema(unittest.TestCase):
	def test_field_order_matches_fields(self):
		for d in DT:
			doc = load(d)
			names = [f["fieldname"] for f in doc["fields"]]
			self.assertEqual(names, doc["field_order"], d)
			self.assertEqual(len(names), len(set(names)), d)

	def test_controller_files_exist(self):
		for d in DT:
			self.assertTrue(os.path.exists(os.path.join(ROOT, "doctype", d, d + ".py")), d)

	def test_table_links_resolve(self):
		names = {load(d)["name"] for d in DT}
		for d in DT:
			for f in load(d)["fields"]:
				if f["fieldtype"] == "Table":
					self.assertIn(f["options"], names)

	def test_child_tables_flagged(self):
		for d in ("plm_eco_type_role", "plm_eco_item", "plm_eco_approval", "plm_eco_task"):
			self.assertEqual(load(d)["istable"], 1)

	def test_state_options_match_logic(self):
		field = next(f for f in load("plm_eco")["fields"] if f["fieldname"] == "state")
		self.assertEqual(tuple(field["options"].split("\n")), eco_logic.STATES)

	def test_approval_decision_options(self):
		field = next(f for f in load("plm_eco_approval")["fields"] if f["fieldname"] == "decision")
		self.assertEqual(tuple(field["options"].split("\n")), eco_logic.DECISIONS)

	def test_workflow_matches_state_machine(self):
		wf = load_workflow()
		self.assertEqual({s["state"] for s in wf["states"]}, set(eco_logic.STATES))
		for t in wf["transitions"]:
			self.assertTrue(eco_logic.can_transition(t["state"], t["next_state"]), t)

	def test_workflow_roles_have_doctype_permission(self):
		wf = load_workflow()
		roles = {p["role"] for p in load("plm_eco")["permissions"]}
		for t in wf["transitions"]:
			self.assertIn(t["allowed"], roles)

	def test_workflow_fixture_has_states_and_actions(self):
		wf = load_workflow()
		base = os.path.join(ROOT, "..", "fixtures")
		with open(os.path.join(base, "workflow_state.json")) as fh:
			states = {s["name"] for s in json.load(fh)}
		with open(os.path.join(base, "workflow_action_master.json")) as fh:
			actions = {a["name"] for a in json.load(fh)}
		# The shared fixtures also carry states/actions of other workflows.
		self.assertLessEqual({s["state"] for s in wf["states"]}, states)
		self.assertLessEqual({t["action"] for t in wf["transitions"]}, actions)
