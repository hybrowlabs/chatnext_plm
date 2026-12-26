# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What the parser of each CAD format reads, and what it refuses with a reason."""
import json
import struct
import unittest
from unittest import mock

from chatnext_plm.logic import cad

CORNERS = "vertex 0 0 0\nvertex 2 0 0\nvertex 0 3 0\n"
SQUARE = "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n"


def glb(magic=b"glTF", version=2, extra=0, document=None):
    body = json.dumps(document or {}).encode()
    body += b" " * (-len(body) % 4)
    return struct.pack("<4sIII4s", magic, version, 20 + len(body) + extra, len(body), b"JSON") + body


def dxf(*entities):
    pairs = [0, "SECTION", 2, "ENTITIES"]
    for entity in entities:
        pairs += entity
    return "\n".join(str(p) for p in pairs + [0, "ENDSEC", 0, "EOF"]).encode()


def step(*statements):
    return ("ISO-10303-21;\nDATA;\n" + "\n".join(statements) + "\nENDSEC;\nEND-ISO-10303-21;\n").encode()


class FormatTest(unittest.TestCase):
    def refused(self, name, data, reason):
        with self.assertRaisesRegex(cad.CadError, reason):
            cad.parse(name, data)

    def segments(self, name, data):
        flat = cad.parse(name, data)["geometry"]["segments"]
        return [tuple(flat[i:i + 6]) for i in range(0, len(flat), 6)]


class TestLimits(FormatTest):
    def test_the_setting_is_in_megabytes_and_never_passes_the_ceiling(self):
        self.assertEqual(cad.size_limit(1), 1024 * 1024)
        self.assertEqual(cad.size_limit(10 ** 6), cad.MAX_BYTES)

    def test_a_missing_or_negative_setting_means_the_default(self):
        for value in (None, 0, "", -5):
            self.assertEqual(cad.size_limit(value), cad.DEFAULT_MB * 1024 * 1024)

    def test_a_file_at_the_limit_is_read_and_one_byte_more_is_not(self):
        data = b"solid a\n" + CORNERS.encode()
        with mock.patch.object(cad, "MAX_BYTES", len(data)):
            self.assertEqual(cad.parse("a.stl", data)["summary"]["triangle_count"], 1)
            self.refused("a.stl", data + b"\n", "too large")

    def test_a_thinned_model_says_the_preview_is_a_sample(self):
        note = "The preview shows a sample of the geometry."
        with mock.patch.object(cad, "MAX_TRIANGLES", 2), mock.patch.object(cad, "MAX_SEGMENTS", 2):
            self.assertEqual(cad.parse("a.obj", (SQUARE + "f 1 2 3 4\n").encode())["summary"]["notes"], [])
            for shape in ("f 1 2 3 4\nf 1 2 3\n", "l 1 2 3 4\n"):
                self.assertEqual(cad.parse("a.obj", (SQUARE + shape).encode())["summary"]["notes"], [note])

    def test_a_long_part_list_is_cut_with_a_note(self):
        for name, data in (("a.stl", "solid %s\n" + CORNERS), ("a.obj", "o %s\n" + SQUARE + "f 1 2 3\n")):
            with self.subTest(name), mock.patch.object(cad, "MAX_LISTED", 2):
                two = cad.parse(name, "".join(data % part for part in "ab").encode())["summary"]
                self.assertEqual((two["parts"], two["notes"]), ([{"name": "a"}, {"name": "b"}], []))
                three = cad.parse(name, "".join(data % part for part in "abc").encode())["summary"]
                self.assertEqual(three["parts"], [{"name": "a"}, {"name": "b"}])
                self.assertEqual(three["notes"], ["Only the first 2 parts entries are listed."])


class TestGlbHeader(FormatTest):
    def test_the_header_must_name_the_format_the_version_and_the_length(self):
        summary = cad.parse("a.glb", glb())["summary"]
        self.assertEqual((summary["triangle_count"], summary["bounding_box"]), (0, None))
        for data in (glb(magic=b"nope"), glb(version=1), glb(extra=4), glb(extra=-4)):
            self.refused("a.glb", data, "malformed")

    def test_an_embedded_image_is_not_a_link(self):
        for key in ("buffers", "images"):
            cad.parse("a.glb", glb(document={key: [{"uri": "data:image/png;base64,AA=="}, {}]}))
            self.refused("a.glb", glb(document={key: [{"uri": "a.bin"}]}), "external files")

    def test_lines_are_not_counted_as_triangles(self):
        def count(mode, points):
            return cad.parse("a.glb", glb(document={
                "accessors": [{"count": points}],
                "meshes": [{"primitives": [{"mode": mode, "attributes": {"POSITION": 0}}]}]}))["summary"]["triangle_count"]
        self.assertEqual([count(mode, 6) for mode in (1, 4, 5, 6)], [0, 2, 4, 4])
        self.assertEqual(count(5, 1), 0)


