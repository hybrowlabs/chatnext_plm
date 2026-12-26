# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""A small stand-in for ``frappe`` so APIs and reports run without a site.

``tables`` maps a DocType to row dicts. ``get_all`` and ``get_list`` apply the
``=``, ``!=``, ``<``, ``>=``, ``in``, ``like`` and ``is set`` filters, ``or_filters`` and the limit;
ordering is ignored.
Real permission evaluation is not imitated: ``denied`` lists refused checks.
"""

import datetime
import html
import importlib
import sys
import types
import unittest

NOW = datetime.datetime(2026, 1, 20)


def _cint(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):  # Frappe reads what is not a number as 0
        return 0


class Row(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


def _matches(row, field, wanted):
    value = row.get(field)
    if not isinstance(wanted, (list, tuple)):
        # A Check that a test leaves out is 0, as in the database.
        return value == wanted or (wanted == 0 and value is None)
    op, arg = wanted
    if op == "!=":
        return value != arg
    if op == ">":
        return (value or 0) > arg
    if op == "<":
        return (value or 0) < arg
    if op == ">=":
        return value is not None and str(value) >= str(arg)
    if op == "<=":
        return not value or str(value) <= str(arg)  # as in Frappe, an empty date counts as an early one
    if op == "in":
        return value in arg
    if op == "not in":
        return value not in arg
    if op == "like":
        return arg.strip("%").lower() in (value or "").lower()
    if op == "is":
        return bool(value) == (arg == "set")
    raise NotImplementedError(op)


class Doc(Row):
    def __init__(self, frappe, doctype, values):
        super().__init__(values)
        self.__dict__["_frappe"], self.__dict__["_doctype"] = frappe, doctype
        self.__dict__["flags"] = Row()

    def __getitem__(self, key):
        raise TypeError("'%s' object is not subscriptable" % self._doctype)

    def __setitem__(self, key, value):
        raise TypeError("'%s' object does not support item assignment" % self._doctype)

    def __setattr__(self, key, value):
        dict.__setitem__(self, key, value)

    def apply_fieldlevel_read_permissions(self):
        for doctype, field in self._frappe.hidden_fields:
            if doctype == self._doctype:
                self.pop(field, None)

    def as_dict(self):
        return Row(self)

    def check_permission(self, ptype):
        self._frappe.has_permission(self._doctype, ptype, self.name, throw=True)

    def add_comment(self, kind, text):
        self._frappe.comments.append((self.name, text))

    def save(self):
        self._frappe.saved.append((self._doctype, self.name))


class ChildDoc(Doc):
    """A child row of a loaded document; writes reach the fixture row it was read from."""

    def __init__(self, frappe, doctype, row):
        super().__init__(frappe, doctype, row)
        self.__dict__["_row"] = row

    def __setattr__(self, key, value):
        super().__setattr__(key, value)
        self._row[key] = value


class FakeFrappe(types.ModuleType):
    class PermissionError(Exception):
        pass

    class ValidationError(Exception):
        pass

    class DoesNotExistError(ValidationError):
        pass

    def __init__(self):
        super().__init__("frappe")
        self.tables, self.denied = {}, set()
        self.hidden_fields = set()  # {(doctype, field)} above the caller's permlevel
        self.roles, self.session = [], types.SimpleNamespace(user="me@example.com")
        self.comments, self.saved, self.enqueued = [], [], []
        self.flags = Row()
        self.generate_hash = lambda length=10: __import__("uuid").uuid4().hex[:length]
        self.singles = {}  # {(doctype, field): value}
        self.db = types.SimpleNamespace(
            get_value=self._get_value, get_values=self._get_values, set_value=self._set_value, commit=lambda: None,
            get_single_value=lambda doctype, field: self.singles.get((doctype, field)),
            exists=lambda doctype, filters: bool(self._select(doctype, filters)),
            count=lambda doctype, filters=None: len(self._select(doctype, filters)))
        self.utils = types.ModuleType("frappe.utils")
        self.utils.now_datetime = lambda: NOW
        self.utils.get_url = lambda path="": "https://site" + path
        self.utils.get_url_to_form = lambda doctype, name: "https://site/%s" % name
        self.utils.getdate = lambda value=None: str(value or NOW)[:10]
        self.utils.cint = _cint
        self.utils.escape_html = html.escape
        self.utils.nowdate = lambda: str(NOW)[:10]

    def _select(self, doctype, filters=None):
        if isinstance(filters, str):
            filters = {"name": filters}
        return [r for r in self.tables.get(doctype, [])
                if all(_matches(r, f, w) for f, w in (filters or {}).items())]

    def get_all(self, doctype, filters=None, fields=None, pluck=None, or_filters=None,
                limit=None, limit_page_length=None, as_list=False, **kwargs):
        rows = self._select(doctype, filters)
        if or_filters:
            rows = [r for r in rows if any(_matches(r, f, w) for f, w in or_filters.items())]
        rows = rows[:limit or limit_page_length or None]
        if as_list:
            return tuple(tuple(r.get(field) for field in fields) for r in rows)
        return [r.get(pluck) for r in rows] if pluck else [Row(r) for r in rows]

    get_list = get_all

    def get_doc(self, doctype, name):
        doc = Doc(self, doctype, self._select(doctype, name)[0])
        # Child rows of a real Document are Documents too, so they refuse row["field"].
        for field, value in list(doc.items()):
            if isinstance(value, list) and all(isinstance(row, dict) for row in value):
                dict.__setitem__(doc, field,
                                 [ChildDoc(self, "%s %s" % (doctype, field), row) for row in value])
        return doc

    def _get_value(self, doctype, name, field="name", as_dict=False, for_update=False):
        rows = self._select(doctype, name) if name is not None else []  # as in Frappe
        if not rows:
            return None
        if isinstance(field, list):
            return Row({f: rows[0].get(f) for f in field})
        return rows[0].get(field)

    def _get_values(self, doctype, filters, fieldname, as_dict=False, for_update=False):
        return [Row({f: r.get(f) for f in fieldname}) for r in self._select(doctype, filters)]

    def _set_value(self, doctype, name, values, value=None, **kwargs):
        for row in self._select(doctype, name):
            row.update(values if isinstance(values, dict) else {values: value})

    def get_roles(self, user=None):
        return self.roles if user in (None, self.session.user) else self.tables["roles"][user]

    def has_permission(self, doctype, ptype="read", doc=None, throw=False, user=None):
        allowed = not {(doctype, ptype), (doctype, ptype, user)} & self.denied
        if not allowed and throw:
            raise self.PermissionError(doctype)
        return allowed

    def only_for(self, roles, message=False):
        if not set(roles) & set(self.roles):
            raise self.PermissionError

    def throw(self, message, exc=None, **kwargs):
        raise (exc or self.ValidationError)(message)

    def msgprint(self, message, **kwargs):
        pass

    def whitelist(self, *args, **kwargs):
        return lambda function: function

    def get_hooks(self, name):
        return []

    def enqueue(self, method, **kwargs):
        self.enqueued.append(kwargs)

    def parse_json(self, value):
        return value

    def _dict(self, values):
        return Row(values)

    def _(self, message):
        return message


def _fresh(name):
    return name.startswith(("chatnext_plm.api", "chatnext_plm.sync_jobs", "chatnext_plm.chatnext_plm.",
                            "chatnext_plm.extensions", "chatnext_plm.samples", "chatnext_plm.permissions",
                            "chatnext_plm.root_redirect", "chatnext_plm.integration.download_log",
                            "chatnext_plm.integration.item_text",
                            "chatnext_plm.integration.cad_files",
                            "chatnext_plm.integration.parent_boms",
                            "chatnext_plm.integration.subcontracting_boms",
                            "chatnext_plm.integration.variant_items",
                            "chatnext_plm.integration.version_files", "chatnext_plm.patches.")) and name != "chatnext_plm.permissions_matrix"


def _forget_app_modules():
    """Drop modules bound to an earlier stub, including the attribute on their package
    (``from package import module`` reads that first, even after sys.modules is cleared)."""
    for name, module in list(sys.modules.items()):
        if not name.startswith("chatnext_plm"):
            continue
        for attr, value in list(vars(module).items()):
            if isinstance(value, types.ModuleType) and _fresh(value.__name__):
                delattr(module, attr)
        if _fresh(name):
            del sys.modules[name]


def notification_log(listed):
    """Stand-ins for the module that lists messages in the app; listed gets (users, message)."""
    path = "frappe.desk.doctype.notification_log.notification_log"
    parts = path.split(".")
    modules = {".".join(parts[:n]): types.ModuleType(".".join(parts[:n]))
               for n in range(2, len(parts) + 1)}
    modules[path].enqueue_create_notification = lambda users, doc: listed.append((users, doc))
    return modules


class FrappeTest(unittest.TestCase):
    """Installs a fresh FakeFrappe and imports app modules against it."""

    def setUp(self):
        self.frappe = FakeFrappe()
        self._saved = dict(sys.modules)
        sys.modules.update({"frappe": self.frappe, "frappe.utils": self.frappe.utils})
        self.listed = []
        sys.modules.update(notification_log(self.listed))
        sys.modules["frappe.utils.caching"] = self._caching()
        _forget_app_modules()

    def _caching(self):
        """Notes how each function is cached, in self.cached, and always calls it."""
        self.cached = {}
        module = types.ModuleType("frappe.utils.caching")

        def redis_cache(**options):
            def keep(function):
                self.cached[function.__name__] = options
                return function
            return keep
        module.redis_cache = redis_cache
        return module

    def tearDown(self):
        for name in set(sys.modules) - set(self._saved):
            del sys.modules[name]
        sys.modules.update(self._saved)

    def clean_descriptions(self, on=1):
        """ERPNext's setting that cleans Item descriptions, with a stand-in for Frappe's cleaning."""
        self.frappe.singles[("Stock Settings", "clean_description_html")] = on
        module = types.ModuleType("frappe.utils.html_utils")
        module.clean_html = lambda text: text.replace("&amp;", "&").replace("&", "&amp;")
        sys.modules["frappe.utils.html_utils"] = module

    def hide(self, doctype, *names):
        """Keep these records from get_list, as a User Permission does; get_all still reads them."""
        def get_list(wanted, *args, **kwargs):
            tables = self.frappe.tables
            if wanted != doctype:
                return self.frappe.get_all(wanted, *args, **kwargs)
            self.frappe.tables = {**tables, doctype: [r for r in tables[doctype] if r["name"] not in names]}
            try:
                return self.frappe.get_all(wanted, *args, **kwargs)
            finally:
                self.frappe.tables = tables
        self.frappe.get_list = get_list

    def load(self, name):
        return importlib.import_module("chatnext_plm." + name)
