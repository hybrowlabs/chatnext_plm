# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free effectivity: does a BOM or a BOM line apply to a given build?

A record may limit itself to a range of dates, serial numbers or lot numbers, and
a line also by a condition such as ``region == "EU" and volts >= 200``. What the
caller does not ask about never excludes anything.
"""

import ast
import json
import operator
import re

RANGES = (("effective_from", "effective_to"), ("serial_from", "serial_to"), ("lot_from", "lot_to"))
JSON_FIELDS = ("bom_metadata_json", "line_metadata_json")
MAX_CONDITION = 500

_COMPARE = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
}
_ALLOWED = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.USub,
            ast.Compare, ast.Name, ast.Load, ast.Constant, ast.Tuple, ast.List, *_COMPARE)


class ConditionError(ValueError):
    pass


def is_effective(record, on=None, serial=None, lot=None, context=None):
    """Whether a BOM or line (a mapping) applies. ``context`` feeds its condition."""
    for (low, high), value in zip(RANGES, (on, serial, lot)):
        if value not in (None, "") and not _within(value, record.get(low), record.get(high)):
            return False
    expression = record.get("condition_expr")
    if not expression or context is None:
        return True
    tree = parse_condition(expression)
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    if not names <= set(context):
        return True
    try:
        return bool(_value(tree.body, context))
    except TypeError:
        raise ConditionError("Cannot evaluate %r with these values" % expression) from None


def effective_lines(bom, lines, **build):
    """The lines that apply to a build; none when the BOM itself does not."""
    if not is_effective(bom, **build):
        return []
    return [line for line in lines if is_effective(line, **build)]


def parse_condition(expression):
    """The syntax tree of a condition: names, constants, comparisons, and/or/not."""
    if len(expression) > MAX_CONDITION:
        raise ConditionError("A condition is limited to %d characters" % MAX_CONDITION)
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        raise ConditionError("Not a valid condition: %s" % expression) from None
    if not all(isinstance(node, _ALLOWED) for node in ast.walk(tree)):
        raise ConditionError(
            "A condition may only compare names and values with and, or, not: %s" % expression)
    return tree


def problems(record):
    """What is wrong with the effectivity and metadata fields of a BOM or line."""
    found = []
    for low, high in RANGES:
        start, end = record.get(low), record.get(high)
        if start and end and order_key(start) > order_key(end):
            found.append("%s is after %s" % (low, high))
    try:
        if record.get("condition_expr"):
            parse_condition(record.get("condition_expr"))
    except ConditionError as e:
        found.append(str(e))
    for field in JSON_FIELDS:
        if record.get(field) and not _is_object(record.get(field)):
            found.append("%s must be a JSON object" % field)
    return found


def _within(value, low, high):
    return (not low or order_key(low) <= order_key(value)) and (not high or order_key(value) <= order_key(high))


def order_key(value):
    """Sorts digits as numbers, so SN9 comes before SN10; works for ISO dates too."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part.upper())
            for part in re.split(r"(\d+)", str(value).strip()) if part]


def _is_object(text):
    if isinstance(text, dict):
        return True
    try:
        return isinstance(json.loads(text), dict)
    except (TypeError, ValueError):
        return False


def _value(node, context):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return context[node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_value(item, context) for item in node.elts]
    if isinstance(node, ast.UnaryOp):
        value = _value(node.operand, context)
        return not value if isinstance(node.op, ast.Not) else -value
    if isinstance(node, ast.BoolOp):
        combine = all if isinstance(node.op, ast.And) else any
        return combine(_value(item, context) for item in node.values)
    left = _value(node.left, context)
    for op, comparator in zip(node.ops, node.comparators):
        right = _value(comparator, context)
        if not _COMPARE[type(op)](left, right):
            return False
        left = right
    return True
