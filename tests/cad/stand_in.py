# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A small stand-in for Frappe: only what the controllers of this app call."""

import importlib
import sys
import types


class Refused(Exception):
    """What frappe.throw raises here."""


class Row(dict):
    """A document or a table row: fields as attributes, None when absent."""

    def __getattr__(self, field):
        return self.get(field)

    def __setattr__(self, field, value):
        self[field] = value

    def append(self, table, values):
        self.setdefault(table, []).append(Row(values))


class Query:
    def __init__(self, sql):
        self.sql = sql

    def get_sql(self):
        return self.sql


class StandIn:
    def __init__(self):
        self.roles = {}
        self.readable = {}  # user -> names of the PLM Documents the user may read
        self.no_document_role = set()
        self.singles = {}
        self.saved = []
        self.translations = {}
        self.module = self._build()

    def _build(self):
        frappe = types.ModuleType("frappe")
        frappe._ = lambda text, *args, **kwargs: self.translations.get(text, text)
        frappe.throw = self._throw
        frappe.PermissionError = type("PermissionError", (Exception,), {})
        frappe.session = Row(user="engineer@example.com")
        frappe.get_roles = lambda user=None: self.roles.get(user or frappe.session.user, [])
        frappe.has_permission = self._has_permission
        frappe.db = types.SimpleNamespace(escape=lambda value: f"'{value}'")
        frappe.qb = types.SimpleNamespace(get_query=self._get_query)
        frappe.get_single = lambda doctype: self.singles.setdefault(doctype, Row())
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = type("Document", (Row,), {})
        return {"frappe": frappe, "frappe.model": model, "frappe.model.document": document}

    @staticmethod
    def _throw(message, *args, **kwargs):
        raise Refused(message)

    def _has_permission(self, doctype, ptype="read", doc=None, user=None):
        assert (doctype, ptype) == ("PLM Document", "read")
        return doc in self.readable.get(user, ())

    def _get_query(self, doctype, fields, user, ignore_permissions):
        assert (doctype, fields, ignore_permissions) == ("PLM Document", ["name"], False)
        if user in self.no_document_role:
            raise self.module["frappe"].PermissionError
        return Query(f"SELECT name FROM documents_of('{user}')")


def load(monkeypatch, *names):
    """Import modules of this app against a fresh stand-in. Return it and the modules."""
    stand_in = StandIn()
    for name, module in stand_in.module.items():
        monkeypatch.setitem(sys.modules, name, module)
    loaded = []
    for name in names:
        monkeypatch.delitem(sys.modules, name, raising=False)
        loaded.append(importlib.import_module(name))
        monkeypatch.setitem(sys.modules, name, loaded[-1])
    return (stand_in, *loaded)
