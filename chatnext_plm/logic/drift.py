# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free drift detection between PLM source values and ERPNext targets."""

ITEM_FIELD_MAP = {
	"description": "description",
	"item_group": "item_group",
	"stock_uom": "stock_uom",
}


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


def diff_bom_lines(expected_lines, actual_lines):
	"""Compare {item_code: qty} maps; returns missing, extra and changed components."""
	exp = {k: float(v) for k, v in expected_lines.items()}
	act = {k: float(v) for k, v in actual_lines.items()}
	return {
		"missing": sorted(set(exp) - set(act)),
		"extra": sorted(set(act) - set(exp)),
		"changed": sorted(k for k in set(exp) & set(act) if abs(exp[k] - act[k]) > 1e-9),
	}


def bom_has_drift(d):
	return bool(d["missing"] or d["extra"] or d["changed"])


def summarize(item_diffs):
	return "; ".join(f"{d['field']}: PLM={d['expected']!r} ERPNext={d['actual']!r}" for d in item_diffs)
