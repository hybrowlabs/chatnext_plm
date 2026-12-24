# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free parsing of open CAD exchange formats: STL, OBJ, DXF, STEP.

``parse(filename, data)`` returns ``{"summary": ..., "geometry": ...}``.
``geometry`` holds flat coordinate lists: ``triangles`` (9 numbers each) and
``segments`` (6 numbers each), thinned to the display limits. STEP solids need
a geometry kernel, so STEP yields metadata and assembly structure only.
"""

import io
import json
import math
import re
import struct

MAX_BYTES = 50 * 1024 * 1024  # hard cap; PLM Settings chooses a limit up to this
DEFAULT_MB = 25
MAX_TRIANGLES = 40000
MAX_SEGMENTS = 40000
MAX_LISTED = 200
# Parsing stops here, so a small file cannot expand without bound.
MAX_PARSED = 1000000
MAX_ENTITY_CODES = 200000
EXTENSIONS = {"stl": "STL", "obj": "OBJ", "dxf": "DXF", "stp": "STEP", "step": "STEP",
              "glb": "GLB"}
DXF_UNITS = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}


class CadError(Exception):
    """The file cannot be parsed; the message is user-facing."""


def _extension(filename):
    name = (filename or "").split("?")[0]
    return name.rsplit(".", 1)[-1].lower() if "." in name else None


def format_of(filename, extra=None):
    """Format name for a supported file name or URL, else None.

    ``extra`` maps further extensions to parsers; it cannot replace a built-in one.
    """
    extension = _extension(filename)
    if extension in EXTENSIONS:
        return EXTENSIONS[extension]
    return extension.upper() if extra and extension in extra else None


class _Shapes:
    """Counts and bounds every shape but keeps only an even sample of them."""

    def __init__(self, limit):
        self.limit, self.count, self.stride, self.kept = limit, 0, 1, []
        self.low, self.high = [math.inf] * 3, [-math.inf] * 3

    def append(self, shape):
        if self.count >= MAX_PARSED:
            raise CadError("The model has too much geometry to parse.")
        for i, value in enumerate(shape):
            if not math.isfinite(value):
                raise CadError("The file contains invalid coordinates.")
            axis = i % 3
            if value < self.low[axis]:
                self.low[axis] = value
            if value > self.high[axis]:
                self.high[axis] = value
        if not self.count % self.stride:
            self.kept.append(shape)
            if len(self.kept) > self.limit:
                del self.kept[1::2]
                self.stride *= 2
        self.count += 1

    def extend(self, shapes):
        for shape in shapes:
            self.append(shape)

    def flat(self):
        return [value for shape in self.kept for value in shape]


def size_limit(setting_mb):
    """Largest model file in bytes for a PLM Settings value in MB."""
    mb = int(setting_mb or 0)
    return min((mb if mb > 0 else DEFAULT_MB) * 1024 * 1024, MAX_BYTES)


def parse(filename, data, extra=None):
    """``extra``: ``{extension: parser(data, triangles, segments) -> summary dict}``."""
    fmt = format_of(filename, extra)
    if not fmt:
        raise CadError("Unsupported CAD format. Use STL, OBJ, DXF, STEP or GLB.")
    if len(data) > MAX_BYTES:
        raise CadError("The file is too large to parse.")
    parser = {"STL": _stl, "OBJ": _obj, "DXF": _dxf, "STEP": _step, "GLB": _glb}.get(fmt)
    parser = parser or extra[_extension(filename)]
    try:
        triangles, segments = _Shapes(MAX_TRIANGLES), _Shapes(MAX_SEGMENTS)
        result = parser(data, triangles, segments)
    except (ValueError, LookupError, ArithmeticError, TypeError, AttributeError,
            struct.error, RecursionError):
        raise CadError("The %s file is malformed." % fmt)
    return _finish(fmt, result, triangles, segments)


def _finish(fmt, result, triangles, segments):
    summary = {"format": fmt, "triangle_count": triangles.count, "segment_count": segments.count,
               "bounding_box": _bbox(triangles, segments), "units": None,
               "parts": [], "assembly": [], "notes": []}
    summary.update(result)
    geometry = {"triangles": triangles.flat(), "segments": segments.flat()}
    if triangles.stride > 1 or segments.stride > 1:
        summary["notes"].append("The preview shows a sample of the geometry.")
    for key in ("parts", "assembly"):
        if len(summary[key]) > MAX_LISTED:
            summary[key] = summary[key][:MAX_LISTED]
            summary["notes"].append("Only the first %d %s entries are listed." % (MAX_LISTED, key))
    return {"summary": summary, "geometry": geometry}


def _bbox(triangles, segments):
    if not triangles.count + segments.count:
        return None
    low = [min(a, b) for a, b in zip(triangles.low, segments.low)]
    high = [max(a, b) for a, b in zip(triangles.high, segments.high)]
    return {"min": low, "max": high, "size": [h - l for l, h in zip(low, high)]}


def _text(data):
    return data.decode("utf-8", errors="replace")


def drawing_text(data):
    """DXF source as text. Files older than AC1021 use a code page, not UTF-8."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _lines(data):
    """Lines decoded lazily, so large files are not split into one big list."""
    return io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="replace")


