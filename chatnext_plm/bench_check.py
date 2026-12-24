# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Checks that need a real site, run by scripts/bench_check.sh on a throwaway one.

Each function raises AssertionError on failure. They create records and commit,
so they refuse to run unless the site sets ``allow_tests``.
"""
import json
import os
import pathlib
import struct
import time

import frappe

APP = pathlib.Path(__file__).resolve().parent
STL = """solid gate
facet normal 0 0 1
outer loop
vertex 0 0 0
vertex 10 0 0
vertex 0 10 0
endloop
endfacet
endsolid gate
"""
# The most triangles the parser takes: 50 MB as a binary STL, twice the default limit.
LARGE_TRIANGLES = 1000000
LARGE_BYTES = 84 + 50 * LARGE_TRIANGLES


def _expect(condition, message):
    # Not the assert statement: it vanishes under python -O.
    if not condition:
        raise AssertionError(message)


def _throwaway_only():
    _expect(frappe.conf.get("allow_tests"), "Set allow_tests on a throwaway site first")


def shipped_records():
    """(doctype, name) of every record the app ships as a JSON file."""
    paths = [*(APP / "chatnext_plm").rglob("*.json"), *(APP / "fixtures").glob("*.json"),
             *(APP.parent / "studio").rglob("*.json")]
    for path in sorted(paths):
        data = json.loads(path.read_text())
        for record in data if isinstance(data, list) else [data]:
            doctype = record.get("doctype")
            name = record.get("page_name" if doctype == "Studio Page" else "name")
            if doctype and name:
                yield doctype, name


def records():
    missing = ["%s %s" % r for r in shipped_records() if not frappe.db.exists(*r)]
    _expect(not missing, "Missing after install: " + ", ".join(missing))


def setup_site():
    """What the ERPNext setup wizard does, without the browser."""
    _throwaway_only()
    from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

    year = frappe.utils.getdate().year
    setup_complete({
        "language": "English", "country": "United States", "timezone": "America/New_York",
        "currency": "USD", "company_name": "Gate Company",
        "company_abbr": "GC", "chart_of_accounts": "Standard",
        "fy_start_date": "%d-01-01" % year, "fy_end_date": "%d-12-31" % year,
    })
    frappe.db.commit()
    frappe.clear_cache()
    frappe.local.request_cache.clear()  # the wizard cached "not complete" before it ran
    _expect(frappe.is_setup_complete(), "The setup wizard did not complete; see the Error Log")


def _part(title):
    return frappe.get_doc({"doctype": "PLM Item Revision", "title": title, "stock_uom": "Nos",
                           "item_group": "Products"}).insert()


def _release_part(doc):
    from frappe.model.workflow import apply_workflow

    doc = apply_workflow(doc, "Submit for Review")
    return apply_workflow(doc, "Release")


#: Signs in for the README pictures, so they show what a read-only user sees.
SCREENSHOT_USER = "gate-viewer@example.com"
SCREENSHOT_MODEL = "Demo box"


def screenshot_setup():
    """That user, the box the CAD picture shows, and the gate's own parts listed last."""
    _throwaway_only()
    # The password comes from the script's environment, so it is in no file or command line.
    if not frappe.db.exists("User", SCREENSHOT_USER):
        frappe.get_doc({"doctype": "User", "email": SCREENSHOT_USER, "first_name": "Viewer",
                        "new_password": os.environ["SCREENSHOT_PASSWORD"],
                        "send_welcome_email": 0, "roles": [{"role": "PLM Viewer"}]}).insert()
    for name in frappe.get_all("PLM Item Revision", filters={"title": ["like", "Gate %"]},
                               pluck="name"):
        frappe.db.set_value("PLM Item Revision", name, "released_on", "2000-01-01",
                            update_modified=False)
    if not frappe.db.exists("PLM Document", {"title": SCREENSHOT_MODEL}):
        _check_in_model(SCREENSHOT_MODEL, box_glb(), "box.glb")
    frappe.db.commit()


