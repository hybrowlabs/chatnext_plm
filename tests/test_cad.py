# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""CAD parsing (synthetic files), file access rules and viewer projection."""
import importlib
import json
import pathlib
import shutil
import struct
import subprocess
import sys
import types
import unittest
from unittest import mock

from chatnext_plm.logic import cad

ROOT = pathlib.Path(__file__).resolve().parent.parent
TRI = (0, 0, 0, 2, 0, 0, 0, 3, 0)


def _dxf(*entities, units=4):
    pairs = [0, "SECTION", 2, "HEADER", 9, "$INSUNITS", 70, units, 0, "ENDSEC",
             0, "SECTION", 2, "ENTITIES"]
    for e in entities:
        pairs += e
    pairs += [0, "ENDSEC", 0, "EOF"]
    return "\n".join(str(p) for p in pairs).encode()


STEP = b"""ISO-10303-21;
HEADER;
FILE_NAME('pump;v2.stp','2026-01-01',(''),(''),'','','');
FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));
ENDSEC;
DATA;
/* comment; with semicolon */
#1=PRODUCT('P-1','Pump','',(#99));
#2=PRODUCT('B-1','Bolt ''M6''','',(#99));
#3=PRODUCT_DEFINITION_FORMATION('','',#1);
#4=PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE('','',#2,.MADE.);
#5=PRODUCT_DEFINITION('d','',#3,#98);
#6=PRODUCT_DEFINITION('d','',#4,#98);
#7=NEXT_ASSEMBLY_USAGE_OCCURRENCE('1','a','',#5,#6,$);
#8=NEXT_ASSEMBLY_USAGE_OCCURRENCE('2','b','',#5,#6,$);
ENDSEC;
END-ISO-10303-21;
"""


def _glb(document):
    body = json.dumps(document).encode()
    body += b" " * (-len(body) % 4)
    return struct.pack("<4sIII4s", b"glTF", 2, 20 + len(body), len(body), b"JSON") + body


def _glb_with_second_json_chunk():
    extra = b'{"images":[{"uri":"https://example.com/a.png"}]}  '
    data = _glb({}) + struct.pack("<I4s", len(extra), b"JSON") + extra
    return data[:8] + struct.pack("<I", len(data)) + data[12:]


def _get_content(raw):
    """Like File.get_content: text unless the caller offers no encodings."""
    def get_content(encodings=None):
        for encoding in ("utf-8", "windows-1250", "latin-1") if encodings is None else encodings:
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw
    return get_content


class TestGlb(unittest.TestCase):
    def test_counts_triangles_and_names_meshes(self):
        out = cad.parse("x.glb", _glb({
            "accessors": [{"count": 6}, {"count": 5}],
            "meshes": [{"name": "Body", "primitives": [{"indices": 0, "attributes": {"POSITION": 1}}]},
                       {"primitives": [{"mode": 5, "attributes": {"POSITION": 1}}]}]}))
        self.assertEqual(out["summary"]["format"], "GLB")
        self.assertEqual(out["summary"]["triangle_count"], 5)
        self.assertEqual(out["summary"]["parts"], [{"name": "Body"}])

    def test_rejects_malformed_files_and_external_links(self):
        for data in (b"nope", _glb([]), _glb({"meshes": [{"primitives": [{}]}]}),
                     _glb({"images": [{"uri": "https://example.com/a.png"}]}),
                     _glb({"buffers": [{"uri": "a.bin"}]}),
                     _glb_with_second_json_chunk()):
            with self.assertRaises(cad.CadError):
                cad.parse("x.glb", data)


