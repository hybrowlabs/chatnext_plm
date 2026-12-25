# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Small invented 3D models for demos and checks, written as GLB (framework-free).

A solid is a flat outline of (x, z) corners pulled up from one height to another.
"""
import json
import math
import struct


def rectangle(x, z, width, depth):
    return [(x, z), (x, z + depth), (x + width, z + depth), (x + width, z)]


def polygon(x, z, radius, corners):
    turns = [2 * math.pi * i / corners for i in range(corners)]
    return [(x + radius * math.sin(t), z + radius * math.cos(t)) for t in turns]


def extrude(outline, bottom, top):
    """Corners and triangles of a solid, counter-clockwise seen from outside."""
    n = len(outline)
    points = [(x, y, z) for y in (bottom, top) for x, z in outline]
    faces = [(n, n + i, n + i + 1) for i in range(1, n - 1)]
    faces += [(0, i + 1, i) for i in range(1, n - 1)]
    for i in range(n):
        j = (i + 1) % n
        faces += [(i, j, n + j), (i, n + j, n + i)]
    return points, faces


def glb(solids, title="Model"):
    """A binary glTF file with one named node for each (name, (points, faces))."""
    binary, views, accessors, meshes = b"", [], [], []
    for name, (points, faces) in solids:
        corners = struct.pack("<%df" % (3 * len(points)), *(v for p in points for v in p))
        indices = struct.pack("<%dH" % (3 * len(faces)), *(i for f in faces for i in f))
        indices += b"\0" * (-len(indices) % 4)
        for data in (corners, indices):
            views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)})
            binary += data
        meshes.append({"name": name, "primitives": [
            {"attributes": {"POSITION": len(accessors)}, "indices": len(accessors) + 1,
             "material": 0}]})
        accessors += [
            {"bufferView": len(accessors), "componentType": 5126, "count": len(points), "type": "VEC3",
             "min": [min(axis) for axis in zip(*points)], "max": [max(axis) for axis in zip(*points)]},
            {"bufferView": len(accessors) + 1, "componentType": 5123, "count": 3 * len(faces),
             "type": "SCALAR"}]
    text = json.dumps({
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"name": title, "nodes": list(range(len(meshes)))}],
        "nodes": [{"name": m["name"], "mesh": i} for i, m in enumerate(meshes)],
        "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0.45, 0.48, 0.52, 1], "metallicFactor": 0}}],
        "meshes": meshes, "accessors": accessors, "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}]}).encode()
    text += b" " * (-len(text) % 4)
    chunks = (struct.pack("<I4s", len(text), b"JSON") + text
              + struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    return struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks


def bracket_glb(title="Bracket", names=("Plate", "Upright", "Washer", "Bolt")):
    """An angle bracket with six bolts and washers. Give each file its own title:
    Frappe stores files with equal content once, under the first one's name.

    names are those of the four kinds of part; a kind without a name is left out.
    """
    plate, upright, washer, bolt = (*names[:4], *[None] * (4 - len(names)))
    solids = [(plate, extrude(rectangle(0, 0, 120, 70), 0, 8)),
              (upright, extrude(rectangle(0, 0, 8, 70), 8, 60))]
    for number, (x, z) in enumerate(((x, z) for x in (35, 65, 95) for z in (20, 50)), 1):
        solids += [(washer and "%s:%d" % (washer, number), extrude(polygon(x, z, 9, 24), 8, 10)),
                   (bolt and "%s:%d" % (bolt, number), extrude(polygon(x, z, 6, 6), 10, 17))]
    # Drawn in millimetres; GLB files are in metres.
    return glb([(name, ([tuple(v / 1000 for v in p) for p in points], faces))
                for name, (points, faces) in solids if name], title)
