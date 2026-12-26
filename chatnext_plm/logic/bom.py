# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free BOM structure logic.

A BOM structure is a mapping parent -> list of line dicts. A line dict has
at least component and qty (default 1) and optionally scrap_percent
is_phantom and component_type. A line that names an ERPNext Item ends there:
a revision may have the same name, and its BOM is not the Item's. Nothing here imports frappe, so it is unit-testable
without a site.
"""

from collections import defaultdict


class BOMCycleError(ValueError):
    def __init__(self, path):
        self.path = list(path)
        super().__init__("BOM cycle: " + " -> ".join(self.path))


def is_item(line):
    """Whether the line names an ERPNext Item, not a part revision."""
    return line.get("component_type") == "Item"


def label(line):
    """The name of the component, which tells an Item from a revision of the same name."""
    return line.get("component") + " (Item)" if is_item(line) else line.get("component")


def _sub_assemblies(structure, node):
    """The lines of ``node`` that can lead to another BOM."""
    return [line for line in structure.get(node, ()) if not is_item(line)]


def find_cycle(structure, root=None):
    """Return the first cycle as a list of nodes (first == last), else None.

    With root only the part reachable from root is checked.
    """
    WHITE, GREY, BLACK = 0, 1, 2
    colour = defaultdict(int)

    def visit(start):
        stack = [(start, iter(_sub_assemblies(structure, start)))]
        path = [start]
        colour[start] = GREY
        while stack:
            node, it = stack[-1]
            for line in it:
                child = line["component"]
                if colour[child] == GREY:
                    return path[path.index(child):] + [child]
                if colour[child] == WHITE:
                    colour[child] = GREY
                    path.append(child)
                    stack.append((child, iter(_sub_assemblies(structure, child))))
                    break
            else:
                colour[node] = BLACK
                path.pop()
                stack.pop()
        return None

    starts = [root] if root is not None else list(structure)
    for s in starts:
        if colour[s] == WHITE:
            cycle = visit(s)
            if cycle:
                return cycle
    return None


def per_unit(lines, quantity):
    """Lines of a BOM that makes ``quantity`` units, restated for one unit (0 or unset is 1)."""
    made = float(quantity or 1)
    return [dict(line, qty=float(line.get("qty") or 0) / made) for line in lines]


MAX_DEPTH = 50


def levels_within(structure, root, limit):
    """How many whole levels explode can list in ``limit`` rows, at least one; None if all fit."""
    paths, rows = {root: 1}, 0
    for level in range(1, MAX_DEPTH + 1):
        below, listed = defaultdict(int), 0
        for node, count in paths.items():
            listed += count * len(structure.get(node, ()))
            for line in _sub_assemblies(structure, node):
                below[line["component"]] += count
        if not listed:
            return None
        rows += listed
        if rows > limit and level > 1:
            return level - 1
        if rows > limit and any(structure.get(component) for component in below):
            return 1
        paths = below
    return None


def explode(structure, root, qty=1.0, max_depth=MAX_DEPTH, levels=None):
    """Multi-level explosion. Returns rows {component, level, qty, parent}
    in depth-first order; qty is the total for the requested root quantity,
    including scrap. Raises BOMCycleError on loops. levels stops after that many.
    """
    rows = []

    def walk(node, mult, level, trail):
        lines = structure.get(node, ())
        if lines and level > max_depth:
            raise ValueError("BOM deeper than %d levels" % max_depth)
        for line in lines:
            child = line["component"]
            if child in trail and not is_item(line):
                raise BOMCycleError(trail + [child])
            q = mult * float(line.get("qty", 1) or 0)
            q *= 1 + float(line.get("scrap_percent", 0) or 0) / 100.0
            rows.append({"component": child, "level": level, "qty": q,
                         "parent": node, "is_phantom": bool(line.get("is_phantom")),
                         "component_type": line.get("component_type"), "uom": line.get("uom")})
            if level != levels and not is_item(line):
                walk(child, q, level + 1, trail + [child])

    walk(root, float(qty), 1, [root])
    return rows


def _users(structure):
    """{component: the assemblies with it on their BOM}"""
    users = defaultdict(set)
    for parent, lines in structure.items():
        for line in lines:
            users[line["component"]].add(parent)
    return users


def assemblies_above(structure, target):
    """Rows {parent, level}: each assembly that holds target once, at its nearest level."""
    users = _users(structure)
    rows, seen, frontier = [], {target}, [target]
    while frontier:
        above = {parent for part in frontier for parent in users.get(part, ())}
        frontier = sorted(above - seen)
        seen.update(frontier)
        level = rows[-1]["level"] + 1 if rows else 1
        rows += [{"parent": parent, "level": level} for parent in frontier]
    return rows


def where_used(structure, target, multi_level=True, limit=None):
    """Parents that use target. Returns rows {parent, level, path};
    path runs from the using assembly down to target. Cycle safe.
    There is a row for every path, so they multiply where parts are shared:
    limit stops at that many rows, the nearest levels first.
    """
    reverse = _users(structure)
    rows, seen = [], set()
    frontier = [(target, [target])]
    level = 1
    while frontier:
        nxt = []
        for node, path in frontier:
            for parent in sorted(reverse.get(node, ())):
                if parent in path:
                    continue
                new_path = [parent] + path
                if (parent, tuple(new_path)) in seen:
                    continue
                seen.add((parent, tuple(new_path)))
                rows.append({"parent": parent, "level": level, "path": new_path})
                if len(rows) == limit:
                    return rows
                nxt.append((parent, new_path))
        if not multi_level:
            break
        frontier = nxt
        level += 1
    return rows


# What an author sets on a BOM line.
LINE_FIELDS = ("sequence", "find_number", "bom_line_id", "component_type", "component", "qty", "uom", "scrap_percent",
               "reference_designator", "is_phantom", "notes", "effective_from", "effective_to", "serial_from",
               "serial_to", "condition_expr", "line_metadata_json")


def diff_lines(old_lines, new_lines):
    """Compare two line lists keyed by component. Returns dict with
    added, removed, changed (each change lists field deltas).
    The lines of a repeated component are compared as one: quantities are
    summed, and each other field lists the distinct values of those lines.
    Where one list has an Item and a revision of the same name, the Item goes by its label.
    """
    a, b = _by_component(old_lines, new_lines)
    added = [b[c] for c in sorted(b) if c not in a]
    removed = [a[c] for c in sorted(a) if c not in b]
    changed = []
    for c in sorted(set(a) & set(b)):
        deltas = {f: {"from": a[c][f], "to": b[c][f]}
                  for f in ("qty",) + COMPARED_FIELDS if a[c][f] != b[c][f]}
        if deltas:
            changed.append({"component": c, "changes": deltas})
    return {"added": added, "removed": removed, "changed": changed}


COMPARED_FIELDS = ("component_type", "uom", "scrap_percent", "reference_designator", "is_phantom", "find_number",
                   "effective_from", "effective_to", "serial_from", "serial_to", "condition_expr")


def _by_component(*lists):
    """For each list, {component: its lines as one}."""
    shared = set()
    for lines in lists:
        shared |= ({l["component"] for l in lines if is_item(l)}
                   & {l["component"] for l in lines if not is_item(l)})
    found = []
    for lines in lists:
        grouped = defaultdict(list)
        for line in lines:
            grouped[label(line) if line["component"] in shared else line["component"]].append(line)
        found.append({component: _as_one_line(component, same) for component, same in grouped.items()})
    return found


def _as_one_line(component, lines):
    # rounded after adding up, so float error does not show as a difference
    merged = dict(lines[0], component=component, qty=round(sum(float(l.get("qty") or 0) for l in lines), 9))
    for field in COMPARED_FIELDS:
        merged[field] = _combined(field, lines)
    return merged


def _combined(field, lines):
    """The one value of ``field`` across the lines, or all of them as text."""
    if field == "scrap_percent":
        values = {float(l.get(field) or 0) for l in lines}
    elif field == "is_phantom":
        values = {bool(l.get(field)) for l in lines}
    else:
        values = {str(l.get(field)) for l in lines if l.get(field)}
    if len(values) > 1:
        return ", ".join(_as_text(v) for v in sorted(values))
    return values.pop() if values else None


def _as_text(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return "%.15g" % value
    return value or "none"


def comparison_rows(old_lines, new_lines):
    """One row per component of either list: quantity before, after and what happened."""
    a, b = _by_component(old_lines, new_lines)
    changed = {c["component"]: c["changes"] for c in diff_lines(old_lines, new_lines)["changed"]}
    rows = []
    for component in sorted(set(a) | set(b)):
        before, after = (_as_text(float(side[component]["qty"])) if component in side else ""
                         for side in (a, b))
        status = ("Added" if component not in a else "Removed" if component not in b
                  else "Changed" if component in changed else "Same")
        detail = ", ".join(
            "%s %s → %s" % (f.replace("_", " "), _as_text(d["from"]), _as_text(d["to"]))
            for f, d in changed.get(component, {}).items() if f != "qty")
        rows.append({"component": component, "before": before, "after": after,
                     "status": status, "detail": detail})
    return rows


def compared(old_lines, new_lines):
    """{component: Added, Removed, Quantity, Changed (another field) or Same}."""
    return {row["component"]: "Quantity" if row["status"] == "Changed" and row["before"] != row["after"]
            else row["status"] for row in comparison_rows(old_lines, new_lines)}


def compared_line(found, line):
    """What ``compared`` found for a line of one of the lists."""
    return found.get(label(line), found.get(line.get("component")))


def cad_names(rows, part_numbers):
    """{component: the names its part may carry in a CAD file}.

    The code, the part number of a revision, and the title unless another part has it too.
    """
    number = {r["component"]: part_numbers.get(r["component"], r["component"].removesuffix(" (Item)"))
              for r in rows}
    titled = defaultdict(set)
    for row in rows:
        titled[(row.get("title") or "").strip().lower()].add(number[row["component"]])
    names = {}
    for row in rows:
        component, title = row["component"], (row.get("title") or "").strip()
        alone = title and len(titled[title.lower()]) == 1
        names[component] = list(dict.fromkeys(
            [component, number[component], *([title] if alone else [])]))
    return names


def release_order(structure, roots):
    """Revisions to release, children before parents.

    ``roots`` are the BOM parents being released together; only those that are
    themselves in ``roots`` are returned (sub-assemblies already Released are
    not touched). Raises BOMCycleError on loops.
    """
    wanted = set(roots)
    order, state = [], {}

    def visit(node, trail):
        if state.get(node) == 2:
            return
        if state.get(node) == 1:
            raise BOMCycleError(trail + [node])
        state[node] = 1
        for line in _sub_assemblies(structure, node):
            if line["component"] in wanted:
                visit(line["component"], trail + [node])
        state[node] = 2
        order.append(node)

    for r in sorted(wanted):
        visit(r, [])
    return order


def describe_diff(diff):
    """``diff_lines`` output as short sentences, one per component."""
    out = ["%s %s: qty per unit %s" % (kind, line["component"], _as_text(float(line.get("qty") or 0)))
           for kind, key in (("Added", "added"), ("Removed", "removed")) for line in diff[key]]
    for change in diff["changed"]:
        deltas = ", ".join(
            "%s %s → %s" % ("qty per unit" if f == "qty" else f.replace("_", " "),
                            _as_text(d["from"]), _as_text(d["to"]))
            for f, d in change["changes"].items())
        out.append("Changed %s: %s" % (change["component"], deltas))
    return out
