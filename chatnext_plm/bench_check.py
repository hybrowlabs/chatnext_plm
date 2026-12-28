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


def setup_profile():
    """A profile adds the change types once; the demo data and the flows then use them."""
    _throwaway_only()
    from chatnext_plm.api.profiles import apply_profile

    apply_profile("standard", "PN-.#####")
    again = apply_profile("standard")
    _expect(again == {"created": [], "kept": ["Design Change", "Document Only"]},
            "Applying a setup profile twice gave %s" % again)
    frappe.db.commit()


def invite():
    """New users get their role once, an existing user keeps their roles, and a bad row loses no other row."""
    _throwaway_only()
    from chatnext_plm.api.invites import invite_people

    people = [{"full_name": "Asha Example", "email": "invited.engineer@example.com", "role": "PLM Engineer"},
              {"full_name": "", "email": "not an address", "role": "PLM Viewer"},
              {"full_name": "Asha Example", "email": "invited.engineer@example.com", "role": "PLM Viewer"},
              {"full_name": "Ravi Example", "email": "invited.supplier@example.com", "role": "PLM Supplier"}]
    for wanted in (["created", "failed", "added", "created"], ["unchanged", "failed", "unchanged", "unchanged"]):
        answer = invite_people(people)
        found = [row["status"] for row in answer["results"]]
        _expect(found == wanted, "Inviting gave %s, expected %s: %s" % (found, wanted, answer["results"]))
    user = frappe.get_doc("User", "invited.engineer@example.com")
    _expect({"PLM Engineer", "PLM Viewer"} <= {r.role for r in user.roles}, "The invited user lost a role")
    _expect(user.user_type == "System User", "The invited engineer cannot open the desk")
    supplier = frappe.db.get_value("User", "invited.supplier@example.com", "user_type")
    _expect(supplier == "Website User", "The invited supplier is a %s" % supplier)
    frappe.db.commit()


def _part(title):
    return frappe.get_doc({"doctype": "PLM Item Revision", "title": title, "stock_uom": "Nos",
                           "item_group": "Products"}).insert()


def _release_part(doc):
    from frappe.model.workflow import apply_workflow

    doc = apply_workflow(doc, "Submit for Review")
    return apply_workflow(doc, "Release")


#: These sign in for the README pictures, so they show what each role sees.
SCREENSHOT_USER = "gate-screenshots@example.com"
SCREENSHOT_ENGINEER = "gate-screenshots-engineer@example.com"
SCREENSHOT_MODEL = "Demo box"


def screenshot_setup():
    """Those users, the box the CAD picture shows, and the gate's own parts listed last."""
    _throwaway_only()
    # The password comes from the script's environment, so it is in no file or command line.
    for user, first_name, role in ((SCREENSHOT_USER, "Viewer", "PLM Viewer"),
                                   (SCREENSHOT_ENGINEER, "Engineer", "PLM Engineer")):
        if not frappe.db.exists("User", user):
            frappe.get_doc({"doctype": "User", "email": user, "first_name": first_name,
                            "new_password": os.environ["SCREENSHOT_PASSWORD"],
                            "send_welcome_email": 0, "roles": [{"role": role}]}).insert()
    for name in frappe.get_all("PLM Item Revision", filters={"title": ["like", "Gate %"]},
                               pluck="name"):
        frappe.db.set_value("PLM Item Revision", name, "released_on", "2000-01-01",
                            update_modified=False)
    if not frappe.db.exists("PLM Document", {"title": SCREENSHOT_MODEL}):
        _check_in_model(SCREENSHOT_MODEL, box_glb(), "box.glb")
    frappe.db.commit()


def box_glb():
    """A closed box as GLB."""
    from chatnext_plm.demo import model

    return model.glb([("Box", model.extrude(model.rectangle(0, 0, 2, 1), 0, 1.5))])


def release():
    """Release a part and its BOM as a user would; the sync jobs go to the queue."""
    _throwaway_only()
    part, assembly = _release_part(_part("Gate component")), _release_part(_part("Gate assembly"))
    _release_bom(assembly.name, part.name)
    frappe.db.commit()


def _release_bom(revision, component):
    bom = frappe.get_doc({"doctype": "PLM BOM", "item_revision": revision, "lines": [
        {"component_type": "PLM Item Revision", "component": component, "qty": 3,
         "uom": "Nos"}]}).insert()
    for state in ("In Review", "Released"):
        bom.state = state
        bom.save()
    return bom.name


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
    from chatnext_plm.integration import service, triggers

    part = _named("PLM Item Revision", title="Gate component")
    assembly = _named("PLM Item Revision", title="Gate assembly")
    bom = _named("PLM BOM", item_revision=assembly)
    records = [("PLM Item Revision", part), ("PLM Item Revision", assembly), ("PLM BOM", bom)]
    created = _synced_bom(records, wait=60)
    line, = frappe.get_all("BOM Item", filters={"parent": created}, fields=["item_code", "qty"])
    item = frappe.db.get_value("PLM Item Revision", part, "erpnext_item")
    _expect((line.item_code, line.qty) == (item, 3), "Wrong BOM line: %s" % line)
    _expect(service.unit_conversion("Kg", item) == (None, "Nos"), "Kg converts to Nos without a rule")
    triggers.run_release_batch(items=[part, assembly], boms=[bom])
    frappe.db.commit()
    _expect(_synced_bom(records, wait=0) == created, "A repeated sync replaced the ERPNext BOM")


