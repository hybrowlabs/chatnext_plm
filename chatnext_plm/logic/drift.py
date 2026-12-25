# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free drift detection between PLM source values and ERPNext targets."""

_ITEM_FIELDS = (
	"item_name", "description", "item_group", "stock_uom", "disabled",
	"plm_revision_label", "plm_lifecycle_state",
)
ITEM_FIELD_MAP = {f: f for f in _ITEM_FIELDS}
BOM_FIELDS = ("quantity", "uom", "plm_revision_label")
BOM_FLAGS = ("is_active", "is_default")
LINE_FIELDS = ("qty", "uom", "plm_reference_designator", "plm_is_phantom", "plm_scrap_percent")
_NUMBERS = ("quantity", "qty", "is_active", "is_default", "plm_is_phantom", "plm_scrap_percent")


def _norm(value):
	if value is None:
		return ""
	if isinstance(value, float) and value == int(value):
		return str(int(value))
	return str(value).strip()


def diff_fields(expected, actual, field_map):
	"""Compare expected (PLM) vs actual (ERPNext) via field_map {plm_field: erp_field}.

	Returns a list of {field, expected, actual} for each mismatch.
	"""
	out = []
	for plm_field, erp_field in field_map.items():
		exp, act = expected.get(plm_field), actual.get(erp_field)
		if _norm(exp) != _norm(act):
			out.append({"field": erp_field, "expected": exp, "actual": act})
	return out


def diff_bom(expected, actual, fields, tolerance):
	"""Compare the header ``fields`` and the lines of an ERPNext BOM with the wanted ones.

	``expected["items"]`` rows may carry ``qty_options``: every quantity accepted
	for that line. A line without a unit takes ERPNext's, so none is compared.
	"""
	out = [
		{"field": f, "expected": expected[f], "actual": actual.get(f)}
		for f in fields
		if not _same(f, expected[f], actual.get(f), tolerance)
	]
	wanted, found = _by_item(expected["items"]), _by_item(actual["items"])
	for code in sorted(set(wanted) | set(found)):
		rows, others = wanted.get(code, []), found.get(code, [])
		if len(rows) != len(others):
			kind = "missing" if len(rows) > len(others) else "extra"
			out.append({"field": "lines", "expected": len(rows), "actual": len(others), "note": f"{kind} {code}"})
			continue
		for row, other in zip(rows, others):
			out.extend(_diff_line(code, row, other, tolerance))
	return out


def diff_conversions(lines, conversion):
	"""Lines that ERPNext counted one for one because it had no unit conversion.

	``conversion(uom, item_code)`` returns the factor, or ``None``, and the stock unit. Another
	factor than 1 is left alone: it was right when the BOM was made.
	"""
	out = []
	for line in lines:
		if not line.get("uom") or float(line.get("conversion_factor") or 1) != 1:
			continue
		factor, stock_uom = conversion(line["uom"], line["item_code"])
		if factor != 1:
			code, uom = line["item_code"], line["uom"]
			reason = f"it is {factor:g}" if factor else "it has no conversion"
			out.append({
				"field": f"{code} conversion_factor", "expected": factor, "actual": 1,
				"note": f"{code}: ERPNext counts 1 {uom} as 1 {stock_uom}, but {reason}",
			})
	return out


def replaced_still_used(names):
	"""Replaced BOMs of this part that other ERPNext BOMs still build from. A retry moves those."""
	return [{"field": "bom_no", "expected": None, "actual": name,
	         "note": f"other ERPNext BOMs still use the replaced {name}; retry the sync to move them"}
	        for name in names]


def _by_item(lines):
	grouped = {}
	for line in lines:
		grouped.setdefault(line["item_code"], []).append(line)
	for rows in grouped.values():
		rows.sort(key=lambda r: (float(r.get("qty") or 0), _norm(r.get("plm_reference_designator"))))
	return grouped


def _diff_line(code, row, other, tolerance):
	for field in LINE_FIELDS:
		if field == "uom" and not row.get("uom"):
			continue
		options = row.get("qty_options") if field == "qty" else None
		if not any(_same(field, v, other.get(field), tolerance) for v in options or [row.get(field)]):
			yield {"field": f"{code} {field}", "expected": row.get(field), "actual": other.get(field)}


def _same(field, expected, actual, tolerance):
	if field in _NUMBERS:
		return abs(float(expected or 0) - float(actual or 0)) <= tolerance
	return _norm(expected) == _norm(actual)


def summarize(item_diffs):
	return "; ".join(
		d.get("note") or f"{d['field']}: PLM={d['expected']!r} ERPNext={d['actual']!r}" for d in item_diffs
	)
