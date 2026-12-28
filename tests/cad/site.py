# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A small site in memory: records, savepoints, and the few rules of Chatnext PLM that this app relies on.

It proves the order and the conditions of the calls. `chatnext_plm/cad/test_cad_connector.py` proves them against the real code.
"""

import copy
import hashlib
import json
import types

import pytest

from tests.cad.stand_in import Row, StandIn, load

ME, ASHA = "me@example.com", "asha@example.com"
UNIQUE = {"PLM CAD File": "file_key", "PLM CAD Checkout": "document",
          "PLM CAD Check-in": "request_id"}


class ValidationError(Exception):
    pass


class UniqueValidationError(ValidationError):
    pass


class Site(StandIn):
    def __init__(self):
        self.tables = {}
        self.savepoints = {}
        self.messages = []
        self.on_document_update = self.on_state_change = None
        self.on_insert = {}  # doctype -> function that runs before a record is stored
        super().__init__()
        frappe = self.frappe = self.module["frappe"]
        frappe.ValidationError, frappe.UniqueValidationError = ValidationError, UniqueValidationError
        frappe.session.user = ME
        frappe.get_doc, frappe.get_all = self._get_doc, self._get_all
        frappe.get_list = self._get_list
        frappe.clear_last_message = lambda: self.messages and self.messages.pop()
        frappe.whitelist = self._whitelist
        frappe.flags = Row()
        frappe.local = types.SimpleNamespace(response={}, flags=frappe.flags, request_ip="192.0.2.1")
        frappe.get_hooks = lambda name: list(self.hooks.get(name, []))
        frappe.get_attr = lambda path: path  # a hook is the function itself here
        frappe.new_doc = lambda doctype: Record(self, {"doctype": doctype, "lines": []})
        frappe.delete_doc = lambda doctype, name, **kwargs: self.table(doctype).pop(name, None)
        frappe.db = types.SimpleNamespace(
            get_value=self._get_value,
            get_single_value=lambda doctype, field: self.singles.get(doctype, Row()).get(field),
            exists=lambda doctype, name: name in self.table(doctype),
            set_value=self._set_value, delete=self._delete, savepoint=self._savepoint,
            rollback=self._rollback)
        frappe.QueryDeadlockError = type("QueryDeadlockError", (Exception,), {})
        frappe.QueryTimeoutError = type("QueryTimeoutError", (Exception,), {})
        frappe.parse_json = lambda value: json.loads(value) if isinstance(value, str) else value
        frappe.as_json = json.dumps
        frappe.log_error = lambda title: self.errors.append(title)
        frappe.enqueue = lambda method, **kwargs: self.jobs.append({"method": method, **kwargs})
        self.jobs, self.errors, self.locked = [], [], []
        self.schemas = {}  # part class -> its attributes
        self.hidden, self.read_only, self.hooks = set(), set(), {}
        self.awaiting = {}  # part -> the change that will release it
        self.http = {}
        utils = types.ModuleType("frappe.utils")
        utils.now_datetime = lambda: "2026-12-26 10:00:00"
        utils.add_to_date = lambda date, hours: f"2026-12-{26 + hours // 24} 10:00:00"
        guard = types.ModuleType("chatnext_plm.api.guard")
        guard.json_list = self._json_list
        guard.json_object = lambda value: json.loads(value) if isinstance(value, str) else value
        guard.require_names = lambda *names: None
        guard.named = bool
        guard.plain_text = lambda value: value or ""
        guard.require_roles = self._require_roles
        classes = types.ModuleType("chatnext_plm.chatnext_plm.part_classes")
        classes.schema_of = lambda name: self.schemas.get(name, [])
        boms = types.ModuleType("chatnext_plm.chatnext_plm.doctype.plm_bom.plm_bom")
        boms.copy_to = self._copy_bom
        revisions = types.ModuleType("chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision")
        revisions.new_revision = self._new_revision
        frappe.utils = utils
        approvals = types.ModuleType("chatnext_plm.chatnext_plm.approvals")
        approvals.change_awaiting_release = lambda target, name: self.awaiting.get(name)
        self.module.update({"frappe.utils": utils, "chatnext_plm.api.guard": guard, classes.__name__: classes,
                            approvals.__name__: approvals, boms.__name__: boms, revisions.__name__: revisions})
        self.roles = {ME: ["PLM Engineer"], ASHA: ["PLM Engineer"]}
        for user, name in ((ME, "Mia Engineer"), (ASHA, "Asha Rao")):
            self.add("User", name=user, full_name=name, enabled=1)

    def table(self, doctype):
        return self.tables.setdefault(doctype, {})

    def add_elsewhere(self, doctype, **values):
        """Store a record in another request. Undoing this request keeps it."""
        row = self.add(doctype, **values)
        for tables in self.savepoints.values():
            tables.setdefault(doctype, {})[row.name] = copy.deepcopy(row)

    def stored(self):
        """A copy of every record, to compare with later."""
        return copy.deepcopy({doctype: rows for doctype, rows in self.tables.items() if rows})

    def add(self, doctype, **values):
        """Store a record without any rule."""
        table = self.table(doctype)
        name = values.pop("name", None) or f"{doctype}-{len(table) + 1}"
        table[name] = Row(doctype=doctype, name=name, **values)
        return table[name]

    def names(self, doctype):
        return list(self.table(doctype))

    def _throw(self, message, exc=ValidationError, **kwargs):
        self.messages.append(message)
        raise exc(message)

    def _require_roles(self, *roles):
        if not set(roles) & set(self.roles.get(self.frappe.session.user, [])):
            self._throw("Not permitted", self.frappe.PermissionError)

    def _json_list(self, value, kind):
        if not isinstance(value, list) or not all(isinstance(entry, kind) for entry in value):
            self._throw("Expected a JSON list")
        return value

    def _whitelist(self, methods=None):
        def keep(method):
            if method.__module__ == "chatnext_plm.cad.api.connector":
                self.http[method.__name__] = methods
            return method
        return keep

    def _has_permission(self, doctype, ptype="read", doc=None, user=None):
        if doctype == "PLM CAD Check-in":
            return doc.owner == (user or self.frappe.session.user)
        names = {doc.name, doc.document}
        return not names & self.hidden and (ptype == "read" or not names & self.read_only)

    def _get_doc(self, doctype, name=None, for_update=False):
        if isinstance(doctype, dict):
            return Record(self, doctype)
        if for_update:
            self.locked.append((doctype, name))
        return Record(self, copy.deepcopy(self.table(doctype)[name]))

    def _new_revision(self, source):
        """The next Draft of a part, with its links to Released documents."""
        old = self.table("PLM Item Revision")[source]
        if old.state != "Released":
            self._throw("A new revision can only be created from a Released revision.")
        new = Record(self, {**old, "name": None}).insert()
        new.part_number, new.revision, new.previous_revision = old.part_number, chr(ord(old.revision) + 1), source
        new.save()
        self.on_state_change(new.doctype, new.name, None, new.state)
        return new.name

    def _copy_bom(self, revision, name, bom_type):
        copied = Record(self, {**self.table("PLM BOM")[name], "bom_type": bom_type, "name": None})
        copied.item_revision = revision.name
        return copied.save().name

    def _get_all(self, doctype, filters=None, fields=None, pluck=None, order_by=None, limit=None,
                 or_filters=None):
        rows = list(self.table(doctype).values())
        found = [row for row in (reversed(rows) if "desc" in (order_by or "") else rows) if _matches(row, filters or {})
                 and (not or_filters or any(_fits(row.get(field), *rest) for field, *rest in or_filters))]
        return [row[pluck] for row in found] if pluck else [Row(row) for row in found]

    def _get_list(self, doctype, pluck=None, limit=None, limit_start=0, **kwargs):
        """Only what the user may read. Pages are cut after that, as in the database."""
        found = [row for row in self._get_all(doctype, **kwargs) if row.name not in self.hidden]
        found = found[limit_start:limit_start + limit] if limit else found
        return [row[pluck] for row in found] if pluck else found

    def _get_value(self, doctype, key, fields, as_dict=False, for_update=False):
        filters = key if isinstance(key, dict) else {"name": key}
        if for_update:
            self.locked.append((doctype, key))
        row = next((row for row in self.table(doctype).values() if _matches(row, filters)), None)
        if row is None or as_dict:
            return row and Row(row)
        return row.get(fields)

    def _set_value(self, doctype, name, values):
        self.table(doctype)[name].update(values)

    def upload(self, content, name="upload.sldprt", size=None):
        """A private file as the add-in uploads it. Return its address and its hash."""
        url = f"/private/files/{len(self.table('File'))}-{name}"
        self.add("File", file_url=url, file_size=size or len(content), content=content, owner=self.frappe.session.user)
        return {"file_url": url, "sha256": hashlib.sha256(content.encode()).hexdigest()}

    def _delete(self, doctype, filters):
        self.tables[doctype] = {name: row for name, row in self.table(doctype).items()
                                if not _matches(row, filters)}

    def _savepoint(self, name):
        self.savepoints[name] = copy.deepcopy(self.tables)

    def _rollback(self, save_point):
        self.tables = self.savepoints[save_point]


class ChildRow(Row):
    def __getitem__(self, field):
        raise TypeError("a child row of a document is not subscriptable")


class Record(Row):
    def __init__(self, site, values):
        super().__init__(copy.deepcopy(dict(values)))
        object.__setattr__(self, "site", site)

    def set(self, field, value):
        self[field] = value

    def as_dict(self):
        return Row(copy.deepcopy(dict(self)))

    def __deepcopy__(self, memo):
        return Row(copy.deepcopy(dict(self)))

    def insert(self, ignore_permissions=False, set_name=None):
        table = self.site.table(self.doctype)
        self.site.on_insert.get(self.doctype, lambda record: None)(self)
        if self.doctype == "PLM CAD File":
            from chatnext_plm.cad.logic import file_names
            self.file_key = file_names.key(self.file_name)
            self.setdefault("configurations", [])
        if self.doctype == "PLM Document":
            self.state, self.version, self.checked_out_by = "Draft", 0, None
        unique = UNIQUE.get(self.doctype)
        if unique and self.get(unique) and any(row[unique] == self[unique] for row in table.values()):
            self.site._throw("must be unique", UniqueValidationError)
        self.setdefault("creation", "2026-12-26 10:05:00")
        self.setdefault("owner", self.site.frappe.session.user)
        self.name = set_name or f"{self.doctype}-{len(table) + 1}"
        if self.doctype == "PLM Item Revision":
            self.part_number, self.revision, self.state = f"PN-{len(table) + 1}", "A", "Draft"
        return self._store()

    def is_new(self):
        return not self.get("name")

    def check_permission(self, ptype):
        if self.name in self.site.hidden:
            self.site._throw("Not permitted", self.site.frappe.PermissionError)

    def save(self, ignore_permissions=False):
        if self.doctype == "PLM BOM" and self.is_new():
            from chatnext_plm.logic import bom_types
            if any(row.item_revision == self.item_revision and bom_types.key(row) == bom_types.key(self)
                   for row in self.site.table("PLM BOM").values()):
                self.site._throw(f"{self.item_revision} already has a {self.bom_type} BOM")
            self.name, self.state = bom_types.bom_name(self.item_revision, self.bom_type), "Draft"
        return self._store()

    def get_content(self, encodings=None):
        return self.content.encode()

    def get_full_path(self):
        path = self.site.folder / self.name
        path.write_bytes(self.content.encode())
        return str(path)

    def check_out(self):
        if self.name in self.site.read_only:
            # As Document.check_permission does: the exception has no text.
            self.site.frappe.flags.error_message = f"You need the 'write' permission on <b>{self.name}</b>"
            raise self.site.frappe.PermissionError
        self._lifecycle(self.checked_out_by, "Already checked out")
        self.checked_out_by, self.checked_out_on = self.site.frappe.session.user, "2026-12-26 10:00:00"
        self._store()

    def undo_check_out(self):
        self._lifecycle(self.checked_out_by != self.site.frappe.session.user,
                        "Only <b>the holder</b> can cancel this check-out")
        self.checked_out_by = self.checked_out_on = None
        self._store()

    def check_in(self, file_url, comment=None):
        user = self.site.frappe.session.user
        # As in Chatnext PLM, a manager may check in for someone else.
        self._lifecycle(self.checked_out_by != user and "PLM Manager" not in self.site.roles[user],
                        "Only the holder can check in")
        content = self.site._get_value("File", {"file_url": file_url}, "content")
        self._lifecycle(content is None, "Attach a file that you uploaded or can open.")
        self.version = (self.version or 0) + 1
        self.file = file_url
        self.setdefault("versions", []).append(ChildRow(
            version=self.version, file=file_url, comment=comment, checked_in_by=user,
            checked_in_on=f"2026-12-26 11:00:{len(self.site.table('PLM Document Version')):02}", file_size_bytes=len(content),
            sha256=hashlib.sha256(content.encode()).hexdigest()))
        self.checked_out_by = self.checked_out_on = None
        self._store()
        self.site.add("PLM Document Version", parent=self.name, **self.versions[-1])
        return self.version

    def release(self):
        self.move_to("Released")

    def retire(self):
        self.move_to("Obsolete")

    def move_to(self, state):
        old, self.state = self.state, state
        self._store()
        self.site.on_state_change(self.doctype, self.name, old, self.state)

    def revise(self):
        self._lifecycle(self.state != "Released", "Only Released documents can be revised.")
        return Record(self.site, {"doctype": self.doctype, "title": self.title, "doc_type": self.doc_type,
                                  "supersedes": self.name}).insert().name

    def _lifecycle(self, wrong, message):
        if wrong:
            self.site._throw(message)

    def _store(self):
        for table in ("configurations", "documents", "versions", "lines"):
            if table in self:
                self[table] = [ChildRow(row) for row in self[table]]
        self.site.table(self.doctype)[self.name] = Row(copy.deepcopy(dict(self)))
        if self.doctype == "PLM Document" and self.site.on_document_update:
            self.site.on_document_update(self)  # as the hook of this app does
        self.site._delete("PLM Document Link", {"parent": self.name, "parenttype": self.doctype})
        for row in self.documents or []:
            self.site.add("PLM Document Link", parent=self.name, parenttype=self.doctype,
                          name=f"{self.name}|{row.document}", **row)
        for row in self.configurations or []:
            self.site.add("PLM CAD Configuration", parent=self.name, parenttype=self.doctype,
                          name=f"{self.name}|{row.configuration}", **row)
        return self


def _matches(row, filters):
    return all(_fits(row.get(field), *(wanted if isinstance(wanted, list) else ["=", wanted]))
               for field, wanted in filters.items())


def _fits(found, operator, value):
    if operator == "in":
        return found in value
    if operator == "not in":
        return found not in value
    if operator == "like":
        return value.strip("%").lower() in (found or "").lower()
    if operator == "is":
        return bool(found) == (value == "set")
    compare = {"=": found == value, "!=": found != value}
    return compare[operator] if operator in compare else found >= value if operator == ">=" else found < value


def open_site(monkeypatch, *names):
    """Import modules of this app against a new site, together with everything they import."""
    monkeypatch.setattr("tests.cad.stand_in.StandIn", Site)
    app = "chatnext_plm.cad"
    own = ["chatnext_plm.extensions", "chatnext_plm.integration.download_log", "chatnext_plm.integration.cad_files"]
    own += [f"{app}.{name}" for name in (
        "refusal", "integration.checkout", "integration.part_access", "integration.registration", "integration.status",
        "integration.checkin_request", "integration.part_properties", "integration.links",
        "integration.bom", "integration.release", "integration.history", "integration.structure", "integration.search",
        "integration.part_links", "integration.revise", "integration.copies", "integration.uploads",
        "integration.follow", "integration.checkin", "integration.checkin_queue", "integration.plan", "api.connector", "sign_in")]
    site, *modules = load(monkeypatch, *own)
    by_name = dict(zip(own, modules, strict=True))
    site.on_document_update = by_name[f"{app}.integration.checkout"].forget_ended
    site.on_state_change = by_name[f"{app}.integration.follow"].state_changed
    return (site, *(by_name[f"{app}.{name}"] for name in names))


@pytest.fixture
def connector(monkeypatch):
    return open_site(monkeypatch, "api.connector")
