# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free rules for importing parts and BOM lines from a workbook.

A file with a mistake imports nothing. A part or BOM that PLM already has is skipped and
never changed, so the same file can be uploaded again.
"""

import csv
import datetime
import io
import math
import unicodedata

from chatnext_plm.logic.bom import find_cycle
from chatnext_plm.logic.revision import latest_revision, make_name

PARTS, LINES = "Parts", "BOM lines"
MAX_BYTES = 2 * 1024 * 1024
MAX_PARTS, MAX_LINES = 1000, 5000
FIRST_REVISION = "A"
# "BOM-<name>-MBOM" must fit in the 140 characters of a record name.
MAX_NAME = 131

#: {sheet: ((field, heading, required), ...)}
COLUMNS = {
    PARTS: (("part_number", "Part number", True), ("title", "Title", True),
            ("description", "Description", False), ("item_group", "Item group", True),
            ("stock_uom", "UOM", True), ("revision", "Revision", False)),
    LINES: (("parent", "Parent part number", True), ("component", "Component part number", True),
            ("qty", "Quantity", True), ("uom", "UOM", False)),
}
HEADINGS = {sheet: {field: heading for field, heading, _required in columns}
            for sheet, columns in COLUMNS.items()}
EXCEL_ERRORS = {"#N/A", "#REF!", "#VALUE!", "#NAME?", "#DIV/0!", "#NUM!", "#NULL!"}


def key(text):
    """Equal for two names that the database takes for the same one (case and accents)."""
    plain = unicodedata.normalize("NFKD", str(text or "").strip())
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold()


def problem(sheet, row, field, message):
    return {"sheet": sheet, "row": row, "column": HEADINGS[sheet].get(field, field or ""),
            "message": message}


def cell_text(value):
    """A cell as typed: Excel stores the part number 1001 as the number 1001.0."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "" if value is None else str(value).strip()


def read_table(sheet, rows):
    """(records, problems, ignored headings) of a sheet's rows; the first one holds the headings."""
    rows = iter(rows)
    wanted = {key(heading): field for field, heading in HEADINGS[sheet].items()}
    found, ignored, problems = {}, [], []
    for index, cell in enumerate(next(rows, ())):
        field = wanted.get(key(cell_text(cell)))
        if field and field in found.values():
            problems.append(problem(sheet, 1, field, "This column is there twice. Delete one."))
        elif field:
            found[index] = field
        elif cell_text(cell):
            ignored.append(cell_text(cell))
    for field, _heading, required in COLUMNS[sheet]:
        if required and field not in found.values():
            problems.append(problem(sheet, 1, field, "Column not found. Use the headings of the template."))
    records = []
    if problems:
        return records, problems, ignored
    for number, cells in enumerate(rows, start=2):
        values = {field: cells[index] if index < len(cells) else None for index, field in found.items()}
        if not any(cell_text(value) for value in values.values()):
            continue
        record = {"row": number}
        for field, value in values.items():
            if isinstance(value, (datetime.date, datetime.time)):
                problems.append(problem(sheet, number, field, "Excel turned this into a date or time. "
                                        "Format the cell as text and type it again."))
            elif cell_text(value) in EXCEL_ERRORS:
                problems.append(problem(sheet, number, field, "The cell holds a formula error. Correct it."))
            record[field] = value if field == "qty" else cell_text(value)
        records.append(record)
    return records, problems, ignored


