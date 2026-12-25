# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import unittest

from chatnext_plm.logic.eco_release import plan_release


def revs(**kw):
    return {n: {"state": s, "part_number": n.rsplit("-", 1)[0], "eco": None} for n, s in kw.items()}


class TestPlanRelease(unittest.TestCase):
    def test_basic_release_obsoletes_source(self):
        r = revs(**{"P1-A": "Released", "P1-B": "In Review"})
        plan = plan_release("ECO-1", [{"item_revision_from": "P1-A", "item_revision_to": "P1-B"}], r, {})
        self.assertEqual(plan["errors"], [])
        self.assertEqual(plan["revisions"], {"P1-B": "Released", "P1-A": "Obsolete"})

    def test_draft_target_allowed_under_eco(self):
        r = revs(**{"P1-A": "Released", "P1-B": "Draft"})
        plan = plan_release("E", [{"item_revision_from": "P1-A", "item_revision_to": "P1-B"}], r, {})
        self.assertEqual(plan["revisions"]["P1-B"], "Released")

    def test_stray_released_sibling_is_obsoleted(self):
        r = revs(**{"P1-A": "Released", "P1-B": "Released", "P1-C": "Draft"})
        plan = plan_release("E", [{"item_revision_from": "P1-B", "item_revision_to": "P1-C"}], r, {})
        self.assertEqual(plan["revisions"]["P1-A"], "Obsolete")
        self.assertEqual(plan["revisions"]["P1-B"], "Obsolete")

    def test_new_part_without_source(self):
        r = revs(**{"P2-A": "Draft"})
        plan = plan_release("E", [{"item_revision_to": "P2-A"}], r, {})
        self.assertEqual(plan["revisions"], {"P2-A": "Released"})

    def test_errors(self):
        r = revs(**{"P1-A": "Draft", "P1-B": "Cancelled", "P2-A": "Released"})
        self.assertTrue(plan_release("E", [{"item_revision_to": "P1-B"}], r, {})["errors"])
        self.assertTrue(plan_release("E", [{"item_revision_to": "NOPE"}], r, {})["errors"])
        self.assertTrue(plan_release("E", [{}], r, {})["errors"])
        # source must be Released
        self.assertTrue(plan_release("E", [{"item_revision_from": "P1-A", "item_revision_to": "P1-B"}], r, {})["errors"])
        # different parts
        r2 = revs(**{"P1-A": "Released", "P2-B": "Draft"})
        self.assertTrue(plan_release("E", [{"item_revision_from": "P1-A", "item_revision_to": "P2-B"}], r2, {})["errors"])

    def test_the_replaced_revision_must_exist_be_released_and_be_of_the_same_part(self):
        r = revs(**{"P1-A": "Draft", "P1-B": "Draft", "P2-A": "Released"})
        for source, reason in (("P1-Z", "does not exist"), ("P1-A", "only a Released revision"),
                               ("P2-A", "different parts")):
            with self.subTest(source=source):
                row = {"item_revision_from": source, "item_revision_to": "P1-B"}
                error, = plan_release("E", [row], r, {})["errors"]
                self.assertIn(reason, error)

    def test_idempotent_rerun(self):
        r = revs(**{"P1-A": "Obsolete", "P1-B": "Released"})
        r["P1-B"]["eco"] = "ECO-1"
        plan = plan_release("ECO-1", [{"item_revision_from": "P1-A", "item_revision_to": "P1-B"}], r, {})
        self.assertEqual(plan, {"errors": [], "revisions": {}, "boms": {}})
        # released by another ECO is an error
        r["P1-B"]["eco"] = "ECO-9"
        self.assertTrue(plan_release("ECO-1", [{"item_revision_to": "P1-B"}], r, {})["errors"])

    def test_boms(self):
        r = revs(**{"P1-A": "Released", "P1-B": "Draft"})
        boms = {"BOM-P1-A": {"state": "Released"}, "BOM-P1-B": {"state": "In Review"}}
        row = {"item_revision_from": "P1-A", "item_revision_to": "P1-B",
               "bom_from": "BOM-P1-A", "bom_to": "BOM-P1-B"}
        plan = plan_release("E", [row], r, boms)
        self.assertEqual(plan["boms"], {"BOM-P1-B": "Released", "BOM-P1-A": "Obsolete"})
        boms["BOM-P1-B"]["state"] = "Cancelled"
        self.assertTrue(plan_release("E", [row], r, boms)["errors"])


if __name__ == "__main__":
    unittest.main()
