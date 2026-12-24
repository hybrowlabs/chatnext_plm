# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Fail on Frappe pitfalls that a general linter does not see.

A line that is safe despite a rule says why: ``# gate: ok - <reason>``.
"""
import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALLOW = "# gate: ok - "
TRANSLATORS = ("_", "frappe._")

MESSAGES = {
    "commit": "a manual commit or rollback breaks the request's transaction",
    "sql": "build SQL with the query builder or a constant string with parameters",
    "guest": "allow_guest opens the method to anyone on the network",
    "eval": "eval and exec run text as code",
    "untranslated": "wrap the message in _() so it can be translated",
    "fstring-translation": "_(f\"...\") is never found by translation; use _(\"{0}\").format()",
}


def _name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return "%s.%s" % (_name(node.value), node.attr)
    return ""


def _built_from_text(node):
    """A message put together from a literal with +, % or .format."""
    if isinstance(node, ast.BinOp):
        return _built_from_text(node.left) or _built_from_text(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        # "<br>".join(...) is left out: its parts are translated where they are made.
        return node.func.attr == "format" and _built_from_text(node.func.value)
    return isinstance(node, ast.JoinedStr) or (
        isinstance(node, ast.Constant) and isinstance(node.value, str))


def _rules(call):
    name, first = _name(call.func), call.args[0] if call.args else None
    literal = isinstance(first, ast.Constant) and isinstance(first.value, str)
    if name in ("frappe.db.commit", "frappe.db.rollback"):
        yield "commit"
    if name == "frappe.db.sql" and first is not None and not literal:
        yield "sql"
    if name == "frappe.whitelist" and any(
            k.arg == "allow_guest" and getattr(k.value, "value", False) for k in call.keywords):
        yield "guest"
    if name in ("eval", "exec"):
        yield "eval"
    if name in ("frappe.throw", "frappe.msgprint") and _built_from_text(first):
        yield "untranslated"
    if name in TRANSLATORS and isinstance(first, ast.JoinedStr):
        yield "fstring-translation"


def check_source(source):
    """(line, rule) for every finding in one file."""
    lines = source.splitlines()
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        allowed = any(ALLOW in line for line in lines[node.lineno - 1:node.end_lineno])
        if not allowed:
            found.extend((node.lineno, rule) for rule in _rules(node))
    return sorted(found)


def command_line_only(path):
    """Bench and demo scripts own their transaction, so they may commit."""
    return path.name.startswith("bench_") or "demo" in path.parts


def main(root=ROOT / "chatnext_plm"):
    total = 0
    for path in sorted(root.rglob("*.py")):
        for line, rule in check_source(path.read_text()):
            if rule == "commit" and command_line_only(path.relative_to(root)):
                continue
            print("%s:%d: %s: %s" % (path.relative_to(root.parent), line, rule, MESSAGES[rule]))
            total += 1
    print("quality gate: %d finding(s)" % total)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