def _quantity(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _missing(sheet, record):
    return [problem(sheet, record["row"], field, "Fill in this cell.")
            for field, _heading, required in COLUMNS[sheet]
            if required and not cell_text(record.get(field))]


def _check_part(part, known):
    """Problems of one new part. Replaces its group and unit by their stored spelling."""
    found = _missing(PARTS, part)

    def add(field, message):
        found.append(problem(PARTS, part["row"], field, message))

    for field, names, what in (("item_group", "item_groups", "Item Group"), ("stock_uom", "uoms", "UOM")):
        if part[field] and key(part[field]) not in known[names]:
            add(field, "%s %s does not exist or is disabled. Create it in ERPNext or correct the name."
                % (what, part[field]))
        part[field] = known[names].get(key(part[field]), part[field])
    if len(part["title"]) > 140:
        add("title", "Use at most 140 characters.")
    label = part["revision"]
    if not (label.isascii() and (label.isalpha() or label.isdigit())):
        add("revision", "Use only letters (A, B) or only digits (1, 2).")
    number = part["part_number"]
    if "<" in number or ">" in number:
        add("part_number", "A part number cannot contain < or >.")
    if len(make_name(number, label)) > MAX_NAME:
        add("part_number", "The part number and revision are too long: use at most %d characters."
            % (MAX_NAME - 1))
    item = known["items"].get(key(number))
    if item and not (item.get("plm_item_revision") or item.get("plm_lifecycle_state")):
        add("part_number", "ERPNext already has an Item %s that PLM does not manage. Adopt it in "
            "PLM Settings and delete this row, or use another part number." % number)
    return found


def _current(revisions):
    """The revision a new BOM should use: the Released one, or else the latest open one."""
    released = [r for r in revisions if r["state"] == "Released"]
    rows = released or [r for r in revisions if r["state"] in ("Draft", "In Review")]
    label = latest_revision([r["revision"] for r in rows])
    return next((r for r in rows if r["revision"] == label), None)


def _component(code, new, known):
    """(line values, None) or (None, why this part number cannot be a component)."""
    if key(code) in new:
        part = new[key(code)]
        return {"component_type": "PLM Item Revision", "component": part["name"],
                "stock_uom": part["stock_uom"], "item": None}, None
    revisions = known["revisions"].get(key(code))
    if revisions:
        current = _current(revisions)
        if not current:
            return None, "Part %s has no open or Released revision. Use another part." % code
        return {"component_type": "PLM Item Revision", "component": current["name"],
                "stock_uom": current["stock_uom"], "item": current.get("erpnext_item")}, None
    item = known["items"].get(key(code))
    if not item:
        return None, "Part %s is not on the Parts sheet, in PLM or in ERPNext. Add it to the Parts sheet." % code
    if item.get("disabled") or item.get("has_variants"):
        return None, "ERPNext cannot use Item %s on a BOM: it is disabled or a template." % code
    return {"component_type": "Item", "component": item["name"], "stock_uom": item["stock_uom"],
            "item": item["name"]}, None


def _parent(code, new, known):
    """(revision to give a BOM, why it is skipped, why it is refused); one of them is set."""
    if key(code) in new:
        return new[key(code)]["name"], None, None
    revisions = [r for r in known["revisions"].get(key(code), ()) if r["state"] != "Cancelled"]
    if not revisions:
        return None, None, "Part %s is not on the Parts sheet or in PLM. Add it to the Parts sheet." % code
    if any(r["name"] in known["with_bom"] for r in revisions):
        return None, "already has a BOM in PLM; not changed", None
    draft = next((r for r in revisions if r["state"] == "Draft"), None)
    if draft:
        return draft["name"], None, None
    return None, None, ("Part %s has no Draft revision to add a BOM to. Create a new revision first." % code)


def _check_line(line, component, known):
    """Problems of the quantity and unit of a line whose component is known."""
    qty = _quantity(line.get("qty"))
    if cell_text(line.get("qty")) and qty is None:
        return [problem(LINES, line["row"], "qty", "Use a number greater than zero, for example 2.5.")]
    typed = line.get("uom")
    uom = known["uoms"].get(key(typed)) if typed else component["stock_uom"]
    if not uom:
        return [problem(LINES, line["row"], "uom", "UOM %s does not exist or is disabled. Create it in "
                        "ERPNext or correct the name." % typed)]
    if uom != component["stock_uom"] and not known["convertible"](
            uom, component["stock_uom"], component["item"]):
        return [problem(LINES, line["row"], "uom", "ERPNext has no conversion from %s to %s, the unit of the "
                        "component. Use %s or add a UOM Conversion Factor."
                        % (uom, component["stock_uom"], component["stock_uom"]))]
    if qty and uom in known["whole_uoms"] and qty != round(qty):
        return [problem(LINES, line["row"], "qty", "Use a whole number for the unit %s." % uom)]
    line["qty"], line["uom"] = qty, uom
    return []


def _find_loops(boms, known):
    structure = {name: list(lines) for name, lines in known["structure"].items()}
    rows = {}
    for bom in boms:
        structure[bom["item_revision"]] = bom["lines"]
        for line in bom["lines"]:
            rows[bom["item_revision"], line["component"]] = line["row"]
    cycle = find_cycle(structure)
    if not cycle:
        return []
    row = next((rows[step] for step in zip(cycle, cycle[1:]) if step in rows), None)
    return [problem(LINES, row, "component", "These parts contain each other: %s. Delete one of the lines."
                    % " -> ".join(cycle))] if row else []


def plan_import(parts, lines, known):
    """{parts, boms, skipped, errors}: what to create, unless there are errors.

    ``known`` is what the site has, by ``key()`` of its name: ``item_groups`` and ``uoms``
    ({key: name}), ``whole_uoms`` (names), ``items`` and ``revisions`` ({key: row(s)}), ``names``
    (keys of taken revision names), ``with_bom`` (revisions that have a BOM), ``structure``
    ({revision: lines}) and ``convertible(uom, stock_uom, item)``.
    """
    errors, skipped, new, first_row, names = [], [], {}, {}, {}
    for part in parts:
        part = dict(part, revision=(part.get("revision") or FIRST_REVISION).upper())
        number = part.get("part_number")
        if number and key(number) in first_row:
            errors.append(problem(PARTS, part["row"], "part_number", "Part %s is also on row %d. Delete one."
                                  % (number, first_row[key(number)])))
            continue
        if number:
            first_row[key(number)] = part["row"]
        if any(r["state"] != "Cancelled" for r in known["revisions"].get(key(number), ())):
            skipped.append({"sheet": PARTS, "row": part["row"], "name": number,
                            "reason": "already in PLM; not changed"})
            continue
        errors += _check_part(part, known)
        part["name"] = make_name(number, part["revision"])
        if key(part["name"]) in known["names"] or key(part["name"]) in names:
            errors.append(problem(PARTS, part["row"], "revision", "%s is already the name of another part or a "
                                  "Cancelled revision. Use another revision." % part["name"]))
        names[key(part["name"])] = part["row"]
        if number:
            new[key(number)] = part

    boms, seen, skipped_parents = {}, {}, set()
    for line in lines:
        missing = _missing(LINES, line)
        parent, component = line.get("parent"), line.get("component")
        revision = None
        if parent:
            revision, skip, refusal = _parent(parent, new, known)
            if skip:
                if key(parent) not in skipped_parents:
                    skipped.append({"sheet": LINES, "row": line["row"], "name": parent, "reason": skip})
                skipped_parents.add(key(parent))
                continue
            if refusal:
                missing.append(problem(LINES, line["row"], "parent", refusal))
        errors += missing
        if not component:
            continue
        pair = key(parent), key(component)
        if parent and pair[0] == pair[1]:
            errors.append(problem(LINES, line["row"], "component", "A part cannot contain itself."))
            continue
        if parent and pair in seen:
            errors.append(problem(LINES, line["row"], "component", "%s is already on row %d of the same BOM. "
                                  "Add the quantities together." % (component, seen[pair])))
            continue
        seen[pair] = line["row"]
        target, refusal = _component(component, new, known)
        if refusal:
            errors.append(problem(LINES, line["row"], "component", refusal))
            continue
        line = dict(line)
        errors += _check_line(line, target, known)
        if revision:
            bom = boms.setdefault(revision, {"item_revision": revision, "row": line["row"], "lines": []})
            bom["lines"].append({
                "row": line["row"], "sequence": (len(bom["lines"]) + 1) * 10,
                "component_type": target["component_type"], "component": target["component"],
                "qty": line.get("qty"), "uom": line.get("uom")})
    errors += _find_loops(boms.values(), known)
    order = {PARTS: 0, LINES: 1}
    errors.sort(key=lambda e: (order[e["sheet"]], e["row"]))
    return {"parts": list(new.values()), "boms": list(boms.values()), "skipped": skipped, "errors": errors}


def csv_text(errors):
    """The problems as CSV. A cell that a spreadsheet would run as a formula starts with a quote."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(("Sheet", "Row", "Column", "What to do"))
    for error in errors:
        writer.writerow([_plain(error[field]) for field in ("sheet", "row", "column", "message")])
    return out.getvalue()


def _plain(value):
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