def box_glb():
    """A closed box as GLB: 8 corners and 12 triangles, counter-clockwise seen from outside."""
    corners = [(x, y, z) for x in (0, 2) for y in (0, 1.5) for z in (0, 1)]
    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    indices = [face[i] for face in faces for i in (0, 1, 2, 0, 2, 3)]
    points = struct.pack("<24f", *(value for corner in corners for value in corner))
    binary = points + struct.pack("<36H", *indices)
    scene = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                       "min": [0, 0, 0], "max": [2, 1.5, 1]},
                      {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}],
        "bufferViews": [{"buffer": 0, "byteLength": len(points)},
                        {"buffer": 0, "byteOffset": len(points), "byteLength": 72}],
        "buffers": [{"byteLength": len(binary)}]}
    text = json.dumps(scene).encode()
    text += b" " * (-len(text) % 4)
    chunks = (struct.pack("<I4s", len(text), b"JSON") + text
              + struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    return struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks


def release():
    """Release a part and its BOM as a user would; the sync jobs go to the queue."""
    _throwaway_only()
    part, assembly = _release_part(_part("Gate component")), _release_part(_part("Gate assembly"))
    bom = frappe.get_doc({"doctype": "PLM BOM", "item_revision": assembly.name, "lines": [
        {"component_type": "PLM Item Revision", "component": part.name, "qty": 3,
         "uom": "Nos"}]}).insert()
    for state in ("In Review", "Released"):
        bom.state = state
        bom.save()
    frappe.db.commit()


def _named(doctype, **filters):
    name = frappe.db.get_value(doctype, filters, "name")
    _expect(name, "No %s for %s; run release first" % (doctype, filters))
    return name


def _synced_bom(records, wait):
    """The one ERPNext BOM of the gate assembly, once every record is Synced."""
    end = time.monotonic() + wait
    while True:
        states = [(d, n, *frappe.db.get_value(d, n, ["sync_status", "sync_error"]))
                  for d, n in records]
        behind = ["%s %s is %s: %s" % s for s in states if s[2] != "Synced"]
        if not behind or time.monotonic() >= end:
            break
        time.sleep(2)
        frappe.db.rollback()  # a new snapshot, to see what a running worker committed
    _expect(not behind, "; ".join(behind))
    found = frappe.get_all("BOM", filters={"plm_bom": records[-1][1], "docstatus": 1},
                           fields=["name", "is_default", "is_active"])
    _expect(len(found) == 1, "Expected one ERPNext BOM, found %d" % len(found))
    _expect(found[0].is_default and found[0].is_active, "ERPNext BOM is not the default")
    return found[0].name


def synced():
    """Check what the queued sync made in ERPNext, then that a repeat changes nothing."""
    _throwaway_only()
    from chatnext_plm.integration import triggers

    part = _named("PLM Item Revision", title="Gate component")
    assembly = _named("PLM Item Revision", title="Gate assembly")
    bom = _named("PLM BOM", item_revision=assembly)
    records = [("PLM Item Revision", part), ("PLM Item Revision", assembly), ("PLM BOM", bom)]
    created = _synced_bom(records, wait=60)
    line, = frappe.get_all("BOM Item", filters={"parent": created}, fields=["item_code", "qty"])
    item = frappe.db.get_value("PLM Item Revision", part, "erpnext_item")
    _expect((line.item_code, line.qty) == (item, 3), "Wrong BOM line: %s" % line)
    triggers.run_release_batch(items=[part, assembly], boms=[bom])
    frappe.db.commit()
    _expect(_synced_bom(records, wait=0) == created, "A repeated sync replaced the ERPNext BOM")


def _check_in_model(title, content, file_name="gate.stl"):
    doc = frappe.get_doc({"doctype": "PLM Document", "title": title, "doc_type": "Drawing"}).insert()
    file = frappe.get_doc({"doctype": "File", "file_name": file_name, "content": content,
                           "attached_to_doctype": doc.doctype, "attached_to_name": doc.name,
                           "is_private": 1}).insert()
    doc.check_out()
    doc.check_in(file_url=file.file_url, comment="bench check")
    return doc


def cad_preview():
    """Check an STL file into a document and read the geometry the viewer draws."""
    _throwaway_only()
    from chatnext_plm.api.cad import get_preview

    preview = get_preview(_check_in_model("Gate model", STL).name)
    _expect(preview["summary"]["format"] == "STL" and preview.get("model"),
            "No STL model in the preview")
    frappe.db.commit()


def large_stl():
    """A binary STL of one repeated triangle, as large as the check needs."""
    triangle = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 10, 0, 0, 0, 10, 0, 0)
    return bytes(80) + struct.pack("<I", LARGE_TRIANGLES) + triangle * LARGE_TRIANGLES


def large_cad():
    """Raise both size limits and check in the large model the browser check downloads."""
    _throwaway_only()
    frappe.db.set_single_value("System Settings", "max_file_size", 50)
    frappe.db.set_single_value("PLM Settings", "cad_max_file_mb", 50)
    frappe.clear_cache()
    _check_in_model("Gate large model", large_stl())
    frappe.db.commit()


def downloads_logged():
    """Each file the browser fetched left a row in the download log."""
    _throwaway_only()
    for title, size in (("Gate model", len(STL)), ("Gate large model", LARGE_BYTES)):
        document = _named("PLM Document", title=title)
        _expect(frappe.db.exists("PLM Document Download Log",
                                 {"document": document, "version": 1, "file_size": size}),
                "No download log row for %s (%d bytes)" % (title, size))