def replace_sub_assembly():
    """Build a top assembly in ERPNext, then release its sub-assembly's next revision."""
    _throwaway_only()
    from chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision import new_revision
    from chatnext_plm.integration import triggers

    old_part, new_part, sub, top = [
        _release_part(_part("Gate " + title)).name
        for title in ("old screw", "new screw", "sub-assembly", "top assembly")]
    boms = [_release_bom(sub, old_part), _release_bom(top, sub)]
    triggers.run_release_batch(items=[old_part, new_part, sub, top], boms=boms)
    _expect(_exploded_parts() == [frappe.db.get_value("PLM Item Revision", old_part, "erpnext_item")],
            "The top assembly does not start with the old screw")
    revised = _release_part(frappe.get_doc("PLM Item Revision", new_revision(sub)))
    _release_bom(revised.name, new_part)
    frappe.db.commit()


def _exploded_parts():
    """What a Work Order for all levels of the top assembly asks for."""
    top = _named("PLM Item Revision", title="Gate top assembly")
    bom = frappe.db.get_value("PLM BOM", {"item_revision": top}, "erpnext_bom")
    _expect(bom, "The top assembly has no ERPNext BOM")
    return frappe.get_all("BOM Explosion Item", filters={"parent": bom}, pluck="item_code")


def sub_assembly_replaced():
    """The queued jobs moved the top assembly to the sub-assembly's new BOM."""
    _throwaway_only()
    new_part = _named("PLM Item Revision", title="Gate new screw")
    wanted, end = [frappe.db.get_value("PLM Item Revision", new_part, "erpnext_item")], time.monotonic() + 60
    while _exploded_parts() != wanted and time.monotonic() < end:
        time.sleep(2)
        frappe.db.rollback()  # a new snapshot, to see what a running worker committed
    _expect(_exploded_parts() == wanted, "ERPNext still builds the top assembly from %s" % _exploded_parts())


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


CONTROLLER = "gate-link@example.com"


def controller_link():
    """A document controller links a document to a Draft part, which the role may only read."""
    _throwaway_only()
    from chatnext_plm.api.doccontrol import link_document

    document = frappe.get_doc({"doctype": "PLM Document", "title": "Gate linked document",
                               "doc_type": "Drawing"}).insert().name
    draft = _part("Gate linked part").name
    released = _release_part(_part("Gate linked released part")).name
    frappe.get_doc({"doctype": "User", "email": CONTROLLER, "first_name": "Gate link",
                    "send_welcome_email": 0, "roles": [{"role": "PLM Document Controller"}]}).insert()
    frappe.set_user(CONTROLLER)
    try:
        _expect(not frappe.has_permission("PLM Item Revision", "write", draft),
                "The document controller may write parts, so this check proves nothing")
        link_document(document, draft)
        try:
            link_document(document, released)
        except frappe.ValidationError:
            pass
        else:
            _expect(False, "A document was linked to a Released part")
    finally:
        frappe.set_user("Administrator")
    links = frappe.get_all("PLM Document Link", filters={
        "parenttype": "PLM Item Revision", "document": document}, pluck="parent")
    _expect(links == [draft], "The document is linked to %s, not to %s" % (links, draft))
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


def _record_counts():
    from chatnext_plm import samples

    return {doctype: frappe.db.count(doctype) for doctype in (*samples.DOCTYPES, "Item", "BOM", "File")}


def sample_data():
    """Load, sync and remove sample data leaves the site as it was, apart from samples in use."""
    from chatnext_plm import samples
    from chatnext_plm.integration import triggers

    _throwaway_only()
    samples.remove()  # the demo data of the earlier steps, as far as those did not build on it
    before, left = _record_counts(), samples.status()["sample_records"]
    samples.load()
    loaded = _record_counts()
    _expect(loaded["PLM Item Revision"] > before["PLM Item Revision"], "No sample parts were loaded")
    _expect(not samples.load().get("PLM Item Revision"), "A second load made more sample parts")
    parts = frappe.get_all("PLM Item Revision", filters={"is_sample": 1, "state": "Released"}, pluck="name")
    boms = frappe.get_all("PLM BOM", filters={"is_sample": 1, "state": "Released"}, pluck="name")
    triggers.run_release_batch(items=parts, boms=boms)
    _expect(frappe.db.count("BOM") > before["BOM"], "The sample BOMs did not reach ERPNext")
    report = samples.remove()
    frappe.db.commit()
    after = _record_counts()
    # Only samples that the earlier steps built on may be there, and they were there before.
    _expect(after == before and samples.status()["sample_records"] == left,
            "Counts before %s, after %s, kept %s" % (before, after, report["kept"][:5]))