class TestParsers(unittest.TestCase):
    def test_binary_and_ascii_stl(self):
        binary = b"\0" * 80 + struct.pack("<I", 1) + struct.pack("<12fH", 0, 0, 1, *TRI, 0)
        text = "solid a\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 2 0 0\nvertex 0 3 0\nendloop\nendfacet\nendsolid a"
        for data in (binary, text.encode()):
            out = cad.parse("x.STL", data)
            self.assertEqual(out["summary"]["triangle_count"], 1)
            self.assertEqual(out["summary"]["bounding_box"]["size"], [2, 3, 0])
            self.assertEqual(out["geometry"]["triangles"], list(TRI))

    def test_obj_quad_and_negative_indices(self):
        out = cad.parse("x.obj", b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1/1 2/2 3/3 4/4\nl -1 -2\n")
        self.assertEqual(out["summary"]["triangle_count"], 2)
        self.assertEqual(out["summary"]["segment_count"], 1)

    def test_dxf_entities_units_and_skips(self):
        data = _dxf([0, "LINE", 10, 0, 20, 0, 11, 5, 21, 0],
                    [0, "LWPOLYLINE", 90, 3, 70, 1, 10, 0, 20, 0, 10, 1, 20, 0, 10, 1, 20, 1],
                    [0, "CIRCLE", 10, 0, 20, 0, 40, 2], [0, "TEXT", 1, "hi"])
        summary = cad.parse("x.dxf", data)["summary"]
        self.assertEqual(summary["units"], "mm")
        self.assertEqual(summary["segment_count"], 1 + 3 + 48)
        self.assertEqual(summary["notes"], ["Not included in the counts and size: TEXT x1"])

    def test_step_structure(self):
        summary = cad.parse("x.step", STEP)["summary"]
        self.assertEqual([p["name"] for p in summary["parts"]], ["Pump", "Bolt 'M6'"])
        self.assertEqual(summary["assembly"], [{"parent": "Pump", "child": "Bolt 'M6'", "qty": 2}])
        self.assertEqual(summary["source_name"], "pump;v2.stp")
        self.assertEqual(summary["schema"], "AUTOMOTIVE_DESIGN")
        # The browser does draw STEP solids, so the note speaks only for this summary.
        self.assertEqual(summary["notes"], ["This summary lists STEP parts and structure; solids are not measured."])

    def test_rejects_bad_input(self):
        for name, data in (("a.sldprt", b""), ("a.stl", b"junk"), ("a.obj", b"v 0 0 0\nf 1 2 3"),
                           ("a.obj", b"v 0 0 nan\nl 1 1"), ("a.dxf", b"AutoCAD Binary DXF"),
                           ("a.dxf", b"x\ny\n"), ("a.step", b"ISO-10303-21;\n'open"),
                           ("a.stl", b"0" * (cad.MAX_BYTES + 1))):
            with self.assertRaises(cad.CadError, msg=(name, data[:20])):
                cad.parse(name, data)

    def test_missing_codes_are_reported_not_raised(self):
        for entity in ([0, "CIRCLE", 10, 0, 20, 0], [0, "ARC", 40, 1]):
            with self.assertRaises(cad.CadError):
                cad.parse("x.dxf", _dxf(entity))

    def test_expansion_is_capped(self):
        circles = [[0, "CIRCLE", 10, 0, 20, 0, 40, 1]] * (cad.MAX_PARSED // 48 + 1)
        with self.assertRaises(cad.CadError):
            cad.parse("x.dxf", _dxf(*circles))

    def test_large_mesh_is_thinned_but_counted(self):
        n = cad.MAX_TRIANGLES * 2 + 1
        data = b"\0" * 80 + struct.pack("<I", n) + struct.pack("<12fH", 0, 0, 1, *TRI, 0) * n
        out = cad.parse("x.stl", data)
        self.assertEqual(out["summary"]["triangle_count"], n)
        self.assertLessEqual(len(out["geometry"]["triangles"]) // 9, cad.MAX_TRIANGLES)


def _forget_extensions():
    """It binds ``frappe`` on import, so a copy from another test's stub must go."""
    sys.modules.pop("chatnext_plm.extensions", None)
    package = sys.modules.get("chatnext_plm")
    if package:
        vars(package).pop("extensions", None)


class TestFileAccess(unittest.TestCase):
    def setUp(self):
        self.files = {}
        frappe = types.ModuleType("frappe")
        frappe._ = lambda s: s
        frappe.PermissionError = PermissionError

        def throw(msg, exc=Exception):
            raise exc(msg)

        frappe.throw = throw
        frappe.get_all = lambda dt, filters, pluck: [n for n in self.files]
        frappe.get_doc = lambda dt, name: self.files[name]
        frappe.log_error = lambda **k: None
        frappe.db = types.SimpleNamespace(get_single_value=lambda *a: None)
        frappe.whitelist = lambda *a, **k: (lambda f: f)
        frappe.get_hooks = lambda name: []
        _forget_extensions()
        self.saved = sys.modules.get("frappe")
        sys.modules["frappe"] = frappe
        sys.modules.pop("chatnext_plm.integration.cad_files", None)
        self.mod = importlib.import_module("chatnext_plm.integration.cad_files")

    def tearDown(self):
        sys.modules.pop("chatnext_plm.integration.cad_files", None)
        sys.modules.pop("frappe", None)
        if self.saved:
            sys.modules["frappe"] = self.saved

    def _file(self, owner="other", attached=None, readable=False):
        self.files["f"] = types.SimpleNamespace(
            owner=owner, attached_to_doctype="PLM Document" if attached else None,
            attached_to_name=attached, file_size=10,
            has_permission=lambda p: readable, get_content=_get_content(b"data"))

    def test_someone_elses_private_file_is_refused(self):
        self._file()
        with self.assertRaises(PermissionError):
            self.mod.read_version_file("D1", "/private/files/a.stl", "eng")

    def test_allowed_routes(self):
        for kwargs in ({"owner": "eng"}, {"attached": "D1"}, {"readable": True}):
            self._file(**kwargs)
            self.assertEqual(self.mod.read_version_file("D1", "/a.stl", "eng"), b"data")

    def test_a_file_of_another_record_is_not_this_documents_file(self):
        for doctype, name in (("PLM Document", "D2"), ("Item", "D1")):
            self._file(attached=name)
            self.files["f"].attached_to_doctype = doctype
            with self.assertRaises(PermissionError, msg=doctype):
                self.mod.read_version_file("D1", "/a.stl", "eng")

    def test_only_records_of_the_same_file_are_looked_at(self):
        asked = []
        self.mod.frappe.get_all = lambda doctype, filters, pluck: asked.append((doctype, filters)) or []
        with self.assertRaises(PermissionError):
            self.mod.version_file("D1", "/a.stl", "eng")
        self.assertEqual(asked, [("File", {"file_url": "/a.stl"})])

    def test_a_file_of_exactly_the_limit_is_read(self):
        self.mod.check_size(self.mod.size_limit())
        with self.assertRaises(self.mod.cad.CadError):
            self.mod.check_size(self.mod.size_limit() + 1)

    def test_text_content_is_returned_as_bytes(self):
        self._file(owner="eng")
        self.files["f"].get_content = _get_content("solid é")
        self.assertEqual(self.mod.read_version_file("D1", "/a.stl", "eng"), "solid é".encode("utf-8"))

    def test_a_copy_on_another_record_is_not_asked_about(self):
        # Asking about a File the caller cannot read leaves a permission message for them.
        asked = []
        for name, owner, attached in (("item", "other", None), ("own", "other", "D1")):
            self._file(owner=owner, attached=attached)
            self.files[name] = self.files.pop("f")
            self.files[name].has_permission = lambda p, name=name: asked.append(name)
        self.assertIs(self.mod.version_file("D1", "/a.stl", "eng"), self.files["own"])
        self.assertEqual(asked, [])

    def test_binary_content_is_not_transcoded(self):
        raw = bytes(range(0x80, 0x100))
        self._file(owner="eng")
        self.files["f"].get_content = _get_content(raw)
        self.assertEqual(self.mod.read_version_file("D1", "/a.stl", "eng"), raw)

    def test_summary_never_blocks_check_in(self):
        self._file(owner="eng")
        self.assertIsNone(self.mod.summary_json("D1", "/a.pdf", "eng"))
        self.assertIn("error", json.loads(self.mod.summary_json("D1", "/a.stl", "eng")))

    def test_a_parser_that_crashes_is_logged_and_does_not_block_check_in(self):
        self._file(owner="eng")
        logged = []
        self.mod.frappe.log_error = lambda **k: logged.append(k["title"])
        with mock.patch.object(self.mod.cad, "parse", side_effect=IndexError):
            self.assertIsNone(self.mod.summary_json("D1", "/a.stl", "eng"))
        self.assertEqual(logged, ["CAD summary failed"])

    def test_names_inside_the_file_stay_out_of_the_stored_summary(self):
        self._file(owner="eng")
        summary = {"format": "STEP", "parts": [{"name": "Secret"}], "assembly": [{"parent": "Secret"}],
                   "source_name": "secret.step"}
        with mock.patch.object(self.mod.cad, "parse", return_value={"summary": summary}):
            self.assertEqual(json.loads(self.mod.summary_json("D1", "/a.step", "eng")), {"format": "STEP"})

    def test_a_damaged_file_has_no_preview(self):
        self._file(owner="eng")
        self.mod.frappe.throw = mock.Mock(side_effect=PermissionError)
        row = types.SimpleNamespace(version=1, file="/a.stl", checked_in_by="eng")
        with self.assertRaises(PermissionError):
            self.mod.preview("D1", row, "address")
        self.assertIn("STL", self.mod.frappe.throw.call_args.args[0])


class TestDrawingSource(unittest.TestCase):
    def test_decodes_utf8_and_code_page_files(self):
        self.assertEqual(cad.drawing_text("\ufeff\u00d8 5".encode("utf-8")), "\u00d8 5")
        self.assertEqual(cad.drawing_text("\u00d8 5".encode("cp1252")), "\u00d8 5")

    def test_bundle_imports_are_pinned_exactly(self):
        deps = json.loads((ROOT / "package.json").read_text())["dependencies"]
        bundles = sorted((ROOT / "chatnext_plm/public/js").glob("*.bundle.js"))
        source = "".join(path.read_text() for path in bundles)
        for name, version in deps.items():
            self.assertRegex(version, r"^\d+\.\d+\.\d+$")
            # Imported by a bundle, or served from node_modules by path.
            self.assertTrue('from "%s"' % name in source or "node_modules/%s/" % name in source, name)
            self.assertIn('%s@%s' % (name, version), (ROOT / "yarn.lock").read_text())


class TestPreviewApi(unittest.TestCase):
    def setUp(self):
        frappe = types.ModuleType("frappe")
        frappe._ = lambda s: s
        frappe.whitelist = lambda *a, **k: (lambda f: f)
        row = types.SimpleNamespace(version=1, file="/private/files/a.dxf", checked_in_by="eng")
        self.row = row
        document = types.SimpleNamespace(
            name="D1", version=1, versions=[row], check_permission=lambda p: None)
        frappe.get_doc = lambda *a: types.SimpleNamespace(insert=lambda **k: None) if len(a) == 1 else document
        frappe.session = types.SimpleNamespace(user="u@example.com")
        frappe.local = types.SimpleNamespace(flags=types.SimpleNamespace())
        frappe.utils = types.SimpleNamespace(now_datetime=lambda: None)
        frappe.get_hooks = lambda name: []
        _forget_extensions()
        guard = types.ModuleType("chatnext_plm.api.guard")
        guard.require_roles = lambda *roles: None
        guard.require_names = lambda *names: None
        package = importlib.import_module("chatnext_plm.integration")
        self.real_files = package.__dict__.get("cad_files")
        stubs = {"frappe": frappe, guard.__name__: guard}
        fresh = ["chatnext_plm.integration.cad_files", "chatnext_plm.integration.download_log",
                 "chatnext_plm.api.cad"]
        self.saved = {name: sys.modules.get(name) for name in [*stubs, *fresh]}
        sys.modules.update(stubs)
        for name in fresh:
            sys.modules.pop(name, None)
            # `from package import module` reads the attribute first.
            vars(package).pop(name.rsplit(".", 1)[1], None)
        files = importlib.import_module("chatnext_plm.integration.cad_files")
        files.read_version_file = lambda *a: self.data
        self.api = importlib.import_module("chatnext_plm.api.cad")

    def tearDown(self):
        package = sys.modules["chatnext_plm.integration"]
        vars(package).pop("download_log")
        if self.real_files:
            package.cad_files = self.real_files
        else:
            del package.cad_files
        for name, module in self.saved.items():
            sys.modules.pop(name, None)
            if module:
                sys.modules[name] = module

    def test_only_flat_dxf_returns_its_source(self):
        self.data = _dxf([0, "TEXT", 1, "hi"])
        self.assertEqual(self.api.get_preview("D1")["drawing"], self.data.decode())
        self.data = _dxf([0, "3DFACE", 10, 0, 20, 0, 11, 1, 21, 0, 12, 0, 22, 1])
        self.assertNotIn("drawing", self.api.get_preview("D1"))

    def test_3d_formats_point_the_browser_at_the_download(self):
        stl = b"\0" * 80 + struct.pack("<I", 1) + struct.pack("<12fH", 0, 0, 1, *TRI, 0)
        row = self.row
        for name, data in (("a.stl", stl), ("a.step", STEP), ("a.glb", _glb({}))):
            row.file, self.data = "/private/files/" + name, data
            self.assertEqual(self.api.get_preview("D1")["model"],
                             "/api/method/chatnext_plm.api.cad.download_model?document=D1&version=1")
        row.file, self.data = "/private/files/a.obj", b"v 0 0 0\nv 1 0 0\nl 1 2"
        self.assertNotIn("model", self.api.get_preview("D1"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestViewerProjection(unittest.TestCase):
    def test_projection_centres_and_orders(self):
        script = (
            "const v=require(process.argv[1]);"
            "const g={triangles:[0,0,1,2,0,1,0,2,1, 0,0,0,2,0,0,0,2,0],segments:[]};"
            "console.log(JSON.stringify(v.project(g,{yaw:0,pitch:0,zoom:1},100,100)))")
        out = subprocess.run(["node", "-e", script, str(ROOT / "chatnext_plm/public/js/cad_viewer.js")],
                             capture_output=True, text=True, check=True).stdout
        shapes = json.loads(out)
        self.assertLess(shapes[0]["depth"], shapes[1]["depth"])
        self.assertEqual(shapes[0]["shade"], 1)
        for x, y in shapes[0]["points"]:
            self.assertTrue(0 <= x <= 100 and 0 <= y <= 100)


if __name__ == "__main__":
    unittest.main()