class TestStl(FormatTest):
    def test_a_binary_file_may_start_with_the_ascii_word(self):
        data = b"solid".ljust(80) + struct.pack("<I", 1) + struct.pack("<12fH", *range(12), 0)
        self.assertEqual(cad.parse("a.stl", data)["geometry"]["triangles"], list(range(3, 12)))

    def test_a_long_ascii_file_is_not_taken_for_binary(self):
        out = cad.parse("a.stl", ("Solid left bracket\n\n" + CORNERS * 5).encode())["summary"]
        self.assertEqual((out["triangle_count"], out["parts"]), (5, [{"name": "left bracket"}]))

    def test_a_solid_without_a_name_lists_no_part(self):
        self.assertEqual(cad.parse("a.stl", ("solid\n" + CORNERS).encode())["summary"]["parts"], [])

    def test_only_the_solid_line_names_a_part(self):
        out = cad.parse("a.stl", ("solid a\nfacet normal 0 0 1\nouter loop\n" + CORNERS + "endsolid a\n").encode())
        self.assertEqual(out["summary"]["parts"], [{"name": "a"}])

    def test_neither_kind_is_refused(self):
        self.refused("a.stl", b"junk", "neither valid binary nor ASCII")

    def test_an_incomplete_or_empty_file_is_refused(self):
        for body in ("", CORNERS + "vertex 1 1 1\n"):
            self.refused("a.stl", ("solid a\n" + body).encode(), "no complete triangles")


class TestObj(FormatTest):
    def test_a_polygon_becomes_a_fan_and_names_are_listed(self):
        out = cad.parse("a.obj", ("o left arm\no\n\n" + SQUARE + "f 1 2 3 4\n").encode())
        self.assertEqual(out["geometry"]["triangles"],
                         [0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0, 1, 0])
        self.assertEqual(out["summary"]["parts"], [{"name": "left arm"}])

    def test_groups_and_materials_are_not_parts(self):
        out = cad.parse("a.obj", ("mtllib a.mtl\ng left\n" + SQUARE + "usemtl red\nf 1 2 3\n").encode())
        self.assertEqual(out["summary"]["parts"], [])

    def test_a_negative_index_counts_from_the_last_point(self):
        self.assertEqual(self.segments("a.obj", (SQUARE + "l -1 1\n").encode()), [(0, 1, 0, 0, 0, 0)])

    def test_index_zero_is_malformed(self):
        self.refused("a.obj", (SQUARE + "l 0 1\n").encode(), "malformed")

    def test_points_alone_are_not_a_model(self):
        self.refused("a.obj", SQUARE.encode(), "no faces or lines")

    def test_too_many_points_are_refused(self):
        with mock.patch.object(cad, "MAX_PARSED", 4):
            cad.parse("a.obj", (SQUARE + "l 1 2\n").encode())
            self.refused("a.obj", (SQUARE + "v 5 5 5\nl 1 2\n").encode(), "too much geometry")