def _glb_document(data):
    magic, version, length = struct.unpack_from("<4sII", data)
    if magic != b"glTF" or version != 2 or length != len(data):
        raise CadError("The GLB file is malformed.")
    chunks, offset = [], 12
    while offset < length:
        size, kind = struct.unpack_from("<I4s", data, offset)
        chunks.append((kind, data[offset + 8:offset + 8 + size]))
        offset += 8 + size
    # The browser loader would let a second JSON chunk replace the checked one.
    if [kind == b"JSON" for kind, _ in chunks] != [i == 0 for i in range(len(chunks))]:
        raise CadError("The GLB file is malformed.")
    return json.loads(chunks[0][1].decode("utf-8"))


def _glb(data, triangles, segments):
    """Counts and mesh names only; the browser draws the model."""
    document = _glb_document(data)
    # A linked file would be fetched by every viewer's browser.
    for item in document.get("buffers", []) + document.get("images", []):
        if "uri" in item and not item["uri"].startswith("data:"):
            raise CadError("The GLB file links to external files.")
    accessors = document.get("accessors", [])
    count, parts = 0, []
    for mesh in document.get("meshes", []):
        for primitive in mesh["primitives"]:
            mode = primitive.get("mode", 4)
            if mode in (4, 5, 6):
                index = primitive.get("indices", primitive["attributes"].get("POSITION"))
                points = accessors[index]["count"]
                count += points // 3 if mode == 4 else max(0, points - 2)
        if mesh.get("name"):
            parts.append({"name": str(mesh["name"])})
    return {"triangle_count": count, "parts": parts, "units": "m"}


def _stl(data, triangles, segments):
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if 84 + 50 * count == len(data):
            triangles.extend(struct.unpack_from("<9f", data, 96 + 50 * i) for i in range(count))
            return {}
    if not data[:1024].lstrip().lower().startswith(b"solid"):
        raise CadError("The STL file is neither valid binary nor ASCII.")
    vertices = []
    parts = []
    for line in _lines(data):
        words = line.split()
        if not words:
            continue
        if words[0].lower() == "vertex":
            vertices.append((float(words[1]), float(words[2]), float(words[3])))
            if len(vertices) == 3:
                triangles.append(vertices[0] + vertices[1] + vertices[2])
                vertices = []
        elif words[0].lower() == "solid" and len(words) > 1 and len(parts) <= MAX_LISTED:
            parts.append({"name": " ".join(words[1:])})
    if vertices or not triangles.count:
        raise CadError("The STL file has no complete triangles.")
    return {"parts": parts}


def _obj(data, triangles, segments):
    vertices, parts = [], []

    def vertex(token):
        index = int(token.split("/")[0])
        if index == 0:
            raise ValueError("OBJ indices start at 1")
        return vertices[index - 1 if index > 0 else index]

    for line in _lines(data):
        words = line.split()
        if not words:
            continue
        key = words[0]
        if key == "v":
            if len(vertices) >= MAX_PARSED:
                raise CadError("The model has too much geometry to parse.")
            vertices.append((float(words[1]), float(words[2]), float(words[3])))
        elif key == "f":
            face = [vertex(w) for w in words[1:]]
            triangles.extend(face[0] + face[i] + face[i + 1] for i in range(1, len(face) - 1))
        elif key == "l":
            line_points = [vertex(w) for w in words[1:]]
            segments.extend(a + b for a, b in zip(line_points, line_points[1:]))
        elif key == "o" and len(words) > 1 and len(parts) <= MAX_LISTED:
            parts.append({"name": " ".join(words[1:])})
    if not triangles.count and not segments.count:
        raise CadError("The OBJ file has no faces or lines.")
    return {"parts": parts}


def _dxf_pairs(data):
    if data.startswith(b"AutoCAD Binary DXF"):
        raise CadError("Binary DXF is not supported; save as ASCII DXF.")
    lines = iter(_lines(data))
    for code, value in zip(lines, lines):
        if code.strip():
            yield int(code), value.strip()


def _dxf_entities(data, header):
    """Yield (type, [(code, value)]) one entity at a time; fill in the header."""
    section, naming, variable, entity = None, False, None, None
    for code, value in _dxf_pairs(data):
        if naming:
            section, naming = value, False
        elif variable == "$INSUNITS":
            header["units"] = DXF_UNITS.get(int(value))
        variable = value if code == 9 else None
        if code == 0 and value in ("SECTION", "ENDSEC"):
            if entity:
                yield entity
            entity, section, naming = None, None, value == "SECTION"
        elif section == "ENTITIES":
            if code == 0:
                if entity:
                    yield entity
                entity = (value, [])
            elif entity:
                if len(entity[1]) >= MAX_ENTITY_CODES:
                    raise CadError("A DXF entity is too large to parse.")
                entity[1].append((code, value))
    if entity:
        yield entity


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


def _dxf(data, triangles, segments):
    header, skipped, seen = {}, {}, False
    polyline, closed = None, False
    for kind, items in _dxf_entities(data, header):
        seen = True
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
            if len(polyline) >= MAX_ENTITY_CODES:
                raise CadError("A DXF entity is too large to parse.")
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
    if not seen:
        raise CadError("The DXF file has no entities.")
    notes = []
    if skipped:
        notes.append("Not included in the counts and size: " + ", ".join("%s x%d" % kv for kv in sorted(skipped.items())))
    return {"units": header.get("units"), "notes": notes}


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


def _step(data, triangles, segments):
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
        "notes": ["This summary lists STEP parts and structure; solids are not measured."],
    }
