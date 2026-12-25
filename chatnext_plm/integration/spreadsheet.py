# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Whitelisted API to import parts and BOMs from an Excel workbook as Draft records.

Frappe's Data Import takes one DocType for each file and saves the rows that pass, so it
cannot check a BOM against parts of the same file or leave everything out after a mistake.
The rules are in ``logic/part_import.py``.
"""

import base64
import binascii
import io
import zipfile

import frappe
from frappe import _

from chatnext_plm.chatnext_plm import bom_data
from chatnext_plm.logic import bom_types
from chatnext_plm.logic import part_import as rules
from chatnext_plm.permissions_matrix import ADMIN, MANAGER, SYSTEM_MANAGER

REVISION, BOM = "PLM Item Revision", "PLM BOM"
SAVEPOINT = "plm_spreadsheet"
IMPORT_FLAG = "plm_importing"  # read by extensions.state_changed
HELP_SHEET = "Read me"
# A small file can unpack to a huge one, and a sheet can hold a million blank rows.
MAX_UNPACKED = 60 * 1024 * 1024
MAX_SHEET_ROWS = 20000
MAX_SHEET_COLUMNS = 50


def _check_role():
    if not ({MANAGER, ADMIN, SYSTEM_MANAGER} & set(frappe.get_roles())):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


@frappe.whitelist()
def download_template():
    """An empty workbook with the sheets and headings that import_workbook reads."""
    _check_role()
    import xlsxwriter

    out = io.BytesIO()
    book = xlsxwriter.Workbook(out)
    bold = book.add_format({"bold": True})
    # Text cells: Excel would turn 00123 into 123 and 1-2 into a date.
    as_text = book.add_format({"num_format": "@"})
    for name, columns in rules.COLUMNS.items():
        sheet = book.add_worksheet(name)
        sheet.freeze_panes(1, 0)
        for index, (field, heading, _required) in enumerate(columns):
            sheet.set_column(index, index, 24, None if field == "qty" else as_text)
            sheet.write_string(0, index, heading, bold)
    guide = book.add_worksheet(HELP_SHEET)
    guide.set_column(0, 0, 100)
    for index, text in enumerate(_help()):
        guide.write_string(index, 0, text)
    book.close()
    frappe.response["type"] = "binary"
    frappe.response["filename"] = "plm-parts-and-boms.xlsx"
    frappe.response["filecontent"] = out.getvalue()


def _help():
    lines = [_("Limits: {0} parts, {1} BOM lines and {2} MB for each file.").format(
        rules.MAX_PARTS, rules.MAX_LINES, rules.MAX_BYTES // 1024 // 1024)]
    for name, columns in rules.COLUMNS.items():
        lines.append(_("Sheet {0}, required columns: {1}").format(
            name, ", ".join(heading for _field, heading, required in columns if required)))
    return lines + [
        _("Item groups and UOMs must exist in ERPNext."),
        _("An empty Revision becomes A. An empty UOM on a BOM line becomes the unit of the component."),
        _("Parts and BOMs are created as Draft. Parts that PLM already has are not changed."),
        _("If one row has a mistake, nothing is imported."),
    ]


def _open(content):
    """The workbook in the base64 text, refusing one that is too large before it is read."""
    from openpyxl import load_workbook

    if len(content or "") > rules.MAX_BYTES * 4 // 3 + 4:
        frappe.throw(_("The file is larger than {0} MB. Split it.").format(rules.MAX_BYTES // 1024 // 1024))
    try:
        data = io.BytesIO(base64.b64decode(content or "", validate=True))
        with zipfile.ZipFile(data) as archive:
            unpacked = sum(entry.file_size for entry in archive.infolist())
        if unpacked <= MAX_UNPACKED:
            return load_workbook(data, read_only=True, data_only=True)
    except (binascii.Error, zipfile.BadZipFile, KeyError, ValueError, OSError):
        frappe.throw(_("This is not an Excel .xlsx file. Start from the template."))
    frappe.throw(_("The file is too large when unpacked. Copy only the values into the template."))


def _read(content):
    """({sheet: records}, problems, names of sheets and columns that are not used)."""
    book = _open(content)
    names = {rules.key(name): name for name in rules.COLUMNS}
    tables, problems, ignored = {name: [] for name in rules.COLUMNS}, [], []
    found = False
    limits = {rules.PARTS: rules.MAX_PARTS, rules.LINES: rules.MAX_LINES}
    for sheet in book.worksheets:
        name = names.get(rules.key(sheet.title))
        if not name:
            if sheet.title != HELP_SHEET:
                ignored.append(_("Sheet {0}").format(sheet.title))
            continue
        found = True
        sheet.reset_dimensions()  # some programs write a wrong size, which would cut off rows
        rows = list(sheet.iter_rows(
            max_row=MAX_SHEET_ROWS + 1, max_col=MAX_SHEET_COLUMNS, values_only=True))
        tables[name], wrong, unused = rules.read_table(name, rows)
        problems += wrong
        ignored += [_("Column {0} on sheet {1}").format(column, name) for column in unused]
        if len(rows) > MAX_SHEET_ROWS or len(tables[name]) > limits[name]:
            frappe.throw(_("Sheet {0} has more than {1} rows. Split the file, or delete the empty rows below "
                           "the data.").format(name, limits[name]))
    if not found:
        frappe.throw(_("The file has no sheet named {0} or {1}. Start from the template.").format(
            rules.PARTS, rules.LINES))
    return tables, problems, ignored


def _convertible(uom, stock_uom, item):
    from erpnext.stock.doctype.item.item import get_uom_conv_factor

    from chatnext_plm.integration.service import unit_conversion

    return bool(unit_conversion(uom, item)[0] if item else get_uom_conv_factor(uom, stock_uom))


def _known(parts, lines):
    """What the site has of everything the file names. See ``rules.plan_import``."""
    numbers = {p.get("part_number") for p in parts} | {l.get(f) for l in lines for f in ("parent", "component")}
    numbers = sorted(n for n in numbers if n) or [""]
    uoms = frappe.get_all("UOM", filters={"enabled": 1}, fields=["name", "must_be_whole_number"])
    items = frappe.get_all("Item", filters={"name": ["in", numbers]}, fields=[
        "name", "stock_uom", "disabled", "has_variants", "plm_item_revision", "plm_lifecycle_state"])
    revisions = {}
    for row in frappe.get_all(REVISION, filters={"part_number": ["in", numbers]}, fields=[
            "name", "part_number", "revision", "state", "stock_uom", "erpnext_item"]):
        revisions.setdefault(rules.key(row.part_number), []).append(row)
    stored = [row["name"] for rows in revisions.values() for row in rows]
    planned = [rules.make_name(p.get("part_number"), (p.get("revision") or rules.FIRST_REVISION).upper())
               for p in parts]
    boms = frappe.get_all(BOM, filters={"item_revision": ["in", stored or [""]]},
                          fields=["item_revision", "bom_type", "plant"])
    return {
        "item_groups": {rules.key(n): n for n in frappe.get_all("Item Group", pluck="name")},
        "uoms": {rules.key(u.name): u.name for u in uoms},
        "whole_uoms": {u.name for u in uoms if u.must_be_whole_number},
        "items": {rules.key(i.name): i for i in items},
        "revisions": revisions,
        "names": {rules.key(n) for n in frappe.get_all(
            REVISION, filters={"name": ["in", planned or [""]]}, pluck="name")},
        "with_bom": {b.item_revision for b in boms if bom_types.takes_default(b)},
        "structure": bom_data.structure_below(stored, bom_data.ACTIVE_STATES, every_type=True),
        "convertible": _convertible,
    }


def _description(text):
    """The description is a rich text field; a sheet holds plain text."""
    return frappe.utils.escape_html(text or "").replace("\n", "<br>")


def _create(plan):
    """Create everything as the caller. Returns the problem of the first refused record."""
    messages = frappe.get_message_log()
    frappe.db.savepoint(SAVEPOINT)
    sheet, row = rules.PARTS, 0
    frappe.flags[IMPORT_FLAG] = True
    try:
        for part in plan["parts"]:
            row = part["row"]
            frappe.get_doc({
                "doctype": REVISION, "part_number": part["part_number"], "revision": part["revision"],
                "revision_scheme": "numeric" if part["revision"].isdigit() else "alpha",
                "title": part["title"], "description": _description(part.get("description")),
                "item_group": part["item_group"], "stock_uom": part["stock_uom"]}).insert()
        sheet = rules.LINES
        for bom in plan["boms"]:
            row = bom["row"]
            lines = [{f: v for f, v in line.items() if f != "row"} for line in bom["lines"]]
            frappe.get_doc({"doctype": BOM, "item_revision": bom["item_revision"],
                            "bom_type": bom_types.MANUFACTURING, "quantity": 1, "lines": lines}).insert()
    except (frappe.ValidationError, frappe.NameError, frappe.db.DataError) as error:
        frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - rolls back to the savepoint only
        frappe.local.message_log = messages  # listed with its row instead
        reason = frappe.utils.strip_html(str(error)) or type(error).__name__
        return [rules.problem(sheet, row, None, reason)]
    finally:
        frappe.flags[IMPORT_FLAG] = False
    return []


@frappe.whitelist(methods=["POST"])
def import_workbook(content, dry_run=1):
    """Preview (default) or import an .xlsx file, sent as base64. PLM Manager / Administrator only.

    Creates every new part and BOM as Draft, or nothing if a row has a mistake.
    """
    _check_role()
    dry_run = int(dry_run)
    tables, errors, ignored = _read(content)
    plan = {"parts": [], "boms": [], "skipped": [], "errors": errors}
    if not errors:
        parts, lines = tables[rules.PARTS], tables[rules.LINES]
        plan = rules.plan_import(parts, lines, _known(parts, lines))
        errors = plan["errors"]
    if not errors and not dry_run:
        errors = _create(plan)
    return {
        "dry_run": dry_run, "imported": int(not dry_run and not errors),
        "parts": len(plan["parts"]), "boms": len(plan["boms"]),
        "bom_lines": sum(len(bom["lines"]) for bom in plan["boms"]),
        "skipped": plan["skipped"], "ignored": ignored, "errors": errors,
        "errors_csv": rules.csv_text(errors) if errors else "",
    }