class TestDxf(FormatTest):
    def test_a_binary_file_is_refused_with_the_way_out(self):
        self.refused("a.dxf", b"AutoCAD Binary DXF\r\n\x1a\0", "save as ASCII DXF")

    def test_a_file_without_entities_is_refused(self):
        self.refused("a.dxf", dxf(), "no entities")

    def test_the_last_entity_of_a_cut_file_is_read(self):
        data = "0\nSECTION\n2\nENTITIES\n0\nLINE\n11\n4\n\n\n".encode()
        self.assertEqual(self.segments("a.dxf", data), [(0, 0, 0, 4, 0, 0)])

    def test_a_line_is_placed_with_its_heights(self):
        self.assertEqual(self.segments("a.dxf", dxf([0, "LINE", 10, 1, 20, 2, 30, 3, 11, 4, 21, 5, 31, 6])),
                         [(1, 2, 3, 4, 5, 6)])

    def test_an_arc_runs_over_zero_degrees(self):
        parts = self.segments("a.dxf", dxf([0, "ARC", 10, 0, 20, 0, 40, 2, 50, 270, 51, 90]))
        for found, wanted in zip(parts[0][:2] + parts[-1][3:5], (0, -2, 0, 2)):
            self.assertAlmostEqual(found, wanted)
        self.assertEqual(len(parts), 24)
        self.assertGreater(parts[12][0], 1.9)

    def test_a_light_polyline_closes_only_when_it_says_so(self):
        points = [10, 0, 20, 0, 10, 1, 20, 0, 10, 1, 20, 1]
        opened = [(0, 0, 7, 1, 0, 7), (1, 0, 7, 1, 1, 7)]
        self.assertEqual(self.segments("a.dxf", dxf([0, "LWPOLYLINE", 38, 7, 70, 0, *points])), opened)
        self.assertEqual(self.segments("a.dxf", dxf([0, "LWPOLYLINE", 38, 7, 70, 1, *points])),
                         [*opened, (1, 1, 7, 0, 0, 7)])

    def test_a_polyline_is_read_from_its_vertices(self):
        vertices = [[0, "VERTEX", 10, 0, 20, 0], [0, "VERTEX", 10, 1, 20, 0], [0, "VERTEX", 10, 1, 20, 1]]
        opened = [(0, 0, 0, 1, 0, 0), (1, 0, 0, 1, 1, 0)]
        self.assertEqual(self.segments("a.dxf", dxf([0, "POLYLINE", 70, 0], *vertices, [0, "SEQEND"])), opened)
        self.assertEqual(self.segments("a.dxf", dxf([0, "POLYLINE", 70, 1], *vertices, [0, "SEQEND"])),
                         [*opened, (1, 1, 0, 0, 0, 0)])

    def test_only_its_end_mark_ends_a_polyline(self):
        vertex = [0, "VERTEX", 10, 0, 20, 0], [0, "VERTEX", 10, 1, 20, 0]
        self.assertEqual(self.segments("a.dxf", dxf(
            [0, "POLYLINE", 70, 0], vertex[0], [0, "TEXT", 1, "hi"], vertex[1], [0, "SEQEND"])), [(0, 0, 0, 1, 0, 0)])

    def test_an_empty_closed_polyline_draws_nothing(self):
        for entity in ([[0, "POLYLINE", 70, 1], [0, "SEQEND"]], [[0, "LWPOLYLINE", 70, 1]]):
            self.assertEqual(self.segments("a.dxf", dxf(*entity)), [])

    def test_a_vertex_outside_a_polyline_is_named_as_left_out(self):
        summary = cad.parse("a.dxf", dxf([0, "VERTEX", 10, 1], [0, "SEQEND"]))["summary"]
        self.assertEqual(summary["notes"], ["Not included in the counts and size: SEQEND x1, VERTEX x1"])

    def test_an_endless_polyline_is_refused(self):
        with mock.patch.object(cad, "MAX_ENTITY_CODES", 2):
            self.refused("a.dxf", dxf([0, "POLYLINE", 70, 0], *[[0, "VERTEX", 10, 1]] * 3), "entity is too large")
            self.refused("a.dxf", dxf([0, "LINE", 10, 1, 20, 1, 11, 1]), "entity is too large")

    def test_a_face_with_four_corners_is_two_triangles(self):
        three = [0, "3DFACE", 10, 0, 20, 0, 11, 1, 21, 0, 12, 1, 22, 1]
        def faces(entity):
            return cad.parse("a.dxf", dxf(entity))["geometry"]["triangles"]
        first = [0, 0, 0, 1, 0, 0, 1, 1, 0]
        self.assertEqual(faces(three), first)
        # A triangle is stored with its third corner repeated as the fourth.
        self.assertEqual(faces([*three, 13, 1, 23, 1]), first)
        self.assertEqual(faces([*three, 13, 0, 23, 1]), [*first, 0, 0, 0, 1, 1, 0, 0, 1, 0])


class TestStep(FormatTest):
    def test_another_text_file_is_refused(self):
        self.refused("a.step", b"HEADER;\n", "Not a STEP")

    def test_a_part_without_a_name_is_shown_by_its_number(self):
        out = cad.parse("a.stp", step(
            "#1=PRODUCT('P-1','','',());", "#2=PRODUCT_DEFINITION_FORMATION('','',#1);",
            "#3=PRODUCT_DEFINITION('','',#2,#9);", "#4=NEXT_ASSEMBLY_USAGE_OCCURRENCE('','','',#3,#77,$);"))
        self.assertEqual(out["summary"]["assembly"], [{"parent": "P-1", "child": "#77", "qty": 1}])
        self.assertEqual((out["summary"]["source_name"], out["summary"]["schema"]), ("", ""))

    def test_commas_in_names_and_lists_do_not_split_a_part(self):
        out = cad.parse("a.stp", step("#1=PRODUCT('P,(1','Plate, thin',(#8,#9),());"))
        self.assertEqual(out["summary"]["parts"], [{"id": "P,(1", "name": "Plate, thin"}])

    def test_a_list_before_a_reference_counts_as_one_value(self):
        out = cad.parse("a.stp", step(
            "#1=PRODUCT('P-1','Pump','',());", "#2=PRODUCT_DEFINITION_FORMATION('',(1,(2,3)),#1);",
            "#3=PRODUCT_DEFINITION('','',#2,#9);", "#4=NEXT_ASSEMBLY_USAGE_OCCURRENCE('','','',#3,#3,$);",
            "#5=CARTESIAN_POINT('',(0.,0.,0.),0.,#3,#3);"))
        self.assertEqual(out["summary"]["assembly"], [{"parent": "Pump", "child": "Pump", "qty": 1}])

    def test_encoded_letters_are_decoded_and_an_unset_name_is_empty(self):
        out = cad.parse("a.stp", step(r"#1=PRODUCT('\X2\00C4\X0\1',$,'',());"))
        self.assertEqual(out["summary"]["parts"], [{"id": "Ä1", "name": ""}])


if __name__ == "__main__":
    unittest.main()
