# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The methods the add-in calls. Each one checks the role here and the PLM Document in `integration`."""

from functools import wraps

import frappe
from chatnext_plm.api.guard import json_list, json_object, named, plain_text, require_names, require_roles

from chatnext_plm.cad.integration import (
    bom,
    checkin_queue,
    checkin_request,
    checkout,
    history,
    part_properties,
    plan,
    registration,
    revise as next_revision,
    search as file_search,
    structure,
)
from chatnext_plm.cad.integration import status as file_status
from chatnext_plm.cad.logic import addin, status
from chatnext_plm.cad.logic import plan as plan_rules
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import reason, refuse


def for_the_add_in(method):
    """Let engineers in while the connector is on, and add each refusal as plain text: the add-in shows it unchanged."""
    @wraps(method)
    def guarded(*args, **kwargs):
        try:
            require_roles("PLM Engineer")
            _refuse_when_off()
            return method(*args, **kwargs)
        except (frappe.ValidationError, frappe.PermissionError) as e:
            frappe.local.response["refusal"] = reason(e)
            raise
    return guarded


@frappe.whitelist(methods=["GET"])
@for_the_add_in
def get_session(addin_version=None):
    """Who is signed in, and how this site wants files to be handled."""
    settings = frappe.get_single("PLM CAD Settings")
    refuse(addin.problems(addin_version, settings.lowest_addin_version), frappe._("Update the add-in"))
    user = frappe.session.user
    return {
        "user": user,
        "full_name": checkout.person(user),
        "roles": sorted(frappe.get_roles()),
        "settings": {
            "bom_type": settings.bom_type,
            "max_file_mb": settings.max_file_mb,
            "step_copy": bool(settings.step_copy),
            "pdf_copy": bool(settings.pdf_copy),
            "library_folders": [line.strip() for line in (settings.library_folders or "").splitlines()
                                if line.strip()],
        },
        "property_map": part_properties.mapping(),
    }


# POST as well, because the names of a large assembly do not fit into an address.
@frappe.whitelist(methods=["GET", "POST"])
@for_the_add_in
def get_status(files, stamp=None):
    """The state of each local file in PLM. Without rows when `stamp` still matches."""
    return status.answer(file_status.rows(_files(files)), stamp)


@frappe.whitelist(methods=["POST"])
@for_the_add_in
def register_files(files, computer, folder):
    """Give new files a part number, a document and a check-out. All of them, or none."""
    return registration.register(json_list(files, dict), checkout.place(computer, folder))


@frappe.whitelist(methods=["POST"])
@for_the_add_in
def check_out(files, computer, folder):
    where = checkout.place(computer, folder)
    return checkout.each(json_list(files, str), lambda cad: checkout.take(cad, where))


@frappe.whitelist(methods=["POST"])
@for_the_add_in
def undo_check_out(files):
    return checkout.each(json_list(files, str), checkout.undo)


@frappe.whitelist(methods=["POST"])
@for_the_add_in
def revise(cad_file, computer, folder):
    """Start the next revision of a Released file, checked out to the caller."""
    require_names(cad_file)
    return next_revision.start(checkout.readable_file(cad_file), checkout.place(computer, folder))


@frappe.whitelist(methods=["POST"])
@for_the_add_in
def request_checkin(cad_file, message=None):
    """Ask the holder to check the file in. `sent` is False when this user has asked already."""
    require_names(cad_file)
    return {"sent": checkin_request.ask(checkout.readable_file(cad_file), message)}


@frappe.whitelist(methods=["POST"])
@for_the_add_in
def plan_checkin(manifest_json):
    """What a check-in would do with each file, and what stands in its way. Writes nothing."""
    files = json_list(json_object(manifest_json).get("files"), dict)
    refuse(plan_rules.problems(files), frappe._("Cannot check in"))
    return {"files": plan.files(files)}


@frappe.whitelist(methods=["POST"])
@for_the_add_in
def commit_checkin(request_id, manifest_json):
    """Queue one check-in of uploaded files. Sending the same request again returns the first one."""
    return checkin_queue.add(request_id, json_object(manifest_json))


@frappe.whitelist(methods=["GET"])
@for_the_add_in
def get_checkin(name):
    require_names(name)
    return checkin_queue.answer(name)


@frappe.whitelist(methods=["POST"])
@for_the_add_in
def create_manufacturing_bom(item_revision):
    """ERPNext builds from a Manufacturing BOM only, so an Engineering BOM needs a copy."""
    require_names(item_revision)
    return {"name": bom.create_manufacturing(item_revision)}


@frappe.whitelist(methods=["GET"])
@for_the_add_in
def search(text, page=1):
    """SolidWorks files whose name, title or part number contains the text."""
    return file_search.answer(plain_text(text), _whole(page))


@frappe.whitelist(methods=["GET"])
@for_the_add_in
def get_structure(cad_file, mode="latest", document=None, version=None):
    """Every file that this one needs: the latest versions, or those stored with one version (as_saved)."""
    require_names(cad_file)
    wanted = _version(document, version)
    return structure.answer(checkout.readable_file(cad_file), mode, *wanted)


@frappe.whitelist(methods=["GET"])
@for_the_add_in
def download(cad_file, document, version):
    """The original bytes of one version. The download is logged."""
    require_names(cad_file, document)
    return history.send(checkout.readable_file(cad_file), document, _whole(version))


def _version(document, version):
    return document if named(document) else None, _whole(version) if version else None


def _whole(number):
    try:
        number = int(number)
    except (TypeError, ValueError):
        number = 0
    if number < 1:
        frappe.throw(frappe._("Send a whole number, 1 or higher."))
    return number


def _refuse_when_off():
    """Without the sign-in of the add-in, a browser session or an API key could still get here."""
    if not frappe.db.get_single_value("PLM CAD Settings", "enabled"):
        refuse([Problem(_("The SolidWorks connector is switched off on this site. "
                          "Ask a PLM Administrator to switch it on."))], frappe._("Connector is off"))


def _files(sent):
    files = json_list(sent, dict)
    if not all(isinstance(entry.get(field), (str, type(None))) for entry in files
               for field in ("file_name", "sha256")):
        frappe.throw(frappe._("Send file_name and sha256 as text."))
    return files
