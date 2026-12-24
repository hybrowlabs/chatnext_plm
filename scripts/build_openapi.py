#!/usr/bin/env python3
# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Write docs/openapi.json from the whitelisted methods in the source."""

import ast
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "docs/openapi.json"


def whitelisted(function):
    for decorator in function.decorator_list:
        call = decorator.func if isinstance(decorator, ast.Call) else decorator
        if ast.unparse(call) == "frappe.whitelist":
            return True
    return False


def operation(module, function):
    args = function.args.args
    required = [a.arg for a in args[:len(args) - len(function.args.defaults)]]
    schema = {"type": "object", "properties": {a.arg: {} for a in args}}
    if required:
        schema["required"] = required
    described = {
        "operationId": "%s.%s" % (module, function.name),
        "tags": [module.replace("chatnext_plm.", "")],
        "summary": (ast.get_docstring(function) or function.name).split("\n\n")[0].replace("\n", " "),
        "responses": {"200": {"description": "The return value is in `message`."},
                      "403": {"description": "Not permitted"},
                      "417": {"description": "Refused by validation"}},
    }
    if args:
        described["requestBody"] = {"content": {"application/json": {"schema": schema}}}
    return described


def build():
    paths = {}
    for path in sorted((ROOT / "chatnext_plm").rglob("*.py")):
        module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.FunctionDef) and whitelisted(node):
                paths["/api/method/%s.%s" % (module, node.name)] = {"post": operation(module, node)}
    return {
        "openapi": "3.0.3",
        "info": {"title": "Chatnext PLM API", "version": "1.0",
                 "description": "Whitelisted methods. Every method checks the caller's permissions."},
        "components": {"securitySchemes": {"token": {
            "type": "apiKey", "in": "header", "name": "Authorization",
            "description": "token <api_key>:<api_secret>"}}},
        "security": [{"token": []}],
        "paths": paths,
    }


def render():
    return json.dumps(build(), indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    TARGET.write_text(render())
