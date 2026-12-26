# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from chatnext_plm.logic import bom  # noqa: E402


def L(c, q=1, **kw):
    return dict(component=c, qty=q, **kw)


S = {"A": [L("B", 2), L("C", 1)], "B": [L("D", 3, scrap_percent=10)], "C": [L("D", 1)]}


class TestBom(unittest.TestCase):
    def test_no_cycle(self):
        self.assertIsNone(bom.find_cycle(S))

    def test_cycle(self):
        s = dict(S, D=[L("A")])
        cyc = bom.find_cycle(s)
        self.assertEqual(cyc[0], cyc[-1])
        self.assertIn("D", cyc)
        with self.assertRaises(bom.BOMCycleError):
            bom.explode(s, "A")

    def test_self_cycle(self):
        self.assertEqual(bom.find_cycle({"X": [L("X")]}), ["X", "X"])

    def test_explode_qty(self):
        rows = bom.explode(S, "A", qty=2)
        d = [r for r in rows if r["component"] == "D"]
        self.assertAlmostEqual(d[0]["qty"], 2 * 2 * 3 * 1.1)
        self.assertEqual(d[1]["qty"], 2)
        self.assertEqual(rows[0]["level"], 1)

    def test_an_empty_quantity_or_scrap_counts_as_zero(self):
        rows = bom.explode({"A": [L("B", None), L("C", 2, scrap_percent=None)]}, "A")
        self.assertEqual([r["qty"] for r in rows], [0, 2])
        diff = bom.diff_lines([L("B", None)], [L("B", 1)])
        self.assertEqual(diff["changed"][0]["changes"]["qty"], {"from": 0.0, "to": 1.0})
        self.assertEqual(bom.describe_diff(bom.diff_lines([], [L("B", None)])), ["Added B: qty per unit 0"])

    def test_where_used(self):
        rows = bom.where_used(S, "D")
        self.assertEqual({r["parent"] for r in rows}, {"B", "C", "A"})
        direct = bom.where_used(S, "D", multi_level=False)
        self.assertEqual({r["parent"] for r in direct}, {"B", "C"})
        self.assertEqual(bom.where_used(S, "A"), [])

    def test_where_used_cycle_terminates(self):
        s = {"A": [L("B")], "B": [L("A")]}
        self.assertTrue(bom.where_used(s, "A"))

    def test_whole_levels_are_kept_within_a_limit(self):
        s = {"A": [L("B"), L("C")], "B": [L("D")], "C": [L("D")], "D": [L("E")]}
        for limit, levels in ((6, None), (5, 2), (4, 2), (3, 1), (1, 1)):
            with self.subTest(limit=limit):
                self.assertEqual(bom.levels_within(s, "A", limit), levels)
        self.assertEqual(bom.levels_within(s, "E", 1), None)
        # A flat BOM longer than the limit shows in full, so nothing is left out.
        self.assertEqual(bom.levels_within({"A": [L("B"), L("C")]}, "A", 1), None)
        self.assertEqual([r["level"] for r in bom.explode(s, "A", levels=2)], [1, 2, 1, 2])

    def test_levels_are_counted_fast_where_the_routes_multiply(self):
        s = {"%s%d" % (side, n): [L("X%d" % (n + 1)), L("Y%d" % (n + 1))] for side in "XY" for n in range(40)}
        self.assertEqual(bom.levels_within(s, "X0", 500), 7)

    def test_a_short_loop_is_still_refused(self):
        s = {"A": [L("B")], "B": [L("A")]}
        self.assertIsNone(bom.levels_within(s, "A", 500))
        with self.assertRaises(bom.BOMCycleError):
            bom.explode(s, "A")

    def test_where_used_stops_at_a_limit_nearest_first(self):
        every = bom.where_used(S, "D")
        self.assertEqual(bom.where_used(S, "D", limit=2), every[:2])
        self.assertEqual(bom.where_used(S, "D", limit=50), every)

    def test_assemblies_above_lists_each_one_once_at_its_nearest_level(self):
        s = {"A": [L("B"), L("C"), L("D")], "B": [L("D")], "C": [L("D")], "E": [L("A")]}
        self.assertEqual(bom.assemblies_above(s, "D"), [
            {"parent": "A", "level": 1}, {"parent": "B", "level": 1}, {"parent": "C", "level": 1},
            {"parent": "E", "level": 2}])
        self.assertEqual(bom.assemblies_above(s, "E"), [])

    def test_assemblies_above_ends_on_a_loop_and_leaves_out_the_part(self):
        self.assertEqual(bom.assemblies_above({"A": [L("B")], "B": [L("A")]}, "A"), [{"parent": "B", "level": 1}])

    def test_assemblies_above_stays_small_where_the_routes_multiply(self):
        # Two parts on each of 40 levels, each used by both above it: 2 ** 40 routes.
        s = {"%s%d" % (side, n + 1): [L("X%d" % n), L("Y%d" % n)] for side in "XY" for n in range(40)}
        self.assertEqual(len(bom.assemblies_above(s, "X0")), 80)

    def test_diff(self):
        old = [L("X", 1), L("Y", 2, uom="Nos"), L("Z")]
        new = [L("X", 3), L("Y", 2, uom="Nos"), L("W")]
        d = bom.diff_lines(old, new)
        self.assertEqual([l["component"] for l in d["added"]], ["W"])
        self.assertEqual([l["component"] for l in d["removed"]], ["Z"])
        self.assertEqual(d["changed"][0]["component"], "X")
        self.assertEqual(d["changed"][0]["changes"]["qty"], {"from": 1.0, "to": 3.0})
        self.assertEqual(len(d["changed"]), 1)

    def test_a_changed_value_keeps_its_type_and_several_become_text(self):
        old = [L("X", scrap_percent=5)]
        one = bom.diff_lines(old, [L("X", scrap_percent=10)])["changed"][0]["changes"]
        self.assertEqual(one["scrap_percent"], {"from": 5.0, "to": 10.0})
        two = bom.diff_lines(old, [L("X", 0.5, scrap_percent=5), L("X", 0.5, scrap_percent=10)])
        self.assertEqual(two["changed"][0]["changes"], {"scrap_percent": {"from": 5.0, "to": "5, 10"}})


if __name__ == "__main__":
    unittest.main()


class TestReleaseOrder(unittest.TestCase):
    def test_children_first(self):
        order = bom.release_order(S, ["A", "B", "C"])
        self.assertLess(order.index("B"), order.index("A"))
        self.assertLess(order.index("C"), order.index("A"))
        self.assertEqual(set(order), {"A", "B", "C"})

    def test_a_part_shared_by_two_assemblies_is_released_once_and_first(self):
        self.assertEqual(bom.release_order(S, ["A", "B", "C", "D"]), ["D", "B", "C", "A"])

    def test_only_roots(self):
        self.assertEqual(bom.release_order(S, ["A"]), ["A"])

    def test_cycle(self):
        with self.assertRaises(bom.BOMCycleError):
            bom.release_order({"X": [L("Y")], "Y": [L("X")]}, ["X", "Y"])
