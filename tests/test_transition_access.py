# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A role offered a lifecycle move must be able to save the record."""
import json
import pathlib
import unittest

from chatnext_plm import permissions_matrix as pm
from chatnext_plm.logic import revision as rev

FIXTURE = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/fixtures/workflow.json"


def _can_write(doctype, role):
    return any(row["role"] == role and row.get("write") and not row.get("permlevel")
               for row in pm.permission_rows(doctype))


class TestTransitionAccess(unittest.TestCase):
    def test_workflow_roles_can_write(self):
        for workflow in json.loads(FIXTURE.read_text()):
            for t in workflow["transitions"]:
                self.assertTrue(_can_write(workflow["document_type"], t["allowed"]),
                                (workflow["document_type"], t["action"], t["allowed"]))

    def test_bom_transition_roles_can_write(self):
        for move, roles in rev.TRANSITION_ROLES.items():
            for role in roles:
                self.assertTrue(_can_write("PLM BOM", role), (move, role))


if __name__ == "__main__":
    unittest.main()
