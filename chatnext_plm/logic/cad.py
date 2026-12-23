# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free parsing of open CAD exchange formats: STL, OBJ, DXF, STEP.

``parse(filename, data)`` returns ``{"summary": ..., "geometry": ...}``.
``geometry`` holds flat coordinate lists: ``triangles`` (9 numbers each) and
``segments`` (6 numbers each), thinned to the display limits. STEP solids need
a geometry kernel, so STEP yields metadata and assembly structure only.
"""

import math
import re
import struct

MAX_BYTES = 25 * 1024 * 1024
MAX_TRIANGLES = 40000
MAX_SEGMENTS = 40000
MAX_LISTED = 200
EXTENSIONS = {"stl": "STL", "obj": "OBJ", "dxf": "DXF", "stp": "STEP", "step": "STEP"}
DXF_UNITS = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}


class CadError(Exception):
    """The file cannot be parsed; the message is user-facing."""


def format_of(filename):
    """Format name for a supported file name or URL, else None."""
    name = (filename or "").split("?")[0]
    return EXTENSIONS.get(name.rsplit(".", 1)[-1].lower()) if "." in name else None


def parse(filename, data):
    fmt = format_of(filename)
    if not fmt:
        raise CadError("Unsupported CAD format. Use STL, OBJ, DXF or STEP.")
    if len(data) > MAX_BYTES:
        raise CadError("The file is too large to parse.")
    parser = {"STL": _stl, "OBJ": _obj, "DXF": _dxf, "STEP": _step}[fmt]
    try:
        result = parser(data)
    except (ValueError, IndexError, struct.error, RecursionError):
        raise CadError("The %s file is malformed." % fmt)
    return _finish(fmt, result)


def _finish(fmt, result):
    triangles = result.pop("triangles", [])
    segments = result.pop("segments", [])
    bbox = _bbox(triangles + segments)
    summary = {"format": fmt, "triangle_count": len(triangles), "segment_count": len(segments),
               "bounding_box": bbox, "units": None, "parts": [], "assembly": [], "notes": []}
    summary.update(result)
    geometry = {"triangles": _thin(triangles, MAX_TRIANGLES), "segments": _thin(segments, MAX_SEGMENTS)}
    if len(triangles) > MAX_TRIANGLES or len(segments) > MAX_SEGMENTS:
        summary["notes"].append("The preview shows a sample of the geometry.")
    for key in ("parts", "assembly"):
        if len(summary[key]) > MAX_LISTED:
            summary[key] = summary[key][:MAX_LISTED]
            summary["notes"].append("Only the first %d %s entries are listed." % (MAX_LISTED, key))
    return {"summary": summary, "geometry": geometry}


def _thin(shapes, limit):
    step = max(1, math.ceil(len(shapes) / limit))
    return [value for shape in shapes[::step] for value in shape]


def _bbox(shapes):
    if not shapes:
        return None
    low = [math.inf] * 3
    high = [-math.inf] * 3
    for shape in shapes:
        for i, value in enumerate(shape):
            if not math.isfinite(value):
                raise CadError("The file contains invalid coordinates.")
            low[i % 3] = min(low[i % 3], value)
            high[i % 3] = max(high[i % 3], value)
    return {"min": low, "max": high, "size": [h - l for l, h in zip(low, high)]}


def _text(data):
    return data.decode("utf-8", errors="replace")


def _stl(data):
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if 84 + 50 * count == len(data):
            return {"triangles": [struct.unpack_from("<9f", data, 96 + 50 * i) for i in range(count)]}
    text = _text(data)
    if not text.lstrip().lower().startswith("solid"):
        raise CadError("The STL file is neither valid binary nor ASCII.")
    vertices = []
    parts = []
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if words[0].lower() == "vertex":
            vertices.append((float(words[1]), float(words[2]), float(words[3])))
        elif words[0].lower() == "solid" and len(words) > 1:
            parts.append({"name": " ".join(words[1:])})
    if len(vertices) % 3 or not vertices:
        raise CadError("The STL file has no complete triangles.")
    return {"triangles": [vertices[i] + vertices[i + 1] + vertices[i + 2]
                          for i in range(0, len(vertices), 3)], "parts": parts}


def _obj(data):
    vertices, triangles, segments, parts = [], [], [], []

    def vertex(token):
        index = int(token.split("/")[0])
        if index == 0:
            raise ValueError("OBJ indices start at 1")
        return vertices[index - 1 if index > 0 else index]

    for line in _text(data).splitlines():
        words = line.split()
        if not words:
            continue
        key = words[0]
        if key == "v":
            vertices.append((float(words[1]), float(words[2]), float(words[3])))
        elif key == "f":
            face = [vertex(w) for w in words[1:]]
            triangles.extend(face[0] + face[i] + face[i + 1] for i in range(1, len(face) - 1))
        elif key == "l":
            line_points = [vertex(w) for w in words[1:]]
            segments.extend(a + b for a, b in zip(line_points, line_points[1:]))
        elif key == "o" and len(words) > 1:
            parts.append({"name": " ".join(words[1:])})
    if not triangles and not segments:
        raise CadError("The OBJ file has no faces or lines.")
    return {"triangles": triangles, "segments": segments, "parts": parts}


def _dxf_pairs(data):
    if data.startswith(b"AutoCAD Binary DXF"):
        raise CadError("Binary DXF is not supported; save as ASCII DXF.")
    lines = _text(data).splitlines()
    return [(int(lines[i]), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)
            if lines[i].strip()]


def _point(codes, offset=0):
    return (float(codes.get(10 + offset, 0)), float(codes.get(20 + offset, 0)),
            float(codes.get(30 + offset, 0)))


def _arc(codes, start, end):
    cx, cy, cz = _point(codes)
    radius = float(codes[40])
    sweep = (end - start) % 360 or 360
    steps = max(2, int(sweep / 7.5))
    points = [(cx + radius * math.cos(math.radians(start + sweep * i / steps)),
               cy + radius * math.sin(math.radians(start + sweep * i / steps)), cz)
              for i in range(steps + 1)]
    return [a + b for a, b in zip(points, points[1:])]


def _dxf(data):
    pairs = _dxf_pairs(data)
    units = None
    section = None
    entities = []  # (type, [(code, value)])
    for i, (code, value) in enumerate(pairs):
        if code == 9 and value == "$INSUNITS" and i + 1 < len(pairs):
            units = DXF_UNITS.get(int(pairs[i + 1][1]))
        if code == 0 and value == "SECTION":
            section = pairs[i + 1][1] if i + 1 < len(pairs) else None
        elif code == 0 and value == "ENDSEC":
            section = None
        elif section == "ENTITIES":
            if code == 0:
                entities.append((value, []))
            elif entities:
                entities[-1][1].append((code, value))

    segments, triangles, skipped = [], [], {}
    polyline, closed = None, False
    for kind, items in entities:
        codes = dict(items)
        if kind == "LINE":
            segments.append(_point(codes) + _point(codes, 1))
        elif kind == "CIRCLE":
            segments.extend(_arc(codes, 0, 360))
        elif kind == "ARC":
            segments.extend(_arc(codes, float(codes[50]), float(codes[51])))
        elif kind == "LWPOLYLINE":
            z = float(codes.get(38, 0))
            xs = [float(v) for c, v in items if c == 10]
            ys = [float(v) for c, v in items if c == 20]
            points = [(x, y, z) for x, y in zip(xs, ys)]
            if int(codes.get(70, 0)) & 1 and points:
                points.append(points[0])
            segments.extend(a + b for a, b in zip(points, points[1:]))
        elif kind == "POLYLINE":
            polyline, closed = [], bool(int(codes.get(70, 0)) & 1)
        elif kind == "VERTEX" and polyline is not None:
            polyline.append(_point(codes))
        elif kind == "SEQEND" and polyline is not None:
            if closed and polyline:
                polyline.append(polyline[0])
            segments.extend(a + b for a, b in zip(polyline, polyline[1:]))
            polyline = None
        elif kind == "3DFACE":
            a, b, c = _point(codes), _point(codes, 1), _point(codes, 2)
            triangles.append(a + b + c)
            d = _point(codes, 3) if 13 in codes else c
            if d != c:
                triangles.append(a + c + d)
        else:
            skipped[kind] = skipped.get(kind, 0) + 1
    if not entities:
        raise CadError("The DXF file has no entities.")
    notes = []
    if skipped:
        notes.append("Not drawn: " + ", ".join("%s x%d" % kv for kv in sorted(skipped.items())))
    return {"segments": segments, "triangles": triangles, "units": units, "notes": notes}


# Strings and comments are consumed whole so that ";" inside them is ignored.
_STEP_TOKEN = re.compile(r"'[^']*'|/\*(?:.*?\*/|.*)|;|[^';/]+|/|'", re.S)


def _step_statements(text):
    current = []
    for match in _STEP_TOKEN.finditer(text):
        token = match.group()
        if token == "'":
            raise ValueError("unterminated string")
        if token == ";":
            yield "".join(current).strip()
            current = []
        elif not token.startswith("/*"):
            current.append(token)


def _step_args(body):
    """Split the text between the outer parentheses at top-level commas."""
    args, depth, start, quoted = [], 0, 0, False
    for i, char in enumerate(body):
        if char == "'":
            quoted = not quoted
        elif quoted:
            continue
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and not depth:
            args.append(body[start:i].strip())
            start = i + 1
    args.append(body[start:].strip())
    return args


def _step_string(value):
    if len(value) < 2 or value[0] != "'":
        return ""
    value = value[1:-1].replace("''", "'")
    return re.sub(
        r"\\X2\\((?:[0-9A-F]{4})+)\\X0\\",
        lambda m: bytes.fromhex(m.group(1)).decode("utf-16-be", errors="replace"), value)


def _step(data):
    text = _text(data)
    if not text.lstrip().startswith("ISO-10303-21"):
        raise CadError("Not a STEP (ISO 10303-21) file.")
    header = {}
    products, formations, definitions, usages = {}, {}, {}, []
    entity = re.compile(r"(?:#(\d+)\s*=\s*)?([A-Z_0-9]+)\s*\((.*)\)\Z", re.S)
    for statement in _step_statements(text):
        match = entity.match(statement)
        if not match:
            continue
        ident, kind, body = match.groups()
        if ident is None:
            header[kind] = _step_args(body)
        elif kind == "PRODUCT":
            args = _step_args(body)
            products[ident] = {"id": _step_string(args[0]), "name": _step_string(args[1])}
        elif kind.startswith("PRODUCT_DEFINITION_FORMATION"):
            formations[ident] = _step_args(body)[2].lstrip("#")
        elif kind == "PRODUCT_DEFINITION":
            definitions[ident] = _step_args(body)[2].lstrip("#")
        elif kind == "NEXT_ASSEMBLY_USAGE_OCCURRENCE":
            args = _step_args(body)
            usages.append((args[3].lstrip("#"), args[4].lstrip("#")))

    def name_of(definition):
        product = products.get(formations.get(definitions.get(definition)))
        return (product["name"] or product["id"]) if product else "#" + definition

    quantities = {}
    for parent, child in usages:
        key = (name_of(parent), name_of(child))
        quantities[key] = quantities.get(key, 0) + 1
    name = header.get("FILE_NAME", [])
    schema = header.get("FILE_SCHEMA", [""])[0]
    return {
        "parts": list(products.values()),
        "assembly": [{"parent": p, "child": c, "qty": q} for (p, c), q in quantities.items()],
        "source_name": _step_string(name[0]) if name else "",
        "schema": ", ".join(re.findall(r"'([^']*)'", schema)),
        "notes": ["STEP solids are not rendered; metadata and structure only."],
    }
