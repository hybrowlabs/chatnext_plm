# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Definitions of the persona pages, rendered to Frappe Studio's standard-app files.

Edit the specs here, then run scripts/build_studio.py. Frappe imports the files
under studio/ on install and migrate. Nothing here imports frappe.
"""
import datetime
import hashlib
import json
import os
import re

from chatnext_plm.logic import first_change, next_step, persona, setup_steps

APP = persona.STUDIO_APP_ROUTE
API = "chatnext_plm.api."
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STAMP = "%Y-%m-%d %H:%M:%S.%f"

INK, MUTED, FAINT = "var(--ink-gray-8)", "var(--ink-gray-6)", "var(--ink-gray-5)"


def _go(path, field=None):
    """Script opening a desk route, optionally for the record of the tapped card."""
    target = "'/desk/%s'" % path
    if field:
        target = "'/desk/%s/' + encodeURIComponent(dataItem.%s)" % (path, field)
    return "window.location.assign(%s)" % target


# In place of a desk list name: open the record on the shared part or change page.
PART, CHANGE = "part", "change"


def _open_part(field):
    return "window.location.assign('/%s/part/' + encodeURIComponent(dataItem.%s))" % (APP, field)


OPEN_RELEASE = ("window.location.assign('/%s/release/' + encodeURIComponent(dataItem.name))"
                % APP)


def _open_review(field):
    return "window.location.assign('/%s/review/' + encodeURIComponent(dataItem.%s))" % (APP, field)


def _page_url(path, value):
    return "window.location.assign('/%s/%s/' + encodeURIComponent(%s))" % (APP, path, value)


def _new(label, doctype):
    return (label, _go("%s/new" % doctype))


def _listing(source, title, items, key, heading, meta, empty, open_doctype=None,
             open_field="name", buttons=(), extra=None):
    """A list of cards. buttons are (label, variant, script, visibility) per card.

    Without an empty message, the whole section is hidden while it has no rows.
    """
    buttons = list(buttons)
    if open_doctype:
        if open_doctype == PART:
            script = _open_part(open_field)
        elif open_doctype == CHANGE:
            script = _page_url("change", "dataItem." + open_field)
        else:
            script = _go(open_doctype, open_field)
        buttons.append(("Open", "ghost", script, None))
    return dict(source=source, title=title, items=items, key=key, heading=heading, meta=meta,
                empty=empty, buttons=buttons, extra=extra)


def _table(source, title, items, columns, empty, opens=None):
    """Rows under one header. columns are (label, width, cells); the first names the row.

    A cell is (kind, value, argument, visibility): text (argument: its indent), strong (the
    same, but what to read first; the first cell of a row always is), lines (text that keeps its
    line breaks), link (argument: script) or badge (argument: theme). opens is the script a
    click on the row runs; such a row holds no link cell of its own.
    A caller may add picked, the condition under which a row is drawn as selected.
    """
    return dict(source=source, title=title, items=items, key="name", columns=columns, empty=empty,
                opens=opens)


def _cell(kind, value, argument=None, condition=None):
    return (kind, value, argument, condition)


def _track(width, cells):
    """A column's grid track. In a narrow window wide text gives way before the name does."""
    floor = 8 if cells[0][0] == "badge" else 4  # a badge stays on one line
    fixed = re.fullmatch(r"(\d+)rem", width)
    if not fixed or int(fixed[1]) <= floor + 1:
        return width
    return "minmax(%drem, %s)" % (floor, width)


def _stretch_track(width):
    """The track of the column that takes the free room: 8rem at least, or its own width if less."""
    fixed = re.fullmatch(r"(\d+)rem", width)
    return "minmax(%drem, 1fr)" % (min(int(fixed[1]), 8) if fixed else 8)


def _row_opens(spec):
    """A table whose one link is the row's name opens from anywhere on the row instead."""
    columns = spec["columns"]
    links = [cell for _, _, cells in columns for cell in cells if cell[0] == "link"]
    if spec.get("opens") or len(links) != 1 or links[0] not in columns[0][2] or links[0][3]:
        return spec
    _, value, script, _ = links[0]
    label, width, cells = columns[0]
    cells = [_cell("text", value) if cell == links[0] else cell for cell in cells]
    return dict(spec, columns=[(label, width, cells), *columns[1:]], opens=script)


def _has_content(cells):
    """A JS condition for "some cell shows something", or None if one always does."""
    values = []
    for _, value, _, condition in cells:
        found = [condition] if condition else re.findall(r"\{\{\s*(.*?)\s*\}\}", value)
        if not found:
            return None
        values += found
    return "[%s].some((v) => v || v === 0)" % ", ".join(values)


PRACTICE_BADGE = _cell("badge", "Practice", "amber", "dataItem.practice")
DECISION_THEME = "{{ dataItem.decision === 'Rejected' ? 'red' : 'green' }}"


def _state_theme(value):
    """The badge colour of the state that `value` reads, the same on every page."""
    return ("{{ ({ 'Released': 'green', 'Approved': 'green', 'Rejected': 'red', "
            "'Submitted': 'amber', 'In Review': 'amber', 'In Approval': 'amber' })"
            "[%s] || 'gray' }}" % value)


STATE_THEME = _state_theme("dataItem.state")


def _sync_failures():
    return _table(
        "health", "Recent sync failures", "health.data?.sync_failures",
        [("Record", "16rem", [_cell("text", "{{ dataItem.object_type }} {{ dataItem.source }}")]),
         ("What went wrong", "minmax(0, 24rem)", [_cell("text", "{{ dataItem.message }}")]),
         ("Last tried", "10rem", [_cell("text", "{{ dataItem.tried }}")]),
         ("Action", "5rem", [_cell("link", "Retry", RETRY)])],
        "No failed syncs")


def _as_item(row):
    """The row template with ListRows' names: it calls the current row `item`."""
    return json.loads(re.sub(r"\bdataItem\b", "item", json.dumps(row)))


def _engineer_tables():
    state = ("State", "7rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)])
    drafts = _table(
        "work", "Continue", "work.data?.drafts",
        [("Part", "16rem", [_cell("link", "{{ dataItem.part_number }} {{ dataItem.title }}",
                                  _open_part("name"))]),
         ("Rev", "3rem", [_cell("text", "{{ dataItem.revision }}")]),
         state,
         ("Waiting on", "14rem", [
             _cell("text", "{{ dataItem.waiting_on }}",
                   condition="dataItem.waiting_on !== '%s'" % next_step.RAISE),
             _cell("link", next_step.RAISE, _page_url("new-change", "dataItem.name"),
                   "dataItem.waiting_on === '%s'" % next_step.RAISE)])],
        "You have no drafts")
    rejected = _table(
        "work", "Sent back to you", "work.data?.ecos?.filter((e) => e.state === 'Rejected')",
        [("Change", "16rem", [
            _cell("link", "{{ dataItem.title }}", _page_url("change", "dataItem.name")),
            _cell("text", "{{ dataItem.rejection }}", condition="dataItem.rejection")]),
         state],
        "Nothing was sent back")
    changes = _table(
        "work", "My change orders", "work.data?.ecos?.filter((e) => e.state !== 'Rejected')",
        [("Change", "16rem", [_cell("link", "{{ dataItem.title }}",
                                    _page_url("change", "dataItem.name"))]),
         state],
        "You have no other open change orders")
    held = _table(
        "work", "Checked out by you", "work.data?.checked_out",
        [("Document", "16rem", [_cell("link", "{{ dataItem.title }}",
                                      _page_url("document", "dataItem.name"))]),
         ("Version", "5rem", [_cell("text", "{{ dataItem.version }}")])],
        "You hold no documents")
    return [drafts, changes, held], [rejected]


def _request_table():
    return _table(
        "requests", "Change requests", "requests.data",
        [("Request", "18rem", [_cell("link", "{{ dataItem.name }} {{ dataItem.title }}",
                                     _page_url("request", "dataItem.name"))]),
         ("State", "7rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)]),
         ("Severity", "6rem", [_cell("text", "{{ dataItem.severity }}")]),
         ("Raised by", "8rem", [_cell("text", "{{ dataItem.raised_by }}")]),
         ("Change order", "9rem", [_cell("text", "{{ dataItem.linked_eco }}")])],
        "No change request to show")


def _document_table():
    return _table(
        "documents", "", "documents.data",
        [("Document", "18rem", [_cell("text", "{{ dataItem.name }} {{ dataItem.title }}")]),
         ("Version", "5rem", [_cell("text", "{{ dataItem.version }}")]),
         ("State", "7rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)]),
         ("Checked out by", "8rem", [_cell("text", "{{ dataItem.held_by }}")]),
         # shares the spare width with the name; where the actions do not fit, the row grows
         ("", "minmax(7rem, 1fr)", [
             _cell("link", "Download", "window.open(dataItem.file, '_blank')", "dataItem.file"),
             _cell("link", "Open", _page_url("document", "dataItem.name"), "dataItem.can_open"),
             _cell("link", "Open in desk", _go("plm-document", "name"),
                   "dataItem.can_edit_on_desk")])],
        "No document to show")


def _card(title, source, value, missing="0"):
    """``missing`` is the JS expression to show when the loaded data has no value."""
    return dict(title=title, source=source, value=value, missing=missing)


def _confirm(title, message, label, run):
    """Script asking in a frappe-ui dialog before ``run``, a JS expression giving a promise.

    ``title`` and ``message`` are JS expressions. The dialog shows a refusal itself. The page
    needs ``dialog`` from its script, see ``_page_script``.
    """
    return ("dialog.confirm({title: %s, message: %s, confirmLabel: %s, onConfirm: () => %s})"
            % (title, message, label, run))


def _refresh(reload):
    """The end of an action's script: read the page's data and the menu's counts again."""
    return "".join("; %s.reload()" % name for name in tuple(reload) + ("counts",))


def _call(method, args, done, reload):
    """Script calling an API, then confirming and refreshing the page's data."""
    refresh = _refresh(reload)
    return ("call('%s%s', %s).then(() => { toast.success('%s')%s })"
            ".catch((e) => toast.error(e.messages?.[0] || 'That did not work. Try again.'))"
            % (API, method, args, done, refresh))


QUEUE = ("waiting", "oldest", "queue")
LIST_ERROR = "Could not load this list"
LISTS_ERROR = "Could not load these lists"
# Studio applies mobileStyles below this width.
PHONE_WIDTH = 576
CLOSE = "; picked.value = ''; comment.value = ''"


def _decide(decision, done, reload, eco="dataItem.name", close=CLOSE):
    script = _call("approver.decide",
                   "{eco: %s, decision: '%s', comment: comment.value}" % (eco, decision),
                   done, reload)
    return script.replace("toast.success('%s')" % done, "toast.success('%s')%s" % (done, close))


def _reject(script):
    return "if (!comment.value.trim()) { toast.error('Add a comment to reject') } else { %s }" % script


def _reject_or_ask(script):
    """On a phone the side column's comment box is far below the button: ask in a dialog."""
    return ("if (!comment.value.trim() && window.innerWidth < %d) { asking.value = true } "
            "else { %s }" % (PHONE_WIDTH, _reject(script)))


def _approval_queue(reload):
    """The caller's pending approvals, decided without leaving the page."""
    reject = _reject(_decide("Rejected", "Rejected", reload))
    opened = "picked === dataItem.name"
    toggle = ("picked.value = picked.value === dataItem.name ? '' : dataItem.name; "
              "comment.value = ''")
    return _listing(
        "queue", "Waiting for your decision", "queue.data", "name", "{{ dataItem.title }}",
        "{{ dataItem.eco_type }} · {{ dataItem.priority }} priority · "
        "{{ dataItem.days_waiting }} days waiting",
        "Nothing is waiting for your decision",
        buttons=[("Review", "subtle", toggle, None),
                 ("All details", "ghost", _open_review("name"), None)],
        extra=("review", opened, reject, _decide("Approved", "Approved", reload)))


def _decided():
    table = _table(
        "decided", "Your past decisions", "decided.data",
        [("Change", "16rem", [_cell("link", "{{ dataItem.eco }} {{ dataItem.title }}",
                                    _open_review("eco"))]),
         ("Decision", "7rem", [_cell("badge", "{{ dataItem.decision }}", DECISION_THEME)]),
         ("When", "7rem", [_cell("text", "{{ dataItem.decided }}")]),
         ("Your comment", "16rem", [_cell("text", "{{ dataItem.comment || 'None' }}")])],
        "You have not decided a change yet")
    return dict(table, key="row")


def _variables_for_queue():
    return [("picked", "String", ""), ("comment", "String", "")]


#: The lines whose choice differs from what is saved; ``choices`` maps a line to its choice.
DECIDED_LINES = "impact.data?.items?.filter((i) => %s[i.row] && %s[i.row] !== i.disposition)"
# The choices are dropped once the page shows what was saved, so an old one is never sent again.
SAVE_DECISIONS = _call(
    "planner.save_dispositions",
    "{eco: route.params.name, decisions: %s.map((i) => ({row: i.row, disposition: choices.value[i.row]}))}"
    % (DECIDED_LINES % (("choices.value",) * 2)),
    "Stock decision saved", ("impact",)).replace(
        "impact.reload()", "impact.reload().then(() => { choices.value = {} })")


def _planner_tables():
    changes = _table(
        "planner", "Changes hitting stock or production"
        "{{ planner.data?.changes_total > planner.data?.changes?.length ? ', the first ' "
        "+ planner.data.changes.length + ' of ' + planner.data.changes_total : '' }}",
        "planner.data?.changes",
        [("Change", "14rem", [_cell("link", "{{ dataItem.eco }} {{ dataItem.title }}",
                                    _page_url("impact", "dataItem.eco"))]),
         ("Part", "8rem", [_cell("text", "{{ dataItem.item_code }}")]),
         ("Work orders", "6rem", [_cell("text", "{{ dataItem.open_work_orders }}")]),
         ("On hand", "6rem", [_cell("text", "{{ dataItem.on_hand }} {{ dataItem.uom }}")]),
         ("Decision", "7rem", [_cell("badge", "{{ dataItem.disposition || 'Not decided' }}",
                                     "{{ dataItem.disposition ? 'gray' : 'amber' }}")])],
        "No pending change affects stock or production")
    return [dict(changes, key="row")]


# The one part of the supplier's list that the shared part page is about.
SHARED_PART = "parts.data?.find((p) => p.name === route.params.name)"
ACKNOWLEDGE = _call("supplier.acknowledge", "{share: %s.share}" % SHARED_PART, "Confirmed",
                    ("parts",))
DOC_DATA = ("stale", "waiting", "documents", "outdated", "unlinked")


def _release_lock(reload):
    """Script releasing a check-out after a confirmation. ``reload`` names this page's data."""
    return _confirm(
        "'Release lock'", "'Release the check-out held by ' + dataItem.holder + '?'",
        "'Release lock'",
        "call('%sdoccontrol.force_release_lock', {document: dataItem.name})"
        ".then(() => { toast.success('Check-out released')%s })"
        % (API, _refresh(reload)))


OPEN_SHARE = "window.location.assign('/%s/share')" % APP
OPEN_FIRST_DOCUMENT = ("window.location.assign('/%s/document-release/' + "
                       "encodeURIComponent(documents.data[0].name))" % APP)
OPEN_DOCUMENT_RELEASE = ("window.location.assign('/%s/document-release/' + "
                         "encodeURIComponent(dataItem.name))" % APP)
RELEASE_DOCUMENT = _confirm(
    "'Release document'", "'Release ' + subject.data.title + '?'", "'Release'",
    "call('%sdoccontrol.release', {document: route.params.name})"
    ".then(() => window.location.assign('/%s/doccontrol'))" % (API, APP))
NO_FILE_WARNING = (" + (%s ? '' : ' The supplier gets no file yet: this revision has no released "
                   "document that suppliers may see.')")
LINK_DOCUMENT = (
    "if (!item_revision.value) { toast.error('Choose a part') } else { %s }" % _confirm(
        "'Link document'", "'Link ' + subject.data.title + ' to ' + item_revision.value + '?'",
        "'Link'",
        "call('%sdoccontrol.link_document', "
        "{document: route.params.name, item_revision: item_revision.value})"
        ".then(() => { toast.success('Linked'); item_revision.value = ''; subject.reload() })"
        % API))
SHARE_CURRENT = _confirm(
    "'Share revision'",
    "'Share ' + dataItem.part_number + ' rev ' + dataItem.current + ' with ' + dataItem.supplier + "
    "' (' + dataItem.user + ')?'" + NO_FILE_WARNING % "dataItem.has_file", "'Share'",
    "call('%sdoccontrol.share', {item_revision: dataItem.current_revision, user: dataItem.user})"
    ".then(() => { toast.success('Shared')%s })"
    % (API, _refresh(DOC_DATA)))
SHARE_PART = (
    "if (!item_revision.value || !supplier.value) "
    "{ toast.error('Choose a part and a supplier') } else { %s }" % _confirm(
        "'Share this revision'", "'Share this revision with ' + supplier.value + '?'"
        + NO_FILE_WARNING % ("(preview.data?.item_revision !== item_revision.value"  # not loaded yet
                             " || preview.data.has_file)"), "'Share'",
        "call('%sdoccontrol.share', "
        "{item_revision: item_revision.value, user: supplier.value, notes: notes.value})"
        ".then(() => { toast.success('Shared'); supplier.value = ''; notes.value = ''; "
        "preview.reload() })" % API))
RETRY = _call("admin.retry_sync",
              "{doctype: dataItem.source_doctype, name: dataItem.source}", "Retry started",
              ("health",))
# What waits on the page a menu item opens, as text; empty when nothing does.
COUNT = ("{{ counts.data?.[dataItem.key] > 99 ? '99+' : "
         "String(counts.data?.[dataItem.key] || '') }}")
UNREAD = COUNT.replace("[dataItem.key]", "notifications")
OPEN_NOTIFICATIONS = "window.location.assign('/%s/notifications')" % APP
PARTS_ITEM = "nav.data?.find((i) => i.key === 'plm-item-revision')"
TO_CONFIRM = "parts.data?.find((p) => p.to_confirm)"
# The built-in labels hide what is outside a line of 1.15, which cuts off "g" and "y" (#764).
WHOLE_LETTERS = "[&_.truncate]:!leading-snug"

SIGN_OUT = "call('logout').then(() => window.location.assign('/login'))"

OPEN_FIRST_READY = ("window.location.assign('/%s/release/' + "
                    "encodeURIComponent(today.data.ready[0].name))" % APP)


def _manager_tables():
    ready = _table(
        "today", "Ready to release", "today.data?.ready",
        [("Change", "18rem", [_cell("link", "{{ dataItem.name }} {{ dataItem.title }}",
                                    _page_url("release", "dataItem.name"))]),
         ("State", "7rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)]),
         ("Approvals", "6rem", [_cell("text", "{{ dataItem.approved }} of {{ dataItem.approvals }}")]),
         ("Effective", "7rem", [_cell("text", "{{ dataItem.effective }}")])],
        "No change is waiting for release")
    in_review = _table(
        "today", "Submitted for review, no change order", "today.data?.in_review",
        [("Part or BOM", "20rem", [_cell("link", "{{ dataItem.name }} · {{ dataItem.title }}",
                                         _open_part("part"))]),
         ("State", "7rem", [_cell("badge", "In Review", _state_theme("'In Review'"))]),
         ("By", "9rem", [_cell("text", "{{ dataItem.by }}")])],
        "Nothing is waiting without a change order")
    requests = _table(
        "today", "Change requests waiting", "today.data?.change_requests",
        [("Request", "18rem", [_cell("link", "{{ dataItem.title }}",
                                     _page_url("request", "dataItem.name"))]),
         ("Next", "12rem", [_cell("text", "{{ dataItem.next }}")]),
         ("Severity", "6rem", [_cell("text", "{{ dataItem.severity }}")]),
         ("By", "9rem", [_cell("text", "{{ dataItem.by }}")])],
        "No change request is waiting")
    stuck = _table(
        "stuck", "Waiting too long", "stuck.data",
        [("Change", "18rem", [_cell("link", "{{ dataItem.title }}",
                                    _page_url("change", "dataItem.name"))]),
         ("State", "7rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)]),
         ("Days", "4rem", [_cell("text", "{{ dataItem.days_waiting }}")]),
         ("Waiting on", "12rem", [_cell("text", "{{ dataItem.waiting_on }}")])],
        "No change order is stuck")
    return [ready, in_review, requests, stuck]


# Per persona key: resources {name: (method, params)}, quick actions
# (label, script, optional visibility; the first is the solid one), number cards and card lists.
def _supplier_table():
    """Every part shared with the supplier, the ones still to confirm first."""
    return _table(
        "parts", "Your parts", "parts.data?.slice().sort((a, b) => b.to_confirm - a.to_confirm)",
        [("Part", "16rem", [_cell("link", "{{ dataItem.part_number }} {{ dataItem.title }}",
                                  _page_url("shared-part", "dataItem.name"))]),
         ("Rev", "9rem",
          [_cell("text", "{{ dataItem.revision }}{{ dataItem.previous_revision "
                         "? ', replaces ' + dataItem.previous_revision : '' }}")]),
         ("State", "8rem",
          [_cell("badge", "{{ dataItem.acknowledged ? 'Confirmed' : "
                          "dataItem.to_confirm ? 'Confirm' : 'No file yet' }}",
                 "{{ dataItem.acknowledged ? 'green' : dataItem.to_confirm ? 'amber' : 'gray' }}")]),
         ("Shared", "8rem", [_cell("text", "{{ dataItem.shared_on }}")])],
        "Nothing is shared with you yet")


def _doccontrol_tables():
    to_release = _table(
        "documents", "To release{{ waiting.data?.value > documents.data?.length ? ', the first ' "
        "+ documents.data.length + ' of ' + waiting.data.value : '' }}", "documents.data",
        [("Document", "18rem", [_cell("link", "{{ dataItem.title }}, version {{ dataItem.version }}",
                                      OPEN_DOCUMENT_RELEASE)]),
         ("Part", "12rem", [_cell("text", "{{ dataItem.part }}")]),
         ("State", "6rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)]),
         ("Checked in by", "10rem", [_cell("text", "{{ dataItem.checked_in_by }}")])],
        "No draft is ready to release")
    outdated = _table(
        "outdated", "Suppliers holding an older revision", "outdated.data",
        [("Part", "16rem", [_cell("link", "{{ dataItem.part_number }} · {{ dataItem.title }}",
                                  _open_part("current_revision"))]),
         ("Supplier", "14rem", [_cell("text", "{{ dataItem.supplier }}")]),
         ("Has", "8rem", [_cell("text", "rev {{ dataItem.has }}")]),
         ("Action", "11rem", [_cell("link", "Share rev {{ dataItem.current }}",
                                    SHARE_CURRENT)])],
        "Every supplier has the current revision")
    unlinked = _table(
        "unlinked", "Not linked to a part", "unlinked.data",
        [("Document", "16rem", [_cell("link", "{{ dataItem.title }}",
                                      OPEN_DOCUMENT_RELEASE)]),
         ("Type", "8rem", [_cell("text", "{{ dataItem.doc_type }}")]),
         ("State", "8rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)])],
        "Every current document is linked to a part")
    return [to_release, dict(outdated, key="row"), unlinked]


def _quality_tables():
    changes = _table(
        "summary", "Open quality changes", "summary.data?.open_ecos",
        [("Change", "16rem", [_cell("link", "{{ dataItem.title }}",
                                    _page_url("change", "dataItem.name"))]),
         ("Type", "8rem", [_cell("text", "{{ dataItem.eco_type }}")]),
         ("State", "8rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)])],
        "No quality change is open")
    documents = _table(
        "summary", "Released documents", "summary.data?.released_documents",
        [("Type", "16rem", [_cell("text", "{{ dataItem.doc_type }}")]),
         ("Released", "8rem", [_cell("text", "{{ dataItem.n }}")])],
        "No document is released yet")
    return [changes, dict(documents, key="doc_type")]


def _viewer_table():
    return _table(
        "parts", "Released parts", "parts.data",
        [("Part", "16rem", [_cell("link", "{{ dataItem.part_number }} {{ dataItem.title }}",
                                  _open_part("name"))]),
         ("Rev", "5rem", [_cell("text", "{{ dataItem.revision }}")]),
         ("State", "8rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)]),
         ("Unit", "5rem", [_cell("text", "{{ dataItem.stock_uom }}")]),
         ("Released", "8rem",
          [_cell("text", "{{ dataItem.released }}")])],
        "No released part matches")


# setup.data is null once the setup and its checklist are closed, and for who may not run it.
SETUP_OPEN = "setup.data?.open"


def _getting_started():
    return _table(
        "setup", "Getting started", "setup.data?.checklist",
        [("To do", "minmax(0, 24rem)", [_cell("text", "{{ dataItem.label }}")]),
         ("State", "7rem", [_cell("badge", "{{ dataItem.done ? 'Done' : 'Not done' }}",
                                  "{{ dataItem.done ? 'green' : 'gray' }}")]),
         ("Action", "5rem", [_cell("link", "Open", "window.location.assign(dataItem.route)",
                                   "dataItem.route && !dataItem.done")])],
        "")


# Leads the engineer and the manager to the guided first change; the server says when there is one to try.
TRY_FIRST_CHANGE = (
    "Try a first change on sample data. {{ first.data?.mine ? 'Your turn' : 'Next step, for somebody else' }}: "
    "{{ first.data?.title }}.", "first.data",
    ("Open the guide", "window.location.assign('/%s/first-change')" % APP))


SPECS = {
    "admin": dict(
        resources={"health": ("admin.get_health", None), "setup": ("setup.get_open_setup", None)},
        notice=("Setup is not finished. {{ setup.data?.steps_left === 0 ? 'Every step is done.' : "
                "setup.data?.steps_left === 1 ? '1 setup step is left.' : "
                "setup.data?.steps_left + ' setup steps are left.' }}", SETUP_OPEN),
        actions=[("Continue setup", "window.location.assign('/%s/setup')" % APP, SETUP_OPEN),
                 ("Open sync log", "window.location.assign('/%s/sync-log')" % APP),
                 ("Try a first change", "window.location.assign('/%s/first-change')" % APP),
                 ("Dismiss setup", _confirm(
                     "'Dismiss the setup?'",
                     "'The setup and the Getting started list are hidden for every administrator. "
                     "PLM Settings can show them again.'", "'Dismiss'",
                     "call('%ssetup.close_setup', {dismiss: 1}).then(() => { %s })" % (API, _refresh(("setup",))[2:])),
                  "setup.data")],
        cards=[_card("Failed item syncs", "health", "health.data?.failed_item_syncs"),
               _card("Failed BOM syncs", "health", "health.data?.failed_bom_syncs")],
        lists=[_getting_started(), _sync_failures()]),
    "manager": dict(
        heading="Today",
        resources={"today": ("manager.get_today", None),
                   "stuck": ("manager.get_stuck_ecos", None),
                   "first": ("first_change.get_invitation", None)},
        notice=TRY_FIRST_CHANGE,
        actions=[("Check and release", OPEN_FIRST_READY, "today.data?.ready?.length"),
                 _new("New change", "plm-eco")],
        cards=[_card("Ready to release", "today", "today.data?.counts?.ready"),
               _card("Waiting too long", "today", "today.data?.counts?.stuck"),
               _card("Failed syncs", "today", "today.data?.counts?.failed_syncs")],
        lists=_manager_tables()),
    "approver": dict(
        resources={"waiting": ("approver.card_waiting_for_me", None),
                   "oldest": ("approver.card_oldest_waiting_days", None),
                   "queue": ("approver.get_queue", None)},
        variables=_variables_for_queue(),
        actions=[],
        cards=[_card("Waiting for me", "waiting", "waiting.data?.value"),
               _card("Oldest, in days", "oldest", "oldest.data?.value")],
        lists=[_approval_queue(QUEUE)]),
    "engineer": dict(
        heading="My work",
        resources={"work": ("engineer.get_workbench", None), "first": ("first_change.get_invitation", None)},
        notice=TRY_FIRST_CHANGE,
        actions=[("New part", "window.location.assign('/%s/new-part')" % APP)],
        cards=[_card("Draft revisions", "work", "work.data?.drafts?.length"),
               _card("Checked out by you", "work", "work.data?.checked_out?.length"),
               _card("Change orders open", "work", "work.data?.ecos?.length")],
        lists=_engineer_tables()[0], aside=_engineer_tables()[1]),
    "doccontrol": dict(
        resources={"stale": ("doccontrol.card_stale_checkouts", None),
                   "waiting": ("doccontrol.card_documents_to_release", None),
                   "documents": ("doccontrol.get_documents_to_release", None),
                   "outdated": ("doccontrol.get_outdated_shares", None),
                   "unlinked": ("doccontrol.get_unlinked_documents", None)},
        actions=[("Check and release", OPEN_FIRST_DOCUMENT, "documents.data?.length"),
                 _new("New document", "plm-document"),
                 ("Share a part", OPEN_SHARE)],
        cards=[_card("To release", "waiting", "waiting.data?.value"),
               _card("To re-share", "outdated", "outdated.data?.length"),
               _card("Stale check-outs", "stale", "stale.data?.value")],
        lists=_doccontrol_tables()),
    "planner": dict(
        resources={"planner": ("planner.get_planner_home", None)},
        actions=[],
        cards=[_card("Need a decision", "planner", "planner.data?.needs_decision"),
               _card("Orders on a replaced BOM", "planner", "planner.data?.on_old_bom",
                     missing="'–'"),  # this planner may not read Work Orders
               _card("Due in seven days", "planner", "planner.data?.due_this_week")],
        lists=_planner_tables()),
    "quality": dict(
        resources={"open": ("quality.card_open_quality_ecos", None),
                   "queue": ("approver.get_queue", None),
                   "summary": ("quality.get_summary", None)},
        variables=_variables_for_queue(),
        actions=[],
        cards=[_card("Open quality changes", "open", "open.data?.value")],
        lists=[_approval_queue(("open", "queue", "summary")),
               *_quality_tables()]),
    "supplier": dict(
        resources={"parts": ("supplier.get_shared_parts", None)},
        actions=[("Open {{ %s?.part_number }}" % TO_CONFIRM,
                  _page_url("shared-part", TO_CONFIRM + ".name"), TO_CONFIRM)],
        cards=[],
        lists=[_supplier_table()]),
    "viewer": dict(
        resources={"parts": ("viewer.search_parts", {"text": "{{ search }}"})},
        variables=[("search", "String", "")],
        search="Search by part number or title",
        actions=[],
        cards=[],
        lists=[_viewer_table()]),
}


def _once(script, done):
    """Run a create call, ignoring further taps until it is refused; success leaves the page."""
    return ("if (!saving.value) { saving.value = '1'; %s.then(%s)"
            ".catch((e) => { saving.value = ''; "
            "toast.error(e.messages?.[0] || 'That did not work. Try again.') }) }" % (script, done))


# The server's own refusal for a missing title names the DocType, so the field says it first.
CREATE_PART = "if (!title.value.trim()) { tried.value = '1' } else { %s }" % _once(
    "call('%sengineer.save_part', {values: {part_number: part_number.value, title: title.value, "
    "stock_uom: stock_uom.value, item_group: item_group.value, description: description.value}})"
    % API,
    "(name) => { window.location.assign('/%s/part/' + encodeURIComponent(name)) }" % APP)


def _found_parts():
    return _table(
        "parts", "", "parts.data",
        [("Part", "16rem", [_cell("link", "{{ dataItem.part_number }} {{ dataItem.title }}",
                                  _open_part("name"))]),
         ("Rev", "3rem", [_cell("text", "{{ dataItem.revision }}")]),
         ("State", "7rem", [_cell("badge", "{{ dataItem.state }}", STATE_THEME)]),
         ("Unit", "4rem", [_cell("text", "{{ dataItem.stock_uom }}")]),
         ("Released", "7rem", [_cell("text", "{{ dataItem.released || 'Not yet' }}")])],
        "No part matches")


def _save_lines(lines, done=""):
    """Save the revision's BOM as the lines shown, changed by one edit.

    No other edit is offered until the list is read again: it would be built on the old one.
    """
    return (
        "saving.value = '1'; "
        "call('%sengineer.save_bom', {item_revision: route.params.name, lines: %s, "
        "modified: bom.data?.modified || ''})"
        ".then(() => bom.reload()).then(() => { %sreturn true })"
        ".catch((e) => { toast.error(e.messages?.[0] || 'That did not work. Try again.') })"
        ".finally(() => { saving.value = '' })"
        % (API, lines, done))


# A component may sit on two lines (two positions), but not by an unnoticed second tap on Add.
ADD_LINE = (
    "picking.value = false; const add = () => { %s }; if (bom.data?.lines?.some((l) => l.component === dataItem.name "
    "&& l.component_type === dataItem.component_type)) { %s } else { add() }"
    % (_save_lines(
        "[...(bom.data?.lines || []), {component_type: dataItem.component_type, "
        "component: dataItem.name, qty: Number(add_qty.value), uom: dataItem.stock_uom}]"),
       _confirm("'Add a second line?'", "dataItem.name + ' is already on this BOM.'",
                "'Add line'", "Promise.resolve().then(add)")))
REMOVE_LINE = _save_lines(
    "bom.data.lines.filter((l) => l.bom_line_id !== dataItem.bom_line_id)")
SET_QUANTITY = _save_lines(
    "bom.data.lines.map((l) => l.bom_line_id === line_id.value "
    "? {...l, qty: Number(line_qty.value)} : l)", "line_id.value = ''; ")
EDITABLE = "bom.fetched && (!bom.data?.state || bom.data.state === 'Draft')"
IDLE_EDITABLE = EDITABLE + " && !saving"


def _bom_lines():
    spec = _table(
        "bom", "Components", "bom.data?.lines",
        [("Component", "16rem", [_cell(
            "text", "{{ dataItem.component }}{{ dataItem.title ? ' · ' + dataItem.title : '' }}")]),
         ("Qty", "3rem", [_cell("text", "{{ dataItem.qty }}")]),
         ("Unit", "3rem", [_cell("text", "{{ dataItem.uom }}")]),
         ("Scrap %", "4rem", [_cell("text", "{{ dataItem.scrap_percent || 0 }}")]),
         ("{{ bom.data?.previous_revision ? 'Compared with ' + bom.data.previous_revision : '' }}",
          "7rem", [_cell("badge", "{{ dataItem.compared }}",
                         "{{ ({ Added: 'green', Same: 'gray' })[dataItem.compared] || 'amber' }}",
                         "dataItem.compared")]),
         ("", "minmax(5rem, 11rem)", [
             _cell("link", "Edit qty",
                   "line_id.value = dataItem.bom_line_id; "
                   "line_qty.value = String(dataItem.qty)", IDLE_EDITABLE),
             _cell("link", "Remove", REMOVE_LINE, IDLE_EDITABLE)])],
        "No component yet")
    return dict(spec, key="bom_line_id", named=True)


def _bom_levels():
    name = ("{{ dataItem.component }}{{ dataItem.title ? ' · ' + dataItem.title : '' }}"
            "{{ dataItem.is_phantom ? ' (phantom)' : '' }}")
    return dict(_table(
        "levels", "", "levels.data?.rows",
        [("Component", "16rem", [_cell("text", name, "{{ Math.min(dataItem.level - 1, 5) * 20 + 'px' }}")]),
         ("Level", "3rem", [_cell("text", "{{ dataItem.level }}")]),
         ("Total qty", "5rem", [_cell("text", "{{ dataItem.qty }}")]),
         ("Unit", "4rem", [_cell("text", "{{ dataItem.uom }}")])],
        ""), key="key", refusable=True)


def _components():
    return _table(
        "components", "Matches", "components.data",
        [("Component", "16rem", [_cell(
            "text", "{{ dataItem.name }}{{ dataItem.title ? ' · ' + dataItem.title : '' }}")]),
         ("State", "7rem", [_cell("text", "{{ dataItem.state || 'ERPNext item' }}")]),
         ("Unit", "4rem", [_cell("text", "{{ dataItem.stock_uom }}")]),
         ("", "4rem", [_cell("link", "Add", ADD_LINE, "!saving")])],
        "Nothing matches")


def _document_call(method):
    return ("call('%sengineer.%s', {name: route.params.name}).then(() => { document.reload(); counts.reload() })"
            ".catch((e) => toast.error(e.messages?.[0] || 'That did not work. Try again.'))"
            % (API, method))


ADD_DOCUMENT = _once(
    "call('%sengineer.add_document', {item_revision: route.params.name, title: title.value, "
    "doc_type: doc_type.value, usage: usage.value})" % API,
    "(name) => { window.location.assign('/%s/document/' + encodeURIComponent(name)) }" % APP)
DOCUMENT_TYPES = ("Drawing", "CAD Model", "Specification", "Procedure", "Other")


FAILED = "toast.error(e.messages?.[0] || 'That did not work. Try again.')"
# Nothing brings a revision back from these.
APPLY_PART_ACTION = (
    "call('%sengineer.apply_part_action', {name: route.params.name, action: dataItem.action})"
    ".then(() => part.reload()).then(() => bom.reload())" % API)  # its note depends on the part's state
APPLY_BOM_ACTION = (
    "call('%sengineer.apply_bom_action', {name: bom.data.name, action: '%%s'})"
    ".then(() => bom.reload())" % API)
# The assemblies that the desk form names too, see plm_item_revision.js.
PART_ACTION = (
    "if (['Cancel', 'Obsolete'].includes(dataItem.action)) { "
    "const users = dataItem.action !== 'Obsolete' ? [] : (part.data?.where_used || [])"
    ".filter((row) => row.level === 1 && row.state === 'Released').map((row) => row.parent); "
    "%s } else { %s.catch((e) => %s) }"
    % (_confirm("dataItem.action + ' this revision?'",
                "'This cannot be undone.' + (users.length ? ' These released assemblies still use it: ' "
                "+ users.slice(0, 5).join(', ') + (users.length > 5 ? ' and ' + (users.length - 5) + ' more' : '') "
                "+ '. Release new BOMs without it for them.' : '')",
                "dataItem.action", APPLY_PART_ACTION), APPLY_PART_ACTION, FAILED))
RELEASE_BOM = _confirm("'Release this BOM?'", "'Its lines cannot be edited after this.'", "'Release'",
                       APPLY_BOM_ACTION % "Release")
NEW_REVISION = (
    "call('chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision.new_revision', "
    "{source: route.params.name})"
    ".then((name) => { window.location.assign('/%s/part/' + encodeURIComponent(name)) })"
    ".catch((e) => %s)" % (APP, FAILED))
COPY_BOM = (
    "call('chatnext_plm.chatnext_plm.doctype.plm_bom.plm_bom.copy_previous', "
    "{item_revision: route.params.name}).then(() => bom.reload()).catch((e) => %s)" % FAILED)


def _raise_change(submit):
    return ("if (!title.value.trim() || !eco_type.value || !reason.value.trim()) "
            "{ toast.error('Give a title, a change type and a reason') } else { "
            "call('%sengineer.create_change', {item_revision: route.params.name, "
            "title: title.value, eco_type: eco_type.value, reason: reason.value, "
            "effective_date: effective_date.value || null, submit: %d})"
            ".then((eco) => %s)"
            ".catch((e) => toast.error(e.messages?.[0] || 'That did not work. Try again.')) }"
            % (API, submit, _page_url("change", "eco")))


SUBMIT_CHANGE = _call("engineer.submit_change", "{eco: route.params.name}", "Sent for approval",
                      ("change",))


# The part page: one tab per section, shared by every role that may read parts.
RELEASE = _confirm(
    "'Release change'",
    "'Release ' + route.params.name + '? ' + (preview.data.early_for ? 'It takes effect on ' + "
    "new Date(preview.data.early_for).toLocaleDateString('en-GB', "
    "{day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'}) + "
    "'. Releasing now applies it today. ' : '') + 'This goes to ERPNext.'",
    "'Release'",
    "call('frappe.model.workflow.apply_workflow', "
    "{doc: {doctype: 'PLM ECO', name: route.params.name}, action: 'Release'})"
    ".then(() => { toast.success('Released'); preview.reload(); counts.reload() })")
ASK_PLANNERS = _call("manager.ask_planners", "{eco: route.params.name}",
                     "The planner has been asked", ("preview",))
CHECK_NAME = ("{{ dataItem.check === 'approvals' ? 'Approvals complete' : "
              "dataItem.check === 'impact' ? 'Impact analysed' : 'Stock decision' }}")
REASSIGN = _call("manager.reassign_approver",
                 "{eco: dataItem.eco, approval_row: dataItem.row, user: dataItem.user}",
                 "Approver changed", ("stuck", "pending"))
RETRY_RELEASE = ("call('chatnext_plm.sync_jobs.retry_sync', "
                 "{doctype: dataItem.doctype, name: dataItem.name})"
                 ".then(() => { toast.success('Retry started'); sync.reload(); counts.reload() })"
                 ".catch((e) => toast.error(e.messages?.[0] || 'That did not work. Try again.'))")


def _move_request(action):
    """Script taking one workflow action on the request the page shows, after a confirmation."""
    return _confirm(
        "'%s'" % action, "'%s this change request?'" % action, "'%s'" % action,
        "call('frappe.model.workflow.apply_workflow', "
        "{doc: {doctype: 'PLM ECR', name: route.params.name}, action: '%s'})"
        ".then(() => { toast.success('Done'); request.reload() })" % action)


REJECT_REQUEST = (
    "if (!reason.value.trim()) { toast.error('Give a reason for the rejection') } else { "
    "call('chatnext_plm.chatnext_plm.doctype.plm_ecr.plm_ecr.reject', "
    "{name: route.params.name, reason: reason.value})"
    ".then(() => { toast.success('Rejected'); reason.value = ''; request.reload() })"
    ".catch((e) => toast.error(e.messages?.[0] || 'That did not work. Try again.')) }")


def _can(action):
    return "request.data?.actions?.includes('%s')" % action


def _recent_syncs():
    return _table(
        "recent", "Last successful syncs", "recent.data",
        [("Record", "14rem", [_cell("text", "{{ dataItem.object_type }} {{ dataItem.source }}")]),
         ("In ERPNext", "14rem", [_cell("text", "{{ dataItem.target_doctype }} {{ dataItem.target }}")]),
         ("When", "9rem", [_cell("text", "{{ dataItem.when }}")])],
        "Nothing has been sent to ERPNext yet")


#: How far back the schedule goes, as (label, days); 0 is no limit. The first is the default.
SCHEDULE_PERIODS = (("Open, and done in the last 90 days", "90"),
                    ("Open, and done in the last year", "365"),
                    ("All except cancelled", "0"))


# The PLM manager's further screens: heading, resources, variables and lists.
MANAGER_SCREENS = {
    "stuck": dict(
        heading="Stuck",
        resources={"stuck": ("manager.get_stuck_ecos", None),
                   "pending": ("manager.get_pending_approvals", None)},
        variables=[("picked", "String", "")],
        lists=[_listing("stuck", "Waiting too long", "stuck.data", "name", "{{ dataItem.title }}",
                        "{{ dataItem.state }} · {{ dataItem.days_waiting }} days",
                        "No change order is stuck", "plm-eco"),
               _listing("pending", "Pending approvals", "pending.data", "row",
                        "{{ dataItem.title }}",
                        "{{ dataItem.role }} · waiting on {{ dataItem.waiting_on }} · "
                        "{{ dataItem.days_waiting }} days",
                        "No approval is overdue",
                        buttons=[("Give to someone else", "subtle",
                                  "picked.value = picked.value === dataItem.row ? '' : dataItem.row",
                                  None)],
                        extra=("reassign",))]),
    "schedule": dict(
        heading="Schedule",
        resources={"schedule": ("manager.get_schedule", {"days": "{{ days }}"})},
        lists=[],
        variables=[("view", "String", "Table"), ("days", "String", SCHEDULE_PERIODS[0][1])],
        schedule=True),
    "sync": dict(
        heading="ERPNext sync",
        resources={"sync": ("manager.get_release_sync", None),
                   "recent": ("manager.get_recent_syncs", None)},
        lists=[_listing("sync", "Failed syncs", "sync.data", "name", "{{ dataItem.name }}",
                        "{{ dataItem.sync_error }}", None,
                        buttons=[("Retry", "solid", RETRY_RELEASE, None)]),
               _recent_syncs()]),
}
PARTS_CRUMB = ("'Parts'", "'/parts'")
# Approvers and quality managers share the review page; each goes back to their own home.
REVIEW_CRUMB = ("'To review'", "nav.data?.some((i) => i.key === 'quality') && "
                "!nav.data.some((i) => i.key === 'approver') ? '/quality' : '/approver'")


def _part_crumb(label):
    """The crumb leading to the revision a page is about."""
    return (label, "'/part/' + route.params.name")


# The setup page: the step someone opened here, else the one the server remembers.
# An address can name a step that does not exist; then the saved one shows.
AT_STEP = "(at || %s.find((s) => s === route.query.step) || setup.data?.step)" % (
    "[%s]" % ", ".join("'%s'" % key for key, _ in setup_steps.STEPS))
# A profile picked here, else the one the site already follows.
CHOSEN = "(chosen || setup.data?.profiles.find((p) => p.applied)?.key)"


def _to_step(key=None):
    """Script showing a setup step, by default the one of the row, and remembering it for the next visit."""
    step = "'%s'" % key if key else "dataItem.key"
    # The address can name an earlier step, and a reload would go back to that one.
    return ("at.value = %s; window.history.replaceState(window.history.state, '', "
            "window.location.pathname + '?step=' + at.value); "
            "call('%ssetup.save_step', {step: at.value}).catch((e) => %s)" % (step, API, FAILED))


APPLY_PROFILE = (
    "const key = chosen.value || setup.data?.profiles.find((p) => p.applied)?.key; "
    "const numbers = typed.value ? series.value.trim() : null; "
    "if (numbers === '') { toast.error('Enter a part number series') } "
    "else if (!key && !numbers) { toast.error('Choose a setup, or skip this step') } "
    "else if (!saving.value) { saving.value = '1'; "
    "call('%sprofiles.apply_profile', "
    "{profile: key || null, part_number_series: numbers})"
    ".then((r) => { saving.value = ''; "
    "toast.success((r.created.length ? 'Added ' + r.created.join(', ') : 'Saved') + "
    "(chosen.value && r.kept.length ? '. Kept as it was: ' + r.kept.join(', ') : '')); "
    "chosen.value = ''; typed.value = false; series.value = ''; setup.reload(); next.reload(); "
    # Its warnings depend on the change types.
    "invite.reload(); %s })"
    ".catch((e) => { saving.value = ''; %s }) }"
    % (API, _to_step(setup_steps.DATA), FAILED))
# Setup actions that take a while: saving names the one that is running, and a second click does nothing.
SAVED = "saving.value = ''; setup.reload(); sources.reload()"
NOT_SAVED = ".catch((e) => { saving.value = ''; %s })" % FAILED
ADOPT = "chatnext_plm.integration.adoption_run."
SEE_ITEMS = (
    "if (!saving.value) { saving.value = 'adopt'; call('%spreview').then((plan) => { saving.value = ''; "
    "const why = plan.reasons.map((r) => r.reason + ': ' + r.count).join('. '); "
    "const skipped = plan.skipped ? ' Skipped: ' + plan.skipped + '. ' + why + '.' : ''; "
    "if (!plan.revisions && !plan.boms) { "
    "dialog.confirm({title: 'Nothing to bring in', message: 'PLM has no Item to add.' + skipped, "
    "confirmLabel: 'OK', onConfirm: () => {}}) } "
    "else dialog.confirm({title: 'Create parts from the ERPNext Items?', "
    "message: 'Parts to add: ' + plan.revisions + '. BOMs to add: ' + plan.boms + "
    "'. This runs in the background.' + skipped, "
    "confirmLabel: 'Create parts', onConfirm: () => call('%sstart')"
    ".then(() => { toast.success('Started in the background'); sources.reload() }) }) })%s }"
    % (ADOPT, ADOPT, NOT_SAVED))
LOAD_SAMPLES = (
    "dialog.confirm({title: 'Load sample data?', message: "
    "(sources.data?.own_parts ? 'This site already has ' + sources.data.own_parts + ' of your own parts. ' : '') + "
    "'It adds sample parts, BOMs, documents and changes. Released samples also go to ERPNext. "
    "You can remove them later.', confirmLabel: 'Load samples', "
    "onConfirm: () => { saving.value = 'load'; return call('%ssamples.load_sample_data').then((made) => { "
    "toast.success(Object.values(made).some(Boolean) ? 'Sample data loaded' : 'All sample data is already there'); "
    "%s }).catch((e) => { saving.value = ''; throw e }) }})" % (API, SAVED))
REMOVE_SAMPLES = (
    "if (!saving.value) { saving.value = 'remove'; call('%ssamples.preview_removal').then((plan) => { "
    "saving.value = ''; const kept = plan.kept.slice(0, 3).map((k) => k.name + ': ' + k.reason).join('. '); "
    "const stays = plan.kept.length ? ' Records that stay: ' + plan.kept.length + '. ' + kept + "
    "(plan.kept.length > 3 ? ', and more.' : '.') : ''; "
    "const gone = Object.values(plan.removed).reduce((a, b) => a + b, 0); "
    "if (!gone) { dialog.confirm({title: 'Nothing to remove', message: 'No sample can go now.' + stays, "
    "confirmLabel: 'OK', onConfirm: () => {}}) } "
    "else dialog.danger({title: 'Remove sample data?', "
    "message: 'Records to delete, also in ERPNext: ' + gone + '. This cannot be undone.' + stays, "
    "confirmLabel: 'Delete sample data', onConfirm: () => call('%ssamples.remove_sample_data')"
    ".then(() => { toast.success('Sample data removed'); %s }) }) })%s }"
    % (API, API, SAVED, NOT_SAVED))
# people is the JSON of the rows to invite. TAKE_PERSON moves the form into it and says whether it could.
TAKE_PERSON = (
    "const rows = JSON.parse(people.value || '[]'); const take = () => { "
    "const row = {full_name: full_name.value.trim(), email: email.value.trim().toLowerCase(), role: role.value}; "
    "const missing = !row.full_name ? 'Enter a name' : !row.email ? 'Enter an email address' : "
    "!row.role ? 'Choose what this person does' : ''; "
    "if (missing) { toast.error(missing); return false } "
    "if (rows.some((r) => r.email === row.email && r.role === row.role)) "
    "{ toast.error('This person is already in the list'); return false } "
    "rows.push({...row, key: row.email + ' ' + row.role}); people.value = JSON.stringify(rows); "
    "full_name.value = ''; email.value = ''; role.value = ''; return true }; ")
ADD_PERSON = "if (!saving.value) { %stake() }" % TAKE_PERSON
DROP_PERSON = ("people.value = JSON.stringify(JSON.parse(people.value || '[]')"
               ".filter((r) => r.key !== dataItem.key))")
INVITE_PEOPLE = (
    "if (!saving.value) { %sconst typed_in = full_name.value.trim() || email.value.trim(); "
    "if (!rows.length && !typed_in) { toast.error('Add a person, or skip this step') } "
    "else if (!typed_in || take()) { saving.value = 'invite'; "
    "call('%sinvites.invite_people', {people: JSON.stringify(rows)}).then((r) => { saving.value = ''; "
    "const left = rows.map((row, i) => ({...row, reason: r.results[i].reason, status: r.results[i].status}))"
    ".filter((row) => row.status === 'failed'); const mailed = r.results.filter((x) => x.invited).length; "
    "const done = rows.length - left.length; people.value = JSON.stringify(left); setup.reload(); "
    "if (done) toast.success((done === 1 ? '1 person is' : done + ' people are') + ' set up. ' + "
    "(mailed ? mailed + (mailed === 1 ? ' invitation' : ' invitations') + ' sent by email.' : "
    "'No email was sent.')); "
    "if (left.length) toast.error(left.length === 1 ? '1 person was not added' : "
    "left.length + ' people were not added'); else { %s } })%s } }"
    % (TAKE_PERSON, API, _to_step(setup_steps.FINISH), NOT_SAVED))
# The caller invites people, and the site cannot send them an invitation.
NO_MAIL = "invite.data?.may_invite && !invite.data.mail_ready"
FINISH_SETUP = ("call('%ssetup.close_setup').then(() => window.location.assign('/%s/admin'))"
                ".catch((e) => %s)" % (API, APP, FAILED))


PART_TABS = ("BOM", "Changes", "Documents", "Used in")
CHANGE_FILTERS = ("All", "Added", "Removed", "Changed")


def _text_column(label, width, value):
    return (label, width, [_cell("text", value)])


def _state_column(value):
    return ("State", "7rem", [_cell("badge", "{{ %s }}" % value, _state_theme(value))])


def _part_sections():
    component = ("{{ dataItem.component }}{{ dataItem.title ? ' · ' + dataItem.title : '' }}")
    lines = dict(_table(
        "bom", "Components", "bom.data?.lines",
        [_text_column("Component", "16rem", component),
         _text_column("Quantity", "7rem", "{{ dataItem.qty }} {{ dataItem.uom }}"),
         _text_column("Position", "8rem", "{{ dataItem.reference_designator }}"),
         ("", "5rem", [_cell("link", "Open", _open_part("component"),
                             "dataItem.component_type === 'PLM Item Revision'")])],
        "This revision has no BOM lines"), key="bom_line_id")
    changes = dict(_table(
        "bom", "Since the previous revision",
        "bom.data?.changes?.filter((c) => change === 'All' || c.startsWith(change))"
        ".map((c) => ({ text: c }))",
        [_text_column("Change", "16rem", "{{ dataItem.text }}")],
        "Nothing to show here"), key="text")
    documents = _table(
        "part", "Documents", "part.data?.documents",
        [_text_column("Document", "16rem", "{{ dataItem.title }}"),
         _text_column("Type", "minmax(5rem, 10rem)", "{{ dataItem.doc_type }} · {{ dataItem.usage }}"),
         _text_column("Version", "4rem", "{{ dataItem.version }}"),
         _state_column("dataItem.state"),
         ("", "minmax(7rem, 16rem)", [
             _cell("link", "Download",
                   "window.open(encodeURI(dataItem.file).replaceAll('#', '%23'))", "dataItem.file"),
             _cell("link", "Check in or out", _page_url("document", "dataItem.name"),
                   "part.data?.is_engineer")])],
        "No document is linked")
    used = dict(_table(
        "part", "Assemblies that use it", "part.data?.where_used",
        [("Assembly", "16rem", [_cell("link", "{{ dataItem.parent }} · {{ dataItem.title }}",
                                      _open_part("parent"))]),
         _text_column("Level", "8rem",
                      "{{ dataItem.level === 1 ? 'uses it directly' : 'level ' + dataItem.level }}"),
         _state_column("dataItem.state")],
        "No assembly uses this revision"), key="parent")
    return dict(zip(PART_TABS, (lines, changes, documents, used)))


def _part_history():
    """The other revisions, in the narrow column beside the part."""
    return _table(
        "part", "History", "part.data?.history",
        [("Revision", "4rem", [_cell("link", "Rev {{ dataItem.revision }}", _open_part("name"))]),
         ("Released", "6rem", [_cell("text", "{{ dataItem.released }}")]),
         _state_column("dataItem.state")],
        "No revision to show")


DATE_VIEWS = ("Table", "Gantt", "Calendar")


PHONE_COPY = "phone-copy"
# The tab bar's height, and the room each page keeps free for it.
PHONE_BAR = "56px"
# Someone with a single page, such as a supplier, has nothing to switch between.
HAS_TABS = "nav.error || (nav.fetched && nav.data?.length > 1)"
LIBRARY_PAGES = ("plm-item-revision", "plm-eco", "plm-document")


def _shown_with_any(block, buttons):
    """Show block only while one of its buttons would show."""
    conditions = [b.get("visibilityCondition") for b in buttons]
    if all(conditions):
        block["visibilityCondition"] = " || ".join("(%s)" % c for c in conditions)
    return block


class _Page:
    """Builds one block tree with stable, unique component ids."""

    def __init__(self):
        self.count = 0

    def block(self, name, props=None, styles=None, children=None, **extra):
        self.count += 1
        out = {"componentId": "%s-%d" % (name, self.count), "componentName": name}
        if name in ("div", "header"):  # plain HTML elements, not components
            out["originalElement"] = name
        if props:
            out["componentProps"] = props
        if styles:
            out["baseStyles"] = styles
        if children:
            out["children"] = children
        out.update(extra)
        return out

    def box(self, children, direction="column", gap="8px", extra=None, **styles):
        base = {"display": "flex", "flexDirection": direction, "gap": gap, "width": "100%"}
        base.update(styles)
        return self.block("div", styles=base, children=children, **(extra or {}))

    def text(self, text, size="text-base", color=INK, styles=None, **extra):
        return self.block("TextBlock", {"text": text, "fontSize": size},
                          dict({"color": color}, **(styles or {})), **extra)

    def button(self, label, variant, script, size="md", **extra):
        return self.block(
            "Button", {"label": label, "variant": variant, "size": size},
            componentEvents=self.on_click(script), **extra)

    def reject_button(self, script, label="Reject", **extra):
        button = self.button(label, "subtle", script, **extra)
        button["componentProps"]["theme"] = "red"
        return button

    def on_click(self, script):
        return {"click": {"action": "Run Script", "event": "click", "script": script}}

    def repeater(self, items, key, template, **extra):
        return self.block(
            "Repeater", {"data": "{{ %s || [] }}" % items, "dataKey": key},
            {"display": "flex", "flexDirection": "column", "flexWrap": "nowrap", "gap": "8px",
             "width": "100%"}, [template], **extra)

    def sidebar(self, current):
        """The same side bar on every page, built from Studio's Sidebar components."""
        mark = self.box(
            [self.block("Icon", {"icon": "lucide-layers"}, {"width": "16px", "height": "16px"})],
            justifyContent="center", alignItems="center", height="100%",
            backgroundColor="var(--surface-gray-10)", color="var(--ink-base)")
        header = self.block(
            "SidebarHeader",
            {"title": "Chatnext PLM", "subtitle": "{{ whoami.data?.full_name || '' }}",
             "menuItems": "{{ [{ label: 'Sign out', icon: 'lucide-log-out', onClick: () => %s }] }}"
                          % SIGN_OUT},
            componentSlots={"prefix": {"slotName": "prefix", "slotContent": [mark]}})
        heading = self.block(
            "SidebarLabel", styles={"marginTop": "12px"},
            children=[self.text("{{ dataItem.heading }}", color=FAINT)],
            visibilityCondition="dataItem.heading")
        item = self.block(
            "SidebarItem",
            {"label": "{{ dataItem.label }}", "icon": "{{ dataItem.icon }}",
             "suffix": COUNT, "active": "{{ dataItem.key === '%s' }}" % current},
            componentEvents=self.on_click("window.location.assign(dataItem.route)"))
        links = self.repeater("(nav.data || []).filter((i) => !i.tab_only)", "key",
                              self.box([heading, item], gap="2px"),
                              visibilityCondition="nav.fetched")
        links["baseStyles"]["gap"] = "2px"
        # Like the mock-up, for desk users; a viewer's home is the search already.
        search = self.block(
            "SidebarItem", {"label": "Search", "icon": "lucide-search"},
            componentEvents=self.on_click("window.location.assign(%s.route)" % PARTS_ITEM),
            visibilityCondition="%s && nav.data[0].key !== 'viewer'" % PARTS_ITEM)
        error = self.text("Could not load the menu. Reload the page to try again.", "text-sm",
                          "var(--ink-red-5)", visibilityCondition="nav.error")
        messages = self.block(
            "SidebarItem", {"label": "Notifications", "icon": "lucide-bell", "suffix": UNREAD,
                            "active": current == "notifications"},
            componentEvents=self.on_click(OPEN_NOTIFICATIONS))
        scroll = self.box([search, messages, links, error], gap="2px", flex="1 1 0", minHeight="0px",
                          overflowY="auto", overflowX="hidden", padding="4px 8px")
        sign_out = self.block("SidebarItem", {"label": "Sign out", "icon": "lucide-log-out"},
                              componentEvents=self.on_click(SIGN_OUT))
        foot = self.box([sign_out, self.block("SidebarCollapseToggle")], gap="2px",
                        marginTop="auto", padding="0px 8px 8px")
        return self.block("Sidebar", {"width": "220px"}, {"height": "100%"}, [header, scroll, foot],
                          mobileStyles={"display": "none"}, classes=[WHOLE_LETTERS])

    def tab_bar(self, current):
        """On phones the menu is a row of tabs, icon over label, fixed to the bottom."""
        icon = self.block("Icon", {"icon": "{{ dataItem.icon }}"},
                          {"width": "20px", "height": "20px"})
        label = self.text("{{ dataItem.label }}", "text-xs",
                          "{{ dataItem.key === '%s' || dataItem.covers?.includes('%s') "
                          "? 'var(--ink-gray-9)' : 'var(--ink-gray-5)' }}" % (current, current),
                          styles={"whiteSpace": "nowrap"})
        tab = self.button("{{ dataItem.label }}", "ghost", "window.location.assign(dataItem.route)")
        # Button wraps its children in a span of its own, which does not centre them.
        badge = self.text(COUNT, "text-xs", "var(--ink-base)", styles={
            "position": "absolute", "top": "-6px", "left": "8px", "minWidth": "16px",
            "padding": "0px 4px", "borderRadius": "99px", "textAlign": "center",
            "backgroundColor": "var(--surface-gray-10)"},
            visibilityCondition="counts.data?.[dataItem.key]")
        marked = self.box([icon, badge], position="relative", width="20px")
        # That span also cuts off what sticks out, so the box leaves room for a 99+ badge.
        tab["children"] = [self.box([marked, label], gap="4px", alignItems="center",
                                    minWidth="64px", padding="6px 4px 0px")]
        tab["baseStyles"] = {"display": "flex", "flexDirection": "column", "height": "auto",
                             "gap": "4px", "padding": "0px 0px 6px", "flex": "1 0 auto",
                             "alignItems": "center"}
        tabs = self.repeater("(nav.data || []).filter((i) => !i.no_tab)", "key", tab)
        tabs["baseStyles"].update(flexDirection="row", gap="0px", overflowX="auto",
                                  overflowY="hidden")
        return self.box(
            [tabs], extra={
                "visibilityCondition": HAS_TABS,
                "mobileStyles": {"display": "flex", "position": "fixed", "bottom": "0px",
                                 "left": "0px", "zIndex": 10, "height": PHONE_BAR,
                                 "boxSizing": "border-box"}},
            display="none", borderStyle="solid", borderWidth="1px 0px 0px 0px",
            borderColor="var(--outline-gray-1)", backgroundColor="var(--surface-base)")

    def phone_only(self, block, display="flex"):
        block.setdefault("baseStyles", {})["display"] = "none"
        block.setdefault("mobileStyles", {})["display"] = display
        return block

    def copied(self, button, **styles):
        """The same button a second time, for the phone's foot bar or menu."""
        copy = json.loads(json.dumps(button))
        copy["componentId"] = self.block("Button")["componentId"]
        copy["baseStyles"] = {**copy.get("baseStyles", {}), **styles}
        copy["blockName"] = PHONE_COPY
        return copy

    def popover(self, name, trigger, items, everywhere=False):
        for item in items:
            item.setdefault("baseStyles", {}).update(width="100%", justifyContent="flex-start")
        menu = self.box(items, gap="4px", padding="8px", width="14rem",
                        backgroundColor="var(--surface-base)", borderStyle="solid",
                        borderWidth="1px", borderColor="var(--outline-gray-2)",
                        borderRadius="8px")
        block = self.block("Popover", {"side": "bottom", "align": "end"}, componentSlots={
            "trigger": {"slotName": "trigger", "slotContent": [trigger]},
            "default": {"slotName": "default", "slotContent": [menu]}})
        box = self.box([block], width="auto", extra={"blockName": name})
        return box if everywhere else self.phone_only(box)

    def library_row(self, current):
        """On phones, switches between the lists behind the Library tab."""
        tab = self.button("{{ dataItem.label }}", "ghost",
                          "window.location.assign(dataItem.route)")
        tab["componentProps"]["variant"] = (
            "{{ dataItem.key === '%s' ? 'subtle' : 'ghost' }}" % current)
        tabs = self.repeater("nav.data?.find((i) => i.key === 'library')?.lists", "key", tab)
        tabs["baseStyles"].update(flexDirection="row", gap="4px", overflowX="auto")
        # An engineer has no Library tab, and an empty Repeater would say "No data".
        return self.phone_only(self.box([tabs], extra={
            "blockName": "library",
            "visibilityCondition": "nav.data?.some((i) => i.key === 'library')"}))

    def account_menu(self):
        """On phones the side bar is off: the user's initials hold its head and its foot."""
        initials = ("{{ (whoami.data?.full_name || '').split(' ').map((w) => w[0]).join('')"
                    ".slice(0, 2).toUpperCase() }}")
        trigger = self.block("Button", {"label": initials, "variant": "subtle",
                                        # Without a name the button would be blank.
                                        "icon": "{{ whoami.data?.full_name ? '' : 'lucide-user' }}",
                                        "ariaLabel": "Account"}, {"borderRadius": "999px"})
        return self.popover("account", trigger,
                            [self.button("{{ 'Notifications' + (counts.data?.notifications "
                                         "? ' (' + (%s) + ')' : '') }}" % UNREAD[3:-3],
                                         "ghost", OPEN_NOTIFICATIONS),
                             self.button("Sign out", "ghost", SIGN_OUT)])

    def more_menu(self, actions, everywhere=False):
        """The header actions that are not the main one; on phones unless everywhere."""
        trigger = self.block("Button", {"icon": "lucide-ellipsis", "variant": "ghost",
                                        "label": "More actions"})
        menu = self.popover("more", trigger, actions, everywhere)
        return _shown_with_any(menu, actions)

    def foot_bar(self, actions):
        bar = self.box(
            [self.copied(a, flex="1 1 0") for a in actions], direction="row",
            extra={"blockName": "foot"}, position="sticky", bottom="0px", marginTop="auto",
            flexShrink=0, padding="8px 12px", zIndex=5, backgroundColor="var(--surface-base)",
            borderStyle="solid", borderWidth="1px 0px 0px 0px", borderColor="var(--outline-gray-1)")
        return _shown_with_any(self.phone_only(bar), actions)

    def review(self, opened, reject, approve):
        def line(field, color=INK):
            return self.text("{{ dataItem.%s }}" % field, color=color,
                             styles={"whiteSpace": "pre-line"},
                             visibilityCondition="dataItem.%s" % field)

        return self.box([line("reason"), line("terms"), line("changes", MUTED), line("impact_summary", MUTED),
                         *self.decision(reject, approve)], extra={"visibilityCondition": opened})

    def decision(self, reject, approve):
        comment = self.block(
            "Textarea", {"placeholder": "Comment (needed to reject)",
                         "modelValue": {"$type": "variable", "name": "comment"}}, {"width": "100%"})
        buttons = self.box([self.button("Approve", "solid", approve),
                            self.reject_button(reject)],
                           direction="row", flexWrap="wrap")
        return [comment, buttons]

    def review_actions(self):
        mine = {"visibilityCondition": "review.data?.can_decide"}
        return [self.reject_button(_reject_or_ask(self.review_decision("Rejected")), **mine),
                self.button("Approve", "solid", self.review_decision("Approved"), **mine)]

    def review_decision(self, value):
        close = "; comment.value = ''; asking.value = false"
        return _decide(value, value, ("review",), "route.params.name", close)

    def reject_dialog(self):
        comment = self.block(
            "Textarea", {"label": "Reason (required)",
                         "modelValue": {"$type": "variable", "name": "comment"}}, {"width": "100%"})
        buttons = self.box(
            [self.button("Keep reviewing", "subtle", "asking.value = false"),
             self.reject_button(_reject(self.review_decision("Rejected")), "Reject change")],
            direction="row", justifyContent="flex-end", flexWrap="wrap")
        return self.block(
            "Dialog", {"modelValue": {"$type": "variable", "name": "asking"},
                       "title": "Reject {{ route.params.name }}"},
            children=[self.box([self.text("The engineer sees your reason", "text-sm", MUTED),
                                comment, buttons], gap="16px")])

    def review_body(self):
        def fact(text, condition, size="text-sm", color=MUTED):
            return self.text(text, size, color, styles={"whiteSpace": "pre-line"},
                             visibilityCondition=condition)

        def badge(field, theme, label=None):
            return self.block("Badge", {"label": label or "{{ review.data?.eco?.%s }}" % field,
                                        "theme": theme, "variant": "subtle", "size": "lg"},
                              visibilityCondition="review.data?.eco?.%s" % field)

        def labelled(label, value):
            return self.box([self.text(label, "text-sm", FAINT), self.text(value, "text-base", INK)],
                            gap="2px", width="auto")

        failed = self.load_error(
            "review", "Could not load this change. It may not exist, or you may not see it.")
        head = self.box([
            self.box([
                self.text("{{ review.data?.eco?.title }}", "text-xl", styles={"fontWeight": "600"}),
                badge("state", _state_theme("review.data?.eco?.state")),
                badge("priority", "{{ review.data?.eco?.priority === 'High' ? 'red' : 'gray' }}",
                      "{{ review.data?.eco?.priority }} priority"),
                self.sample_badge("review.data?.eco"),
            ], direction="row", flexWrap="wrap", alignItems="center"),
            self.box([
                labelled("Type", "{{ review.data?.eco?.eco_type }}"),
                labelled("Raised by", "{{ review.data?.eco?.raised_by }}"),
                labelled("Effective", "{{ review.data?.eco?.effective || 'On release' }}"),
                labelled("Affected items", "{{ review.data?.items?.length }}"),
            ], direction="row", flexWrap="wrap", gap="12px 32px"),
            fact("{{ review.data?.eco?.reason }}", "review.data?.eco?.reason", "text-base", INK),
            fact("{{ review.data?.eco?.terms }}", "review.data?.eco?.terms", color=INK),
        ], gap="12px", extra={"visibilityCondition": "review.data"})
        items = self.listing(_table(
            "review", "What changes", "review.data?.items",
            [("From → to", "14rem", [_cell(
                "text", "{{ [dataItem.item_revision_from || dataItem.bom_from, "
                        "dataItem.item_revision_to || dataItem.bom_to].filter(Boolean).join(' → ') }}")]),
             ("Change", "minmax(0, 1fr)", [_cell("text", "{{ dataItem.change_description }}",
                                        condition="dataItem.change_description"),
                                        _cell("lines", "{{ dataItem.fields }}",
                                              condition="dataItem.fields")]),
             ("Documents", "minmax(0, 1fr)", [_cell(
                 "text", "{{ dataItem.documents?.map((d) => d.title + ': ' + d.change).join(', ') }}",
                 condition="dataItem.documents?.length > 0")])],
            "No item is affected",
            opens="if (dataItem.item_revision_to) { %s }" % _open_part("item_revision_to")))
        table = _table(
            "review", "BOM changes, quantity per unit made",
            "review.data?.bom_rows?.filter((r) => show === 'All' || r.status === show)",
            [("Component", "14rem", [
                _cell("text", "{{ dataItem.component }} {{ dataItem.title }}"),
                _cell("text", "{{ dataItem.bom }}", condition="dataItem.bom")]),
             ("Before", "4rem", [_cell("text", "{{ dataItem.before }}")]),
             ("After", "4rem", [_cell("text", "{{ dataItem.after }}")]),
             ("What", "6rem", [_cell("badge", "{{ dataItem.status }}",
                                     "{{ dataItem.status === 'Same' ? 'gray' : "
                                     "dataItem.status === 'Removed' ? 'red' : "
                                     "dataItem.status === 'Added' ? 'green' : 'amber' }}")]),
             ("Also", "minmax(0, 1fr)", [_cell("text", "{{ dataItem.detail }}")])],
            "No line to show")
        lines = self.listing(dict(table, key="key"))
        lines["children"].insert(1, self.tabs("show", CHANGE_FILTERS))  # under the heading
        lines["visibilityCondition"] = "review.data?.bom_rows?.length"
        approvals = self.listing(dict(_table(
            "review", "Approvals", "review.data?.approvals",
            [("Approver", "10rem", [
                _cell("text", "{{ dataItem.user_name || dataItem.approver_role }}"),
                _cell("text", "{{ dataItem.comment }}", condition="dataItem.comment")]),
             ("Decision", "7rem", [_cell(
                 "badge", "{{ dataItem.decision }}",
                 "{{ dataItem.decision === 'Approved' ? 'green' : "
                 "dataItem.decision === 'Rejected' ? 'red' : 'amber' }}"), PRACTICE_BADGE])],
            "No approval was asked for"), padding="8px"))
        comment = self.block(
            "Textarea", {"placeholder": "Comment (needed to reject)",
                         "modelValue": {"$type": "variable", "name": "comment"}},
            {"width": "100%"}, visibilityCondition="review.data?.can_decide")
        impact = self.impact("review", "Impact at submission")
        model = self.model("review.data?.documents || []")
        practice = self.alert("Practice mode is on. Every record in this change is sample data, so the "
                              "person who raised it may approve it too.", "amber", "review.data?.practice")
        return [failed, practice, head, impact, self.split([items, model, lines], [approvals, comment]),
                self.reject_dialog()]

    def impact(self, source, title):
        """What the change touches, a row per item. Older changes only have the text."""
        rows = "%s.data?.impact?.rows" % source
        summary = "%s.data?.eco?.impact_summary" % source
        table = _table(
            source, title, rows,
            [("Item", "minmax(0, 1fr)", [_cell("strong", "{{ dataItem.title }}"),
                                         _cell("text", "{{ dataItem.about }}")]),
             *[(label, "minmax(0, 1fr)", [
                 _cell("strong", "{{ dataItem.%s.qty }}" % field, condition="dataItem.%s.qty" % field),
                 _cell("text", "{{ dataItem.%s.note }}" % field, condition="dataItem.%s.note" % field)])
               for label, field in (("In stock", "stock"), ("Work orders", "work"),
                                    ("Purchases", "purchase"), ("Sales", "sales"))]],
            "No item in stock or on order")
        text = lambda value, condition: self.text(
            value, "text-sm", MUTED, styles={"whiteSpace": "pre-line"}, visibilityCondition=condition)
        return self.box([
            self.box([self.listing(dict(table, key="item", padding="8px")),
                      text("{{ %s.data?.impact?.extra }}" % source, "%s.data?.impact?.extra" % source)],
                     extra={"visibilityCondition": "%s?.length" % rows}),
            self.box([self.text(title, "text-lg", styles={"fontWeight": "600"}),
                      text("{{ %s }}" % summary, summary)],
                     extra={"visibilityCondition": "%s && !%s?.length" % (summary, rows)}),
        ], extra={"visibilityCondition": summary})

    def alert(self, message, theme, condition, actions=()):
        """An Alert whose first sentence is the title and the rest the description.

        A description stacks the Alert, so a phone wraps the text instead of cutting it.
        """
        title, _, description = message.partition(". ")
        props = {"title": title}
        if theme:
            props["theme"] = theme
        if description:
            props["description"] = description
        slots = {"actions": {"slotName": "actions", "slotContent": list(actions)}} if actions else {}
        return self.block("Alert", props, {"width": "100%"},
                          componentSlots=slots, visibilityCondition=condition)

    def load_error(self, source, message):
        retry = self.button("Try again", "outline", "%s.reload()" % source)
        return self.alert(message, "red", "%s.error" % source, [retry])

    def setup_steps(self):
        """The numbered row that opens any step. On phones only the current step shows its name."""
        def row(shown=None, **extra):
            pills = []
            for i, (key, label) in enumerate(setup_steps.STEPS):
                here = "%s === '%s'" % (AT_STEP, key)
                done = "setup.data?.steps.find((s) => s.key === '%s')?.done" % key
                pill = self.button("", "outline", _to_step(key), size="sm")
                pill["componentProps"].update({
                    "label": "%d %s" % (i + 1, label),
                    "iconLeft": "{{ %s && !(%s) ? 'lucide-check' : '' }}" % (done, here),
                    "variant": "{{ %s && !(%s) ? 'subtle' : 'outline' }}" % (done, here)})
                pill["baseStyles"] = {
                    "borderRadius": "999px",
                    "borderColor": "{{ %s ? 'var(--ink-gray-9)' : '' }}" % here}
                if shown:  # the label stays the name that a screen reader says
                    pill["componentSlots"] = {"default": {"slotName": "default", "slotContent": [
                        self.text(shown % (i + 1, here, label))]}}
                pills.append(pill)
            return self.box(pills, direction="row", flexWrap="wrap", **extra)

        return self.box([
            row(extra={"mobileStyles": {"display": "none"}}),
            self.phone_only(row("{{ '%d' + (%s ? ' %s' : '') }}"))],
            extra={"blockName": "setup steps", "visibilityCondition": "setup.data"})

    def setup_header(self):
        names = ", ".join("%s: '%s'" % step for step in setup_steps.STEPS)
        crumbs = self.crumbs(("'Admin'", "'/admin'"),
                             ("({ %s })[%s] || 'Setup'" % (names, AT_STEP), "'/setup'"))

        def at(key):
            return {"visibilityCondition": "%s === '%s'" % (AT_STEP, key)}

        return crumbs, [
            self.button("Next: choose a setup", "solid", _to_step(setup_steps.PROFILE), **at(setup_steps.SITE)),
            self.button("Skip this step", "subtle", "if (%s === '%s') { %s } else { %s }" % (
                AT_STEP, setup_steps.PROFILE, _to_step(setup_steps.DATA), _to_step(setup_steps.FINISH)),
                visibilityCondition="['%s', '%s'].includes(%s)" % (setup_steps.PROFILE, setup_steps.PEOPLE, AT_STEP)),
            self.button("Save and continue", "solid", APPLY_PROFILE, **at(setup_steps.PROFILE)),
            self.button("Next: invite people", "solid", _to_step(setup_steps.PEOPLE), **at(setup_steps.DATA)),
            self.button("{{ %s ? 'Create users and continue' : 'Invite and continue' }}" % NO_MAIL, "solid",
                        INVITE_PEOPLE, visibilityCondition=(
                "%s === '%s' && invite.data?.may_invite" % (AT_STEP, setup_steps.PEOPLE))),
            self.button("Finish setup", "solid", FINISH_SETUP, **at(setup_steps.FINISH))]

    def setup_body(self):
        def step(key, blocks):
            return self.box(blocks, gap="24px", extra={
                "blockName": "setup " + key, "visibilityCondition": "%s === '%s'" % (AT_STEP, key)})

        loading = self.block("Spinner", styles={"width": "16px", "height": "16px", "color": FAINT},
                             visibilityCondition="setup.loading && !setup.fetched")
        return [*self.form_errors("setup", "Could not load the setup."), loading, self.setup_steps(),
                step(setup_steps.SITE, self.setup_site()), step(setup_steps.PROFILE, self.setup_profile()),
                step(setup_steps.DATA, self.setup_data()), step(setup_steps.PEOPLE, self.setup_people()),
                step(setup_steps.FINISH, self.setup_finish())]

    def setup_site(self):
        checks = dict(_table(
            "setup", "", "setup.data?.checks",
            [("Check", "24rem", [_cell("strong", "{{ dataItem.label }}"),
                                 _cell("text", "{{ dataItem.fix }}", condition="dataItem.status !== 'pass'")]),
             ("Result", "6rem", [_cell(
                 "badge", "{{ ({ pass: 'Ready', warning: 'Check', fail: 'Fix this' })[dataItem.status] }}",
                 "{{ ({ pass: 'green', warning: 'amber', fail: 'red' })[dataItem.status] }}")]),
             ("Action", "5rem", [_cell("link", "Open", "window.location.assign(dataItem.route)",
                                       "dataItem.route && dataItem.status !== 'pass'")])],
            "Nothing to check"), key="key")
        again = self.button("Check again", "subtle", "setup.reload()")
        again["componentProps"]["loading"] = "{{ setup.loading }}"
        return [self.table(checks), self.button_row(again)]

    def setup_profile(self):
        words = self.box([
            self.text("{{ dataItem.title }}", styles={"fontWeight": "500"}),
            self.text("{{ dataItem.description }}", "text-sm", MUTED)], gap="4px", flex="1 1 0", minWidth="0px")
        picked = "dataItem.key === %s" % CHOSEN
        choose = self.button("Choose", "subtle", "chosen.value = dataItem.key",
                             visibilityCondition="!(%s)" % picked)
        badge = self.block("Badge", {"label": "{{ dataItem.applied ? 'In use' : 'Chosen' }}", "theme": "green",
                                     "variant": "subtle"}, visibilityCondition=picked)
        card = self.box([words, choose, badge], direction="row", gap="12px", alignItems="center", padding="12px",
                        borderWidth="1px", borderStyle="solid", borderRadius="12px",
                        borderColor="{{ %s ? 'var(--ink-gray-9)' : 'var(--outline-gray-1)' }}" % picked)
        # A site can have change types that no profile describes.
        own = self.alert("This site already has change types. A setup adds the ones it lacks and "
                         "changes none of yours.", None,
                         "setup.data?.steps.some((s) => s.key === '%s' && s.done) && "
                         "!setup.data.profiles.some((p) => p.applied)" % setup_steps.PROFILE)
        series = self.block(
            "TextInput", {"label": "Part number series", "size": "lg",
                          "modelValue": "{{ typed ? series : setup.data?.series }}"}, {"width": "100%"},
            componentEvents={"update:modelValue": {
                "action": "Run Script", "event": "update:modelValue",
                "script": "typed.value = true; series.value = eventArgs[0]"}})
        number = self.text("The next part gets {{ next.data?.number }}", "text-sm", MUTED,
                           visibilityCondition="!next.error && next.data?.number")
        used_up = self.text("The next 100 numbers of this series are taken. Use another series.", "text-sm",
                            "var(--ink-red-5)", visibilityCondition="!next.error && next.data && !next.data.number")
        wrong = self.text("{{ next.error?.messages?.[0] || 'This series does not work.' }}", "text-sm",
                          "var(--ink-red-5)", visibilityCondition="next.error")

        def heading(text):
            return self.text(text, "text-lg", styles={"fontWeight": "600"})

        return [self.box([heading("How do you approve changes?"), own,
                          self.repeater("setup.data?.profiles", "key", card)]),
                self.box([heading("Part numbers"), series, number, used_up, wrong], maxWidth="576px")]

    def setup_data(self):
        def busy(button, name, condition=None):
            button["componentProps"]["loading"] = "{{ saving === '%s' }}" % name
            if condition:
                button["visibilityCondition"] = condition
            return button

        def source(title, notes, *buttons):
            words = self.box([self.text(title, styles={"fontWeight": "500"}), *notes],
                             gap="4px", flex="1 1 240px", minWidth="0px")
            actions = self.box(list(buttons), direction="row", flexWrap="wrap", width="auto")
            return self.box([words, actions], direction="row", gap="12px", flexWrap="wrap", alignItems="center",
                            padding="12px", borderWidth="1px", borderStyle="solid", borderRadius="12px",
                            borderColor="var(--outline-gray-1)")

        def note(text, condition=None, color=MUTED):
            return self.text(text, "text-sm", color, **({"visibilityCondition": condition} if condition else {}))

        run = "sources.data?.run"
        active = "['Queued', 'Running'].includes(%s?.status)" % run
        items = source(
            "Use the Items in ERPNext",
            [note("{{ sources.data?.items ? 'ERPNext has ' + sources.data.items + ' active Items. "
                  "You see how many become parts before anything changes.' : 'ERPNext has no active Item yet.' }}"),
             note("To choose Item Groups, use Adopt ERPNext Items in PLM Settings.", "sources.data?.items"),
             note("{{ %s ? 'Creating parts in the background: ' + Math.round(%s.progress || 0) + '% done.' : "
                  "'Latest run, parts added: ' + %s?.parts_adopted + ', BOMs added: ' + %s?.boms_adopted + '.' }}"
                  .replace("%s", active, 1).replace("%s", run), run + " && %s?.status !== 'Stopped'" % run),
             note("The latest run stopped. {{ %s?.message || '' }}" % run,
                  "%s?.status === 'Stopped'" % run, "var(--ink-red-5)")],
            self.button("Refresh", "ghost", "sources.reload(); setup.reload()", visibilityCondition=active),
            self.button("Open the run", "ghost",
                        "window.location.assign('/desk/plm-adoption-run/' + sources.data.run.name)",
                        visibilityCondition=run),
            busy(self.button("See what is added", "subtle", SEE_ITEMS), "adopt",
                 "sources.data?.items"))
        loaded = "sources.data?.sample_records"
        samples = source(
            "Load sample data",
            [note("Made-up parts, BOMs, documents and changes to try PLM on. You can remove them later."),
             note("Sample records on this site: {{ %s }}." % loaded, loaded)],
            busy(self.button("Remove samples", "ghost", REMOVE_SAMPLES), "remove", loaded),
            busy(self.button("Load samples", "subtle", LOAD_SAMPLES), "load",
                 "sources.data && !%s" % loaded))
        empty = source(
            "Start empty", [note("Engineers create the parts themselves.")],
            self.button("Start empty", "subtle", _to_step(setup_steps.PEOPLE)))
        return [self.load_error("sources", "Could not load what is on this site."),
                self.box([items, samples, empty])]

    def setup_people(self):
        may = "invite.data?.may_invite"
        rows = "JSON.parse(people || '[]')"
        warning = self.repeater("invite.data?.warnings", "kind", self.block(
            "Alert", {"title": "{{ dataItem.text.split(/\\.\\s/)[0] }}", "theme": "amber",
                      "description": "{{ dataItem.text.split(/\\.\\s/).slice(1).join('. ') }}"}, {"width": "100%"}),
            visibilityCondition="invite.data?.warnings?.length")
        ask = self.alert("Only a System Manager can invite people. Ask {{ invite.data?.ask?.join(', ') "
                         "|| 'the person who manages this site' }}.", None, "!%s" % may)
        no_mail = self.alert("No invitation is sent, because this site has no outgoing email. The users are "
                             "created, and you set their passwords in the user list.", None,
                             NO_MAIL, [self.user_list_button()])
        chosen = dict(_table(
            "people", "", rows,
            [("Person", "20rem", [_cell("strong", "{{ dataItem.full_name }}"),
                                  _cell("text", "{{ dataItem.email }}"),
                                  _cell("text", "Not added: {{ dataItem.reason }}", condition="dataItem.reason")]),
             ("Role", "12rem", [_cell("text", "{{ dataItem.role }}")]),
             ("Action", "6rem", [_cell("link", "Remove", DROP_PERSON)])],
            "Nobody added yet"), key="key")
        add = self.button("Add a person", "subtle", ADD_PERSON)
        add["componentProps"]["iconLeft"] = "lucide-plus"
        form = self.box([
            self.field("TextInput", "full_name", label="Name", size="lg"),
            self.field("TextInput", "email", label="Email", size="lg", type="email"),
            self.field("Select", "role", label="What they do", placeholder="Choose a role",
                       options="{{ (invite.data?.roles || []).map((r) => "
                               "({ label: r.label + ': ' + r.description, value: r.role })) }}"),
            self.button_row(add)],
            gap="16px", maxWidth="576px", extra={"visibilityCondition": may})
        return [self.load_error("invite", "Could not load the roles."),
                self.box([warning, ask, no_mail], extra={"visibilityCondition": "invite.fetched && invite.data"}),
                self.table(chosen), form]

    def setup_finish(self):
        steps = dict(_table(
            "setup", "", "setup.data?.steps",
            [("Step", "24rem", [_cell("strong", "{{ dataItem.label }}"), _cell("text", "{{ dataItem.note }}")]),
             ("Result", "6rem", [_cell("badge", "{{ dataItem.done ? 'Done' : 'Not done' }}",
                                       "{{ dataItem.done ? 'green' : 'gray' }}")]),
             ("Action", "5rem", [_cell("link", "Open", _to_step())])],
            "No steps"), key="key")
        passwords = self.alert("Set a password for each new user. This site has no outgoing email, so nobody gets "
                               "an invitation. New users cannot sign in without a password.", None,
                               NO_MAIL, [self.user_list_button()])
        return [passwords, self.table(steps)]

    def user_list_button(self):
        # A new tab, because this page forgets the people who are typed in but not invited yet.
        return self.button("Open the user list", "outline", "window.open('/desk/user', '_blank')")

    def form_errors(self, source="options", message="Could not load the form."):
        """Why a form's options did not load: a refusal gets a way out, a failure a retry."""
        refused = "%s.error?.exc_type === 'PermissionError'" % source
        # The role_home_page hook decides where "/" leads.
        home = self.button("Go to my home page", "outline", "window.location.assign('/')")
        failed = self.load_error(source, message)
        failed["visibilityCondition"] = "%s.error && !(%s)" % (source, refused)
        denied = self.alert("You do not have access to this page. "
                            "Ask your administrator if you need it.", "red", refused, [home])
        return [denied, failed]

    def field(self, component, variable, **props):
        props["modelValue"] = {"$type": "variable", "name": variable}
        return self.block(component, props, {"width": "100%"})

    def new_change_header(self):
        def send(label, variant, submit):
            return self.button(label, variant, _raise_change(submit),
                               visibilityCondition="options.data?.can_raise")

        return (self.crumbs(PARTS_CRUMB,
                            _part_crumb("options.data?.part?.part_number || route.params.name"),
                            ("'Raise change'", "route.path")),
                [send("Save as draft", "subtle", 0), send("Submit for approval", "solid", 1)])

    def new_change_body(self):
        head = self.text("{{ options.data?.part?.part_number }} rev "
                         "{{ options.data?.part?.revision }} · {{ options.data?.part?.title }}",
                         "text-lg", visibilityCondition="options.data")
        form = self.box([
            self.field("TextInput", "title", label="Title", size="lg"),
            self.field("Select", "eco_type", label="Change type",
                       options="{{ options.data?.types || [] }}"),
            self.field("Textarea", "reason", label="Reason",
                       placeholder="Why is this change needed?"),
            self.field("TextInput", "effective_date", label="Effective date (optional)",
                       type="date", size="lg"),
        ], gap="16px", extra={"visibilityCondition": "options.data?.can_raise"})
        untyped = self.alert("No change type exists. Ask a PLM Manager to add one.", "amber",
                             "options.data?.can_raise && !options.data.types.length")
        already = self.box([
            self.text("This revision is already on {{ options.data?.open_change }}."),
            self.button("Open that change", "solid",
                        _page_url("change", "options.data.open_change"),
                        baseStyles={"alignSelf": "flex-start"}, mobileStyles={"alignSelf": "stretch"}),
        ], extra={"visibilityCondition": "options.data?.open_change"})
        frozen = self.text(
            "Only a Draft revision can be raised for change.", color=MUTED,
            visibilityCondition="options.data && options.data.part.state !== 'Draft' "
                                "&& !options.data.open_change")
        failed = self.load_error("options",
                                 "Could not load this part. It may not exist, or you may not see it.")
        return [failed, head, already, frozen, untyped, form]

    def new_part_header(self):
        return (self.crumbs(PARTS_CRUMB, ("'New part'", "'/new-part'")),
                [self.button("Create part", "solid", CREATE_PART,
                             visibilityCondition="options.data")])

    def new_part_body(self):
        form = self.box([
            self.field("TextInput", "title", label="Title", size="lg", required=True,
                       error="{{ tried && !title.trim() ? 'Enter a title' : '' }}"),
            self.field("TextInput", "part_number",
                       label="Part number (leave empty to number it for you)", size="lg"),
            self.field("Select", "stock_uom", label="Unit",
                       options="{{ options.data?.units || [] }}"),
            self.field("Select", "item_group", label="Item group (needed before review)",
                       options="{{ options.data?.item_groups || [] }}"),
            self.field("Textarea", "description", label="Description (optional)"),
        ], gap="16px", extra={"visibilityCondition": "options.data"})
        return [*self.form_errors(), form]

    def bom_editor_body(self):
        head = self.box([
            self.text("{{ part.data?.part?.part_number }} rev {{ part.data?.part?.revision }}"
                      " · {{ part.data?.part?.title }}", "text-lg",
                      visibilityCondition="part.data?.part"),
            self.sample_badge("bom.data"),
        ], direction="row", flexWrap="wrap", alignItems="center")
        locked = self.alert(
            "This BOM is {{ bom.data?.state }}. Raise a change on a new revision to edit it.", None,
            "bom.data?.state && bom.data.state !== 'Draft' && !bom.data.left_behind")
        quantity = self.box([
            self.field("TextInput", "line_qty", label="New quantity", type="number", size="lg"),
            self.box([self.button("Save quantity", "solid", SET_QUANTITY,
                                  visibilityCondition="!saving"),
                      self.button("Cancel", "ghost", "line_id.value = ''")], direction="row"),
        ], extra={"visibilityCondition": "line_id"})
        copy = self.box(
            [self.button("Copy previous BOM", "outline", COPY_BOM)], direction="row",
            extra={"blockName": "copy-bom", "visibilityCondition":
                   "part.data?.can_raise_change && bom.fetched && !bom.data?.name "
                   "&& bom.data?.previous"})
        add = self.box(
            [self.button("Add component", "subtle", "search.value = ''; picking.value = true",
                         visibilityCondition=EDITABLE),
             self.button("Show all levels", "subtle", "all_levels.value = true",
                         visibilityCondition="bom.data?.deeper"),
             self.part_link("Compare BOM", "subtle", "compare", "bom.data?.name && bom.data.previous")],
            direction="row", flexWrap="wrap")
        removed = self.alert("Removed since rev {{ bom.data?.previous_revision }}. "
                             "{{ bom.data?.removed?.join(', ') }}", "amber", "bom.data?.removed?.length")
        return [head, locked, self.bom_left_behind(), copy, self.listing(_bom_lines()), quantity, removed, add,
                self.component_picker(), self.all_levels()]

    def all_levels(self):
        """A dialog with the BOM's whole structure, read when it is opened."""
        loading = self.block("Spinner", styles={"width": "16px", "height": "16px", "color": FAINT},
                             visibilityCondition="levels.loading || !levels.fetched")
        # The dialog's own close button scrolls away with a long list, and a phone has no Esc key.
        close = self.button("Close", "subtle", "all_levels.value = false")
        note = self.alert("Some levels are left out. {{ levels.data?.note }}", "amber", "levels.data?.note")
        return self.block(
            "Dialog", {"modelValue": {"$type": "variable", "name": "all_levels"},
                       "title": "All levels, for one unit with scrap", "size": "3xl"},
            children=[self.box([loading, note, self.listing(_bom_levels()), close], gap="12px")])

    def component_picker(self):
        """A dialog that lists components once something is typed."""
        fields = [
            self.field("TextInput", "search", placeholder="Search parts to add", size="lg"),
            self.field("TextInput", "add_qty", label="Quantity to add", type="number", size="lg")]
        results = self.box([self.listing(_components())],
                           extra={"visibilityCondition": "search.trim()"})
        return self.block(
            "Dialog", {"modelValue": {"$type": "variable", "name": "picking"},
                       "title": "Add a component", "size": "2xl"},
            children=[self.box([*fields, results], gap="12px")])

    def document_header(self):
        take = self.button("Check out", "solid", _document_call("check_out"),
                           visibilityCondition="document.data?.can_check_out")
        cancel = self.button("Cancel check-out", "subtle", _document_call("undo_check_out"),
                             visibilityCondition="document.data?.can_check_in")
        return (self.crumbs(("'Documents'", "'/documents'"),
                            ("document.data?.title || route.params.name", "route.path")),
                [cancel, take])

    def document_body(self):
        head = self.box([
            self.block("Badge", {"label": "{{ document.data?.state }}", "size": "lg",
                                 "theme": _state_theme("document.data?.state")}),
            self.sample_badge("document.data"),
            self.text("{{ document.data?.doc_type }} · version {{ document.data?.version }}",
                      "text-sm", MUTED),
        ], direction="row", alignItems="center", extra={"visibilityCondition": "document.data"})
        held = self.block("Alert", {
            "title": "Checked out by {{ document.data?.held_by }}", "theme": "amber"},
            visibilityCondition="document.data?.checked_out_by")
        # Our own component, studio/plm/components/CheckInFile.vue.
        upload = self.block("CheckInFile", {"document": "{{ route.params.name }}"},
                            {"width": "100%"}, isCustomVueComponent=True,
                            visibilityCondition="document.data?.can_check_in")
        versions = self.listing(dict(_table(
            "document", "Versions", "document.data?.versions",
            [("Version", "5rem", [_cell("text", "v{{ dataItem.version }}")]),
             ("Comment", "16rem", [_cell("text", "{{ dataItem.comment }}")]),
             ("By", "10rem", [_cell("text", "{{ dataItem.by }}")]),
             ("Date", "6rem", [_cell("text", "{{ dataItem.date }}")]),
             ("", "7rem", [_cell(
                 "link", "Download",
                 "window.open(encodeURI(dataItem.file).replaceAll('#', '%23'))", "dataItem.file")])],
            "Nothing was checked in yet"), stretch=1))  # the comment takes the spare width
        failed = self.load_error(
            "document", "Could not load this document. It may not exist, or you may not see it.")
        return [failed, head, held, upload, versions]

    def add_document_header(self):
        return (self.crumbs(PARTS_CRUMB, _part_crumb("route.params.name"),
                            ("'Add document'", "route.path")),
                [self.button("Add and upload a file", "solid", ADD_DOCUMENT)])

    def add_document_body(self):
        form = self.box([
            self.field("TextInput", "title", label="Title", size="lg"),
            self.field("Select", "doc_type", label="Type", options=list(DOCUMENT_TYPES)),
            self.field("Select", "usage", label="Use on this part",
                       options=["Primary", "Reference"]),
        ], gap="16px")
        return [form]

    def edit_part_header(self):
        return (self.crumbs(PARTS_CRUMB, _part_crumb("route.params.name"),
                            ("'Edit details'", "route.path")), [])

    def edit_part_body(self):
        # Our own component, studio/plm/components/EditPartForm.vue.
        form = self.block("EditPartForm", {"part": "{{ route.params.name }}"}, {"width": "100%"},
                          isCustomVueComponent=True)
        return [form]

    def change_header(self):
        submit = self.button("Submit for approval", "solid", SUBMIT_CHANGE,
                             visibilityCondition="change.data?.can_submit")
        # The desk form is for editing a draft; readers may have no desk access.
        desk = self.button("Open in desk", "subtle",
                           "window.location.assign('/desk/plm-eco/' + "
                           "encodeURIComponent(route.params.name))",
                           visibilityCondition="change.data?.can_submit")
        return (self.crumbs(("'Changes'", "'/changes'"), ("route.params.name", "route.path")),
                [desk, submit])

    def sample_badge(self, record):
        """Tells the made-up records of the sample data from the company's own."""
        return self.block("Badge", {"label": "Sample", "theme": "blue", "size": "lg"},
                          visibilityCondition="%s?.is_sample" % record)

    def status_steps(self, state, loaded):
        """A badge for each step on the way to release: ticked when finished, filled when current.

        Approved and Released are finished as soon as they are reached. A rejected or
        cancelled change is off that way, so it shows none.
        """
        at = ("({ Draft: 0, Submitted: 1, 'In Approval': 1, Approved: 2, Released: 3 })[%s]" % state)

        def badge(step, variant, condition, **extra):
            return self.block("Badge", {"label": step, "size": "lg", "variant": variant},
                              visibilityCondition=condition, **extra)

        def badges(i, step):
            tick = self.block("Icon", {"icon": "lucide-check"}, {"width": "12px", "height": "12px"})
            takes_time = step in ("Draft", "In Approval")
            # A badge for each look, because an empty prefix slot still takes up room.
            shown = [badge(step, "subtle", "%s >= %d" % (at, i + takes_time), componentSlots={
                "prefix": {"slotName": "prefix", "slotContent": [tick]}})]
            if takes_time:
                shown.append(badge(step, "subtle", "%s === %d" % (at, i)))
            return shown + [badge(step, "outline", "!(%s >= %d)" % (at, i))]

        steps = ("Draft", "In Approval", "Approved", "Released")
        return self.box(
            [badge for i, step in enumerate(steps) for badge in badges(i, step)],
            direction="row", flexWrap="wrap", extra={
                "blockName": "steps", "visibilityCondition":
                "%s && !['Rejected', 'Cancelled'].includes(%s)" % (loaded, state)})

    def change_body(self):
        def fact(text, condition, size="text-sm", color=MUTED):
            return self.text(text, size, color, styles={"whiteSpace": "pre-line"},
                             visibilityCondition=condition)

        failed = self.load_error(
            "change", "Could not load this change. It may not exist, or you may not see it.")
        head = self.box([
            self.box([fact("{{ change.data?.eco?.title }}", "change.data", "text-lg", INK),
                      self.sample_badge("change.data?.eco")],
                     direction="row", flexWrap="wrap", alignItems="center"),
            # The steps below show the state, but a rejected or cancelled change has none.
            fact("{{ change.data?.eco?.eco_type }}"
                 "{{ ['Rejected', 'Cancelled'].includes(change.data?.eco?.state) "
                 "? ' · ' + change.data.eco.state : '' }}", "change.data"),
            fact("Effective {{ change.data?.eco?.effective }}",
                 "change.data?.eco?.effective_date"),
        ], gap="4px")
        steps = self.status_steps("change.data?.eco?.state", "change.data")
        pending = "(change.data?.approvals || []).filter((a) => a.decision === 'Pending').length"
        waiting = self.block("Alert", {
            "title": "Waiting for approvals: {{ %s }}" % pending, "theme": "amber"},
            visibilityCondition="change.data?.eco?.state === 'In Approval' && %s" % pending)
        rejected = self.alert("Rejected. {{ change.data?.rejection }}", "red", "change.data?.rejection")
        why = self.box([
            fact("{{ change.data?.eco?.reason }}", "change.data?.eco?.reason", "text-base", INK),
        ], gap="4px")
        impact = self.impact("change", "Impact")
        items = self.listing(_table(
            "change", "What changes", "change.data?.items",
            [("Change", "16rem", [_cell(
                "text", "{{ [dataItem.item_revision_from || dataItem.bom_from, "
                "dataItem.item_revision_to || dataItem.bom_to].filter(Boolean).join(' → ') }}")]),
             ("What", "16rem", [_cell("text", "{{ dataItem.change_description }}")]),
             ("", "7rem", [_cell("link", "Open part", _open_part("item_revision_to"),
                                 "dataItem.item_revision_to")])],
            "No item is affected"))
        approvals = self.listing(_table(
            "change", "Approvals", "change.data?.approvals",
            [("Approver", "16rem", [_cell("text", "{{ dataItem.user_name || dataItem.approver_role }}")]),
             ("Decision", "11rem", [_cell(
                 "badge", "{{ dataItem.decision }}",
                 "{{ dataItem.decision === 'Approved' ? 'green' : "
                 "dataItem.decision === 'Rejected' ? 'red' : 'amber' }}"), PRACTICE_BADGE]),
             ("Comment", "16rem", [_cell("text", "{{ dataItem.comment }}")])],
            "Not submitted yet"))
        return [failed, head, steps, waiting, rejected, why, impact, items, approvals]

    def first_change_body(self):
        """Where the change is and whose turn it is. Each step is done on its own normal page."""
        switch = _call("first_change.set_practice_mode", "{on: %s}", "Practice mode is %s", ("guide",))
        may_switch = "guide.data?.can_set_up"
        ask = _confirm("'Turn on practice mode?'",
                       "'One person can then raise and approve a change, if every record in it is sample "
                       "data. It gives no roles, and changes to your own parts still need a second person.'",
                       "'Turn on'", switch % ("true", "on"))
        data = "guide.data?.loaded"
        now = "guide.data?.now"
        settings = self.button("Open PLM Settings", "outline", "window.location.assign('/desk/plm-settings')",
                               visibilityCondition=may_switch)
        start = self.button("{{ %s?.open }}" % now, "solid", "window.location.assign(guide.data.now.page)")
        steps = _table(
            "guide", "Steps", "guide.data?.steps",
            [("Step", "18rem", [_cell("strong", "{{ dataItem.number }}. {{ dataItem.title }}")]),
             ("Status", "6rem", [_cell(
                 "badge", "{{ dataItem.status }}", "{{ dataItem.status === 'Done' ? 'green' : "
                 "dataItem.status === 'Now' ? 'blue' : 'gray' }}")]),
             ("Role", "10rem", [_cell("text", "{{ dataItem.role }}")]),
             ("Who can do it", "14rem", [
                 _cell("text", "{{ dataItem.people }}", condition="dataItem.people"),
                 _cell("text", "Nobody yet", condition="dataItem.missing")])],
            "The steps show here once the sample data is loaded")
        return [
            self.load_error("guide", "Could not load the guide. Try again in a moment."),
            self.alert("Practice mode is on. One person can do every step, on sample records only. "
                       "Turn it off when you have finished.", "amber", "guide.data?.practice",
                       [self.button("Turn off", "outline", switch % ("false", "off"),
                                    visibilityCondition=may_switch)]),
            self.alert("There is no sample data yet. A PLM Administrator or System Manager can load it in "
                       "PLM Settings.", None, "guide.data && !guide.data.loaded", [settings]),
            self.alert("Someone else must approve this change. It was started while practice mode was off. To do "
                       "every step yourself, cancel the change and the new revision, then start again.",
                       "amber", "guide.data?.needs_other"),
            self.alert("Your turn: {{ %s?.title }}. {{ %s?.note || 'The button opens the page for this step. "
                       "Come back here afterwards.' }}" % (now, now), "blue", now + "?.mine", [start]),
            self.alert("Waiting for step {{ %s?.number }}: {{ %s?.title }}. {{ %s?.missing "
                       "? 'Nobody else has this role yet: ' + %s.missing "
                       ": 'It needs the role ' + %s?.role + ': ' + %s?.people }}" % ((now,) * 6),
                       None, "%s && !%s.mine" % (now, now)),
            self.alert("You have released your first change. ERPNext now has the new revision of "
                       "{{ guide.data?.part }}. {{ guide.data?.item_note || '' }}", "green", "guide.data?.finished",
                       [self.button("{{ guide.data?.open_item }}", "solid", "window.location.assign(guide.data.item)")]),
            self.alert("Are you setting up PLM alone? Practice mode lets one person do every step, on sample "
                       "records only. Turn it on before you create the revision.", None,
                       "%s && %s && !guide.data.practice && %s?.key === %d" % (
                           data, may_switch, now, first_change.REVISE),
                       [self.button("Turn on practice mode", "outline", ask)]),
            self.listing(steps),
        ]

    def request_body(self):
        def fact(text, condition, size="text-sm", color=MUTED):
            return self.text(text, size, color, styles={"whiteSpace": "pre-line"},
                             visibilityCondition=condition)

        failed = self.load_error(
            "request", "Could not load this request. It may not exist, or you may not see it.")
        head = self.box([
            fact("{{ request.data?.title }}", "request.data", "text-lg", INK),
            self.block("Badge", {"label": "{{ request.data?.state }}", "variant": "subtle",
                                 "theme": _state_theme("request.data?.state")},
                       visibilityCondition="request.data"),
            fact("{{ request.data?.severity }} severity · {{ request.data?.source_type }} · "
                 "by {{ request.data?.by }}", "request.data"),
            fact("About {{ request.data?.source_ref_doctype }} "
                 "{{ request.data?.source_ref_name }}", "request.data?.source_ref_name"),
        ], gap="4px", alignItems="flex-start")
        sections = [self.box(
            [self.text(label, "text-lg", styles={"fontWeight": "600"}),
             fact("{{ request.data?.%s }}" % field, "request.data?.%s" % field, "text-base", INK)],
            extra={"visibilityCondition": "request.data?.%s" % field})
            for label, field in (("Problem", "problem_statement"),
                                 ("Proposed solution", "proposed_solution"))]
        change = self.button("Open the change order", "outline",
                             _page_url("change", "request.data.linked_eco"),
                             baseStyles={"alignSelf": "flex-start"},
                             visibilityCondition="request.data?.linked_eco")
        reject = self.box([
            self.field("Textarea", "reason", label="Reason for rejection"),
            self.box([self.reject_button(REJECT_REQUEST)], direction="row"),
        ], extra={"visibilityCondition": _can("Reject")})
        return [failed, head, *sections, change, reject]

    def request_actions(self):
        """The header buttons of a change request; the main one is solid."""
        return [self.button(action, variant, _move_request(action),
                            visibilityCondition=_can(action))
                for action, variant in (("Return to Draft", "outline"),
                                        ("Submit for Review", "solid"), ("Approve", "solid"))]

    def shared_part_header(self):
        """Breadcrumbs back to the supplier's list, and the confirmation while it is due."""
        crumbs = self.crumbs(("'My parts'", "'/supplier'"), (
            "%s ? %s.part_number + ' rev ' + %s.revision : 'Part'" % ((SHARED_PART,) * 3),
            "'/shared-part/' + route.params.name"))
        confirm = self.button("Confirm I have rev {{ %s?.revision }}" % SHARED_PART, "solid",
                              ACKNOWLEDGE, visibilityCondition="%s?.to_confirm" % SHARED_PART)
        confirm["componentProps"]["iconLeft"] = "lucide-check"
        return crumbs, [confirm]

    def shared_part_body(self):
        """What the part is, whether it replaces another revision, its model and its files."""
        documents = SHARED_PART + "?.documents"
        return [
            self.block("Spinner", styles={"width": "16px", "height": "16px", "color": FAINT},
                       visibilityCondition="parts.loading && !parts.fetched"),
            self.load_error("parts", "Could not load this part."),
            self.empty_state("This part is not shared with you, or no longer is.",
                             "parts.fetched && !%s" % SHARED_PART),
            self.box([
                self.text("{{ %s?.title }}" % SHARED_PART, color=MUTED),
                self.alert(
                    "Rev {{ %s?.revision }} replaces rev {{ %s?.previous_revision }}. "
                    "Stop using rev {{ %s?.previous_revision }} files." % ((SHARED_PART,) * 3),
                    "amber", "%s?.previous_revision" % SHARED_PART),
                self.model("(%s || []).map((d) => "
                           "({ name: d.document, title: d.title, file: d.file_name }))" % documents,
                           preview="chatnext_plm.api.supplier.get_preview"),
                self.shared_files(documents + "?.filter((d) => d.file)"),
                self.text("There is no file for this revision yet.", color=MUTED,
                          visibilityCondition="!%s?.some((d) => d.file)" % documents),
                self.text("Confirmed on {{ %s?.confirmed_on }}. You are up to date." % SHARED_PART,
                          "text-sm", MUTED, visibilityCondition="%s?.acknowledged" % SHARED_PART),
            ], gap="16px", extra={"visibilityCondition": SHARED_PART}),
        ]

    def shared_files(self, files):
        """One row per file: what it is on the left, its download on the right."""
        icon = self.block("Icon", {"icon": "{{ /\\.pdf$/i.test(dataItem.file_name) "
                                           "? 'lucide-file-text' : 'lucide-box' }}"},
                          {"width": "20px", "height": "20px", "flexShrink": 0, "color": MUTED})
        name = self.box([self.text("{{ dataItem.title }}", styles={"fontWeight": "500"}),
                         self.text("{{ dataItem.info }}", "text-sm", MUTED,
                                   visibilityCondition="dataItem.info")],
                        gap="2px", flex="1 1 0", minWidth="0px", width="auto")
        download = self.button("Download", "subtle",
                               "window.open(encodeURI(dataItem.file).replaceAll('#', '%23'))",
                               baseStyles={"flexShrink": 0})
        download["componentProps"]["iconLeft"] = "lucide-download"
        row = self.box([icon, name, download], direction="row", gap="12px", alignItems="center",
                       padding="12px 0px", borderStyle="solid", borderWidth="0px 0px 1px 0px",
                       borderColor="var(--outline-gray-1)")
        # An empty Repeater prints "No data", so hide it when there is nothing to download.
        rows = self.repeater(files, "document", row, visibilityCondition="%s?.length" % files)
        rows["baseStyles"]["gap"] = "0px"
        return rows

    def model(self, documents, **props):
        """Our own component, studio/plm/components/CadView.vue: nothing without a CAD file."""
        return self.block("CadView", {"documents": "{{ %s }}" % documents, **props},
                          isCustomVueComponent=True)

    def tabs(self, variable, values):
        return self.block("TabButtons", {
            "options": [{"label": v, "value": v} for v in values],
            "modelValue": {"$type": "variable", "name": variable}})

    def crumbs(self, *items):
        """Breadcrumbs for the page header. items are (label, route), both JS expressions."""
        return self.block("Breadcrumbs", {"items": "{{ [%s] }}" % ", ".join(
            "{ label: %s, route: %s }" % item for item in items)})

    def part_header(self):
        """Breadcrumbs back to the parts, and the main thing to do with this revision."""
        crumbs = self.crumbs(PARTS_CRUMB, (
            "part.data?.part ? part.data.part.part_number + ' ' + part.data.part.title : ''",
            "'/part/' + route.params.name"))
        return crumbs, [
            self.button("New revision", "solid", NEW_REVISION,
                        visibilityCondition="part.data?.can_revise"),
            self.part_link("Raise change", "solid", "new-change", "part.data?.can_raise_change"),
        ]

    def part_link(self, label, variant, path, condition):
        """A button opening another screen about this revision."""
        return self.button(label, variant, _page_url(path, "route.params.name"),
                           visibilityCondition=condition)

    def button_row(self, *buttons):
        return self.box(list(buttons), direction="row", flexWrap="wrap")

    def part_moves(self):
        """The workflow actions this person may take on the revision."""
        moves = self.repeater("part.data?.actions?.map((a) => ({ action: a }))", "action",
                              self.button("{{ dataItem.action }}", "outline", PART_ACTION),
                              visibilityCondition="part.data?.actions?.length")
        moves["baseStyles"].update(flexDirection="row", flexWrap="wrap")
        return moves

    def section_actions(self, tab):
        """The buttons standing above the list of one tab of the part page."""
        engineer = "part.data?.can_raise_change"
        if tab == "BOM":
            return [self.button_row(
                self.part_link("Edit BOM", "outline", "bom",
                               "bom.data?.left_behind ? part.data?.is_engineer"
                               " && bom.data.state === 'Draft' : " + engineer),
                self.part_link("Compare BOM", "outline", "compare",
                               "part.data?.part?.previous_revision"))]
        if tab == "Documents":
            return [self.button_row(
                self.part_link("Add document", "outline", "add-document", engineer))]
        return []

    def part_body(self):
        def fact(text, condition=None, size="text-sm", color=MUTED, **styles):
            extra = {"visibilityCondition": condition} if condition else {}
            return self.text(text, size, color, styles=styles, **extra)

        no_bom = "part.fetched && part.data?.where_used === null"
        state = self.block("Badge", {"label": "{{ part.data?.part?.state }}", "size": "lg",
                                     "theme": _state_theme("part.data?.part?.state")})
        next_up = self.alert("Next step. {{ part.data?.next_step }}", "amber", "part.data?.next_step")
        # On phones the narrower column comes last, below the whole BOM.
        next_up["mobileStyles"] = {"display": "none"}
        next_on_phones = self.phone_only(self.box(
            [self.alert("Next step. {{ part.data?.next_step }}", "amber", "part.data?.next_step")],
            extra={"blockName": PHONE_COPY, "visibilityCondition": "part.data?.next_step"}))
        head = self.box([
            self.box([state, self.sample_badge("part.data?.part"),
                      fact("Rev {{ part.data?.part?.revision }} · "
                           "{{ [part.data?.part?.item_group, part.data?.part?.stock_uom]"
                           ".filter(Boolean).join(' · ') }}")],
                     direction="row", flexWrap="wrap", alignItems="center"),
            next_on_phones,
            fact("{{ part.data?.part?.description_text }}", "part.data?.part?.description_text",
                 size="text-base", color=INK, whiteSpace="pre-line"),
            self.button_row(self.part_link("Edit details", "outline", "edit-part",
                                           "part.data?.can_raise_change")),
        ], extra={"visibilityCondition": "part.data?.part"})
        failed = self.load_error(
            "part", "Could not load this part. It may not exist, or you may not see it.")
        sections = []
        for tab, spec in _part_sections().items():
            parts = [self.listing(spec)]
            if tab == "Changes":
                parts.insert(0, self.tabs("change", CHANGE_FILTERS))
            if tab in ("BOM", "Changes", "Used in"):
                hidden = fact("Your role does not include BOMs.", no_bom)
                shown = self.box(parts, extra={"visibilityCondition": "!(%s)" % no_bom})
                parts = [hidden, shown]
            parts = [*self.section_actions(tab), *parts]
            sections.append(self.box(parts, extra={"visibilityCondition": "tab === '%s'" % tab}))
        model = self.model("part.data?.documents || []")
        main = [head, model, self.tabs("tab", PART_TABS), *sections]
        own = self.alert("You created this part. Another PLM Manager has to release it.", None,
                         "part.data?.own_release")
        side = [next_up, own, self.part_moves(), self.listing(_part_history())]
        return [failed, self.bom_left_behind(), self.split(main, side)]

    def bom_left_behind(self):
        """Says that the BOM is out of step with its revision, with the way out."""
        def move(action, label, variant, script):
            return self.button(label, variant, script,
                               visibilityCondition="bom.data?.actions?.includes('%s')" % action)

        def apply(action):
            return "%s.catch((e) => %s)" % (APPLY_BOM_ACTION % action, FAILED)

        return self.alert(
            "The BOM is still {{ bom.data?.state }}. {{ part.data?.part?.state === 'Draft' "
            "? 'A PLM Manager has to return it to Draft before it can be edited.' "
            ": 'The part is ' + part.data?.part?.state + ', but its BOM has to be released separately. "
            "ERPNext gets no BOM until then.' }}",
            "amber", "bom.data?.left_behind && part.data?.part",
            [move("Submit for Review", "Submit BOM for review", "solid", apply("Submit for Review")),
             move("Release", "Release BOM", "solid", RELEASE_BOM),
             move("Return to Draft", "Return BOM to Draft", "outline", apply("Return to Draft"))])

    def compare_body(self):
        failed = self.load_error(
            "compare", "Could not load this comparison. You may not see one of the revisions.")
        head = self.text("{{ compare.data?.heading }}", "text-lg",
                         visibilityCondition="compare.data")
        missing = self.text("{{ compare.data?.missing }}", color=MUTED,
                            visibilityCondition="compare.data?.missing")
        model = self.model("compare.data?.documents || []", lines="{{ compare.data?.rows || [] }}",
                           selected="{{ line }}")
        table = _table(
            "compare", "BOM lines, quantity per unit made",
            "compare.data?.rows?.filter((r) => show === 'All' || r.status === show)",
            [("Component", "16rem", [_cell("text", "{{ dataItem.component }} "
                                                   "{{ dataItem.title }}")]),
             ("Before", "5rem", [_cell("text", "{{ dataItem.before }}")]),
             ("After", "5rem", [_cell("text", "{{ dataItem.after }}")]),
             ("What", "7rem", [_cell("badge", "{{ dataItem.status }}",
                                     "{{ dataItem.status === 'Same' ? 'gray' : "
                                     "dataItem.status === 'Removed' ? 'red' : "
                                     "dataItem.status === 'Added' ? 'green' : 'amber' }}")]),
             ("Also", "14rem", [_cell("text", "{{ dataItem.detail }}")])],
            "No line to show",
            opens="line.value = line.value === dataItem.component ? '' : dataItem.component")
        lines = self.box([self.tabs("show", CHANGE_FILTERS),
                          self.listing(dict(table, key="component",
                                            picked="line === dataItem.component"))],
                         extra={"visibilityCondition": "compare.data?.rows?.length"})
        return [failed, head, missing, model, lines]

    def release_button(self, **extra):
        """Shown until the change has left the way to release, disabled while something stops it."""
        button = self.button(
            "Release now", "solid", RELEASE,
            visibilityCondition="preview.data && !['Released', 'Rejected', 'Cancelled']"
                                ".includes(preview.data.state)", **extra)
        button["componentProps"]["disabled"] = "{{ !preview.data?.can_release }}"
        return button

    def release_actions(self):
        # On phones the button is at the foot instead, see release_body.
        return [self.ask_button(mobileStyles={"display": "none"}),
                self.release_button(mobileStyles={"display": "none"})]

    def ask_button(self, **extra):
        return self.button("Ask planner first", "subtle", ASK_PLANNERS,
                           visibilityCondition="preview.data?.can_ask_planners", **extra)

    def release_body(self):
        head = self.text("{{ preview.data?.title }} · {{ preview.data?.state }}", "text-lg",
                         visibilityCondition="preview.data")
        blockers = self.block(
            "Alert", {"title": "Cannot release yet", "theme": "red", "dismissible": False,
                      "description": "{{ preview.data?.blockers?.join(' · ') }}"},
            {"width": "100%"},
            visibilityCondition="preview.data?.blockers?.length && "
                                "preview.data?.state !== 'Released'")
        def state(field):
            return _cell("badge", "{{ dataItem.%s || '—' }}" % field, _state_theme("dataItem.%s" % field))

        def records(title, columns, empty, when):
            listed = self.listing(_table("preview", title, "preview.data?.changes",
                                         [("Item", "14rem", [_cell("text", "{{ dataItem.name }}")]),
                                          *columns], empty))
            return self.box([listed], extra={"visibilityCondition": when})

        changes = records("What will happen", [("Now", "7rem", [state("now")]),
                                               ("After release", "8rem", [state("after")])],
                          "This release changes nothing", "preview.data?.state !== 'Released'")
        happened = records(
            "What happened",
            [("Before", "7rem", [state("now")]), ("After", "7rem", [state("after")]),
             ("ERPNext", "14rem", [
                 _cell("badge", "{{ dataItem.sync_status || 'Not Synced' }}",
                       "{{ dataItem.sync_status === 'Synced' ? 'green' : "
                       "dataItem.sync_status === 'Failed' ? 'red' : 'gray' }}"),
                 _cell("text", "{{ dataItem.sync_error }}", condition="dataItem.sync_error")])],
            "No record of what this release changed", "preview.data?.state === 'Released'")
        checks = self.listing(dict(_table(
            "preview", "Checks", "preview.data?.checks",
            [("Check", "12rem", [
                _cell("text", CHECK_NAME),
                _cell("text", "{{ dataItem.asked ? 'The planner has been asked' : "
                              "'Not decided for every item' }}",
                      condition="dataItem.check === 'stock_decision' && !dataItem.ok")]),
             ("Result", "5rem", [_cell("badge", "{{ dataItem.ok ? 'OK' : 'Open' }}",
                                       "{{ dataItem.ok ? 'green' : 'amber' }}")])],
            "No checks"), key="check", lines=True, padding="8px"))
        steps = self.status_steps("preview.data?.state", "preview.data")
        # Above the tab bar, with room under the checks so the last one can be scrolled to.
        full = self.release_button()
        full["baseStyles"] = {"flex": "1 1 0"}
        ask = self.ask_button()
        ask["baseStyles"] = {"flex": "1 1 0"}
        foot = self.box(
            [ask, full], direction="row", extra={"visibilityCondition": full["visibilityCondition"],
                           "mobileStyles": {"display": "flex", "position": "fixed",
                                            "bottom": "56px", "left": "0px", "zIndex": 9}},
            display="none", width="100%", padding="8px 12px", borderStyle="solid",
            borderWidth="0px", borderTopWidth="1px", borderColor="var(--outline-gray-1)",
            backgroundColor="var(--surface-base)")
        room = self.box([], display="none", extra={"mobileStyles": {"display": "flex"}},
                        height="48px")
        pending = self.split([changes], [checks])
        pending["visibilityCondition"] = "preview.data?.state !== 'Released'"
        return [head, steps, blockers, pending, happened, room, foot]

    def document_release_body(self):
        def fact(text, condition, size="text-sm", color=MUTED):
            return self.text(text, size, color, visibilityCondition=condition)

        failed = self.load_error(
            "subject", "Could not load this document. It may not exist, or you may not see it.")
        head = self.box([
            fact("{{ subject.data?.title }}{{ subject.data?.version "
                 "? ', version ' + subject.data.version : '' }}",
                 "subject.data", "text-lg", INK),
            self.block("Badge", {"label": "{{ subject.data?.state }}", "variant": "subtle",
                                 "theme": _state_theme("subject.data?.state")}),
        ], direction="row", alignItems="center", flexWrap="wrap",
            extra={"visibilityCondition": "subject.data"})
        part = fact("{{ subject.data?.part }}", "subject.data?.part")
        link = self.box([
            self.part_picker("Link to a draft part", "No draft part matches"),
            self.box([self.button("Link", "outline", LINK_DOCUMENT)], direction="row"),
        ], maxWidth="576px", extra={"visibilityCondition": (
            "subject.data && !subject.data.part && subject.data.state !== 'Obsolete'")})
        no_file = fact("No file is checked in yet.", "subject.data && !subject.data.file")
        file = self.box([
            fact("{{ subject.data?.file_name }}", "subject.data", "text-base", INK),
            fact("{{ Math.ceil((subject.data?.size_bytes || 0) / 1024) }} KB, checked in by "
                 "{{ subject.data?.checked_in_by }}", "subject.data?.checked_in_by"),
            self.box([self.button(
                "Open file", "outline",
                "window.open(encodeURI(subject.data.file).replaceAll('#', '%23'))")],
                direction="row"),
        ], gap="4px", extra={"visibilityCondition": "subject.data?.file"})
        model = self.model("subject.data ? [{name: subject.data.document, title: subject.data.title, "
                           "file: subject.data.file}] : []")
        seen = fact("Visible to suppliers: {{ subject.data?.external_visible ? 'Yes' : 'No' }}",
                    "subject.data")
        return [failed, head, part, link, no_file, file, model, seen]

    def part_picker(self, label, nothing):
        """Chooses ``item_revision`` from ``parts``, which the server searches by ``search``."""
        # The server searches, so the picker must not filter its answer again.
        part = self.field("Combobox", "item_revision", label=label, trigger="button",
                          placeholder="Search by part number or title", filterable=False,
                          query="{{ search }}", options="{{ parts.data || [] }}",
                          emptyText=nothing)
        # Choosing a part puts its label in the search box, where it would find nothing else.
        part["componentEvents"] = {"update:query": {
            "action": "Run Script", "event": "update:query",
            "script": "search.value = parts.data?.some((p) => p.label === eventArgs[0]) "
                      "? '' : eventArgs[0]"}}
        return part

    def share_body(self):
        part = self.part_picker("Released part", "No released part matches")
        form = self.box([
            part,
            self.field("Select", "supplier", label="Supplier user",
                       options="{{ options.data?.suppliers || [] }}"),
            self.field("Textarea", "notes", label="Note (optional)"),
        ], gap="16px", maxWidth="576px", extra={"visibilityCondition": "options.data"})
        nobody = self.alert(
            "No user has the PLM Supplier role. Ask an administrator to add one.", "amber",
            "options.data && !options.data.suppliers.length")
        holders = self.text("Already shared with {{ preview.data?.shared_with?.join(', ') }}",
                            "text-sm", MUTED,
                            visibilityCondition="preview.data?.shared_with?.length")
        receive = self.listing(_listing(
            "preview", "They will receive", "preview.data?.documents", "document",
            "{{ dataItem.title }}", "Version {{ dataItem.version }} · {{ dataItem.file_name }}",
            "No document of this part goes to suppliers"))
        receive["visibilityCondition"] = "preview.data"
        return [*self.form_errors(), form, nobody, holders, receive]

    def impact_body(self):
        failed = self.load_error(
            "impact", "Could not load this change. It may be closed, or you may not see it.")
        head = self.text("{{ impact.data?.title }} · {{ impact.data?.state }}", "text-lg",
                         visibilityCondition="impact.data")
        unseen = self.text(
            "Your role cannot read Work Orders, so only stock is listed.", "text-sm", MUTED,
            visibilityCondition="impact.data && !impact.data.can_read_work_orders")
        where = _table(
            "impact", "Where it is", "impact.data?.rows",
            [("Part", "10rem", [_cell("text", "{{ dataItem.part }}")]),
             ("Where", "10rem", [_cell("text", "{{ dataItem.where }}")]),
             ("Quantity", "6rem", [_cell("text", "{{ dataItem.quantity }}")]),
             ("Detail", "8rem", [_cell("text", "{{ dataItem.detail }}")])],
            "No stock and no open work order")
        choice = self.block(
            "Select", {"label": "{{ dataItem.item_code }} rev {{ dataItem.revision }}", "size": "lg",
                       "placeholder": "Not decided", "options": list(persona.DISPOSITIONS),
                       "modelValue": "{{ choices[dataItem.row] || dataItem.disposition }}"},
            {"width": "100%"},
            componentEvents={"update:modelValue": {
                "action": "Run Script", "event": "update:modelValue",
                "script": "choices.value = {...choices.value, [dataItem.row]: eventArgs[0]}"}})
        decide = self.box([
            self.text("Stock decision", "text-lg", styles={"fontWeight": "600"}),
            self.repeater("impact.data?.items", "row", choice,
                          visibilityCondition="impact.data?.items?.length"),
            self.empty_state("No line of this change has a part",
                             "impact.fetched && !impact.error && !impact.data?.items?.length")],
            extra={"visibilityCondition": "impact.data"})
        return [failed, head, unseen,
                self.split([self.listing(dict(where, key="key"))], [decide])]

    def save_decision(self):
        """Saves the choice of every part of the change at once."""
        save = self.button("Save decision", "solid", SAVE_DECISIONS,
                           visibilityCondition="impact.data?.items?.length")
        save["componentProps"].update(
            iconLeft="lucide-check", disabled="{{ !%s?.length }}" % (DECIDED_LINES % (("choices",) * 2)))
        return save

    def work_orders_body(self):
        unseen = self.text(
            "Your role cannot read Work Orders. Ask an administrator for an ERPNext "
            "manufacturing role.", color=MUTED,
            visibilityCondition="orders.data && !orders.data.can_read_work_orders")
        heading = self.text("Still on a replaced BOM", "text-lg", styles={"fontWeight": "600"},
                            visibilityCondition="orders.data?.rows?.length")
        columns = [
            ("Work Order", "10rem", [_cell("text", "{{ dataItem.work_order }}")]),
            ("Item", "8rem", [_cell("text", "{{ dataItem.production_item }}")]),
            ("State", "7rem", [_cell("badge", "{{ dataItem.status }}", "{{ dataItem.theme }}")]),
            ("Quantity", "5rem", [_cell("text", "{{ dataItem.qty }}")]),
            ("Planned", "11rem", [_cell("text", "{{ dataItem.planned }}")])]
        return [unseen, heading, *self.date_views(
            "orders", "orders.data?.rows", columns, "/desk/work-order/", "starts_on",
            "r.name + ' starts'",
            ("No open Work Order uses a replaced BOM", "Orders to move to the new BOM show here."),
            loaded="orders.data?.can_read_work_orders")]

    def approver_choices(self):
        """Who can take the approval of the card that was opened."""
        choose = self.button("{{ dataItem.full_name }}", "outline", REASSIGN)
        return self.box([
            self.repeater("dataItem.approvers", "user", choose,
                          visibilityCondition="dataItem.approvers?.length"),
            self.text("Nobody else can approve this.", "text-sm", MUTED,
                      visibilityCondition="!dataItem.approvers?.length"),
        ], extra={"visibilityCondition": "picked === dataItem.row"})

    def card(self, spec):
        parts = [self.text(spec["heading"], "text-lg", styles={"fontWeight": "600"})]
        if spec["meta"]:
            parts.append(self.text(spec["meta"], "text-sm", MUTED))
        extra = spec["extra"]
        if spec["buttons"]:
            parts.append(self.box([
                self.button(label, variant, script,
                            **({"visibilityCondition": condition} if condition else {}))
                for label, variant, script, condition in spec["buttons"]],
                direction="row", flexWrap="wrap"))
        if extra and extra[0] == "reassign":
            parts.append(self.approver_choices())
        if extra and extra[0] == "review":
            parts.append(self.review(*extra[1:]))
        return self.box(parts, padding="12px", borderWidth="1px", borderStyle="solid",
                        borderColor="var(--outline-gray-1)", borderRadius="12px")

    def cell(self, kind, value, argument, condition):
        extra = {"visibilityCondition": condition} if condition else {}
        if kind == "badge":
            return self.block("Badge", {"label": value, "theme": argument, "variant": "subtle"},
                              **extra)
        if kind == "link":
            # A long name is cut short instead of running over the next column; an action is not.
            styles = {"baseStyles": {"maxWidth": "100%"}} if "{{" in value else {}
            return self.button(value, "ghost", argument, size="sm", **styles, **extra)
        if kind == "lock":  # takes something from somebody else, so it is red
            button = self.reject_button(argument, value, **extra)
            button["componentProps"].update(size="sm", iconLeft="lucide-lock")
            return button
        styles = {"paddingLeft": argument} if argument else {}
        if kind == "lines":
            styles["whiteSpace"] = "pre-line"
        if kind == "strong":
            return self.text(value, "text-sm", INK, styles={"fontWeight": "500", **styles}, **extra)
        return self.text(value, "text-sm", MUTED, **({"styles": styles} if styles else {}), **extra)

    def table(self, spec):
        """Studio's List. On phones each row is a card, its cells wrapped under the first."""
        spec = _row_opens(spec)
        header = self.block(
            "ListHeader",
            styles={"backgroundColor": "var(--surface-gray-2)", "borderRadius": "8px",
                    "padding": "0px 8px"},
            children=[self.block("ListHeaderCell", children=[self.text(label, "text-sm", MUTED)])
                      for label, _, _ in spec["columns"]],
            mobileStyles={"display": "none"})
        phone = {"display": "flex", "flexWrap": "wrap", "padding": "12px",
                 "rowGap": "6px", "marginBottom": "8px",
                 "borderStyle": "solid", "borderWidth": "1px", "borderRadius": "8px",
                 "borderColor": "var(--outline-gray-1)", "height": "auto"}
        if spec.get("lines"):  # a short list keeps its columns on phones, without cards
            phone = {"padding": "8px 0px"}
        # One badge explains itself, but two states side by side need their column names.
        named = spec.get("named") or sum(cells[0][0] == "badge" for _, _, cells in spec["columns"][1:]) > 1
        cells = [self.list_cell(i, *column, named=named) for i, column in enumerate(spec["columns"])]
        row = self.block(
            "ListRow", {"value": "{{ value }}"},
            {"padding": spec.get("padding", "4px 8px"), "minHeight": "40px",
             "height": "auto",  # a long name wraps, and the row grows with it
             **({"backgroundColor": "{{ %s ? 'var(--surface-blue-1)' : '' }}" % spec["picked"]}
                if spec.get("picked") else {})},
            children=cells, mobileStyles=phone)
        if spec.get("opens"):
            row["componentEvents"] = {"click": {"action": "Run Script", "event": "click",
                                                "script": spec["opens"]}}
        rows = self.block(
            "ListRows", {"items": "{{ %s || [] }}" % spec["items"], "rowKey": spec["key"]},
            componentSlots={"default": {"slotName": "default", "slotContent": [_as_item(row)]}})
        tracks = [_track(width, cells) for _, width, cells in spec["columns"]]
        stretch = spec.get("stretch", 0)
        tracks[stretch] = _stretch_track(spec["columns"][stretch][1])
        return self.block("List", {"columns": tracks, "rowHeight": 40}, {"width": "100%"},
                          [header, rows], visibilityCondition="%s?.length" % spec["items"])

    def list_cell(self, index, label, width, cells, named=False):
        if not index and cells[0][0] == "text":  # the row's name; any line under it stays muted
            cells = [("strong", *cells[0][1:]), *cells[1:]]
        parts = [self.cell(*cell) for cell in cells]
        if not index:
            for part in parts:
                if part["componentName"] == "Button":  # its padding would indent the name
                    part.setdefault("baseStyles", {})["marginLeft"] = "-8px"
                    if "{{" in part["componentProps"]["label"]:  # looks like a name that is text (#542)
                        part["baseStyles"].update(fontSize="13px", fontWeight="500")
            parts = self.box(parts, gap="2px", alignItems="flex-start", minWidth="0px")
            return self.block("ListCell", children=[parts],
                              mobileStyles={"flex": "0 0 100%", "width": "100%"})
        # The header is hidden on phones. A badge or an action explains itself there.
        if named or (cells[0][0] != "badge" and label != "Action"):
            parts.insert(0, self.text(label, "text-sm", FAINT, styles={"display": "none"},
                                      mobileStyles={"display": "block"}))
            shown = _has_content(cells)
            if shown:
                parts[0]["visibilityCondition"] = shown
        return self.block("ListCell", styles={"gap": "6px", "flexWrap": "wrap"}, children=parts)

    def date_views(self, source, items, table, route, day, event, empty, loaded=None):
        """Records as a table, a Gantt chart or a calendar, chosen with tabs.

        items gives the rows, which the Gantt chart draws from starts_on to lands_on. A
        record stands in the calendar on the field named day, under the text event gives
        for the row r. empty is the title and the text shown when there is no row; loaded
        is when that may be said, if not as soon as the source has answered.
        """
        def shown(view, blocks, **styles):
            return self.box(blocks, extra={"visibilityCondition": "%s?.length && view === '%s'"
                                           % (items, view)}, **styles)

        def opens(expression):
            return "window.location.assign('%s' + encodeURIComponent(%s))" % (route, expression)

        table = self.table(_table(source, "", items, table, "", opens=opens("item.name")))
        # The Gantt chart is our own component: frappe-ui has none.
        gantt = self.block("GanttChart", {"rows": "{{ %s || [] }}" % items, "route": route},
                           isCustomVueComponent=True)
        events = ("{{ (%s || []).filter((r) => r.%s).map((r) => ({ id: r.name, title: %s, "
                  "fromDate: r.%s, toDate: r.%s, isFullDay: true, color: r.color })) }}"
                  % (items, day, event, day, day))
        calendar = self.block(
            "Calendar",
            {"events": events, "config": {"defaultMode": "Month", "disableModes": ["Day", "Week", "Agenda"],
                                          "isEditMode": False, "enableShortcuts": False}},
            componentEvents={"click": {"action": "Run Script", "event": "click",
                                       "script": opens("eventArgs[0].calendarEvent.id")}})
        return [
            self.load_error(source, "Could not load this page. Reload it to try again."),
            self.block("Spinner", styles={"width": "16px", "height": "16px", "color": FAINT},
                       visibilityCondition="%s.loading && !%s.fetched" % (source, source)),
            self.box([self.block("Icon", {"icon": "lucide-calendar"}, {"color": MUTED}),
                      self.text(empty[0], styles={"fontWeight": "500"}),
                      self.text(empty[1], "text-sm", MUTED)],
                     alignItems="center", gap="8px", padding="64px 0px",
                     extra={"visibilityCondition": "%s && !%s?.length"
                            % (loaded or source + ".fetched", items)}),
            self.box([self.tabs("view", DATE_VIEWS)], width="auto", alignSelf="flex-start",
                     extra={"visibilityCondition": "%s?.length" % items}),
            shown("Table", [table]),
            shown("Gantt", [gantt]),
            shown("Calendar", [calendar], height="640px"),
        ]

    def changes_by_date(self, source, page, landed, empty):
        """Change orders by their dates; landed heads the last column, page opens one."""
        columns = [
            ("Change", "18rem", [_cell("text", "{{ dataItem.name }} {{ dataItem.title }}")]),
            ("State", "7rem", [_cell("badge", "{{ dataItem.state }}", "{{ dataItem.theme }}")]),
            ("Raised by", "10rem", [_cell("text", "{{ dataItem.requested_by_name }}")]),
            ("Submitted", "6rem", [_cell("text", "{{ dataItem.submitted }}")]),
            (landed, "10rem", [_cell("text", "{{ dataItem.landed }}")])]
        return self.date_views(
            source, source + ".data", columns, "/%s/%s/" % (APP, page), "lands_on", "r.title", empty)

    def listing(self, spec):
        source, items = spec["source"], spec["items"]
        if "columns" in spec:
            body = [self.table(spec)]
        else:
            body = [self.repeater(items, spec["key"], self.card(spec),
                                  visibilityCondition="%s?.length" % items)]
        heading = [self.text(spec["title"], "text-lg", styles={"fontWeight": "600"})] if spec["title"] else []
        if not spec["empty"]:
            return self.box([*heading, *body, self.list_error(source, spec.get("refusable"))], extra={
                "visibilityCondition": "%s.error || %s?.length" % (source, items)})
        return self.box([
            *heading,
            self.block("Spinner", styles={"width": "16px", "height": "16px", "color": FAINT},
                       visibilityCondition="%s.loading && !%s.fetched" % (source, source)),
            *body,
            self.empty_state(spec["empty"], "%s.fetched && !%s?.length" % (source, items)),
            self.list_error(source, spec.get("refusable")),
        ])

    def empty_state(self, message, condition):
        return self.text(message, "text-sm", MUTED, visibilityCondition=condition)

    def list_error(self, source, refusable=False):
        """Why a list did not load. A refusable one may break a rule: it gives the reason, and no retry."""
        retry, title = self.button("Try again", "outline", "%s.reload()" % source), LIST_ERROR
        if refusable:
            retry["visibilityCondition"] = "%s.error?.exc_type !== 'ValidationError'" % source
            title = "{{ %s.error?.exc_type === 'ValidationError' && %s.error.messages?.[0] || '%s' }}" % (
                source, source, LIST_ERROR)
        return self.block(
            "Alert", {"title": title,
                      "theme": "red", "dismissible": False},
            componentSlots={"actions": {"slotName": "actions", "slotContent": [retry]}},
            visibilityCondition="%s.error" % source)

    def count_strip(self, cards):
        cells = []
        for i, card in enumerate(cards):
            value = self.text("{{ %s ?? %s }}" % (card["value"], card["missing"]), "text-xl",
                              styles={"fontWeight": "600"},
                              visibilityCondition="%s.fetched" % card["source"])
            cells.append(self.box(
                [value, self.text(card["title"], "text-sm", MUTED)], direction="row",
                alignItems="center", extra={"blockName": "count", "mobileStyles": {
                    "flexDirection": "column", "alignItems": "flex-start", "gap": "2px"}},
                flex="1 1 0", minWidth="0px", padding="14px 16px", borderStyle="solid",
                borderWidth="0px", borderLeftWidth="1px" if i else "0px",
                borderColor="var(--outline-gray-1)"))
        # a box across the whole page for one number reads as something missing
        alone = {"width": "auto", "alignSelf": "flex-start"} if len(cards) == 1 else {}
        return self.box(cells, direction="row", gap="0px", borderStyle="solid",
                        borderWidth="1px", borderColor="var(--outline-gray-1)",
                        borderRadius="8px", **alone)

    def split(self, main, aside):
        """A main column with a narrower one beside it, or below it where both do not fit."""
        column = {"mobileStyles": {"flex": "0 0 auto", "width": "100%"}}
        return self.box(
            # Side by side the main column takes the spare room; wrapped, each fills its line.
            [self.box(main, gap="24px", extra=column, flex="999 1 40rem", minWidth="0px"),
             self.box(aside, gap="24px", extra=column, flex="1 1 20rem", minWidth="0px")],
            direction="row", gap="28px", alignItems="flex-start", flexWrap="wrap",
            extra={"mobileStyles": {"flexDirection": "column"}})

    def tree(self, key, heading, spec):
        actions = [self.button(label, "solid" if i == 0 else "outline", script,
                               **({"visibilityCondition": shown[0]} if shown else {}))
                   for i, (label, script, *shown) in enumerate(spec["actions"])]
        body = []
        if spec.get("notice"):
            text, shown, *ways = spec["notice"]
            body.append(self.alert(text, None, shown, [self.button(label, "outline", script) for label, script in ways]))
        if spec.get("search"):
            body.append(self.block(
                "TextInput", {"placeholder": spec["search"], "size": "lg",
                              "modelValue": {"$type": "variable", "name": "search"}},
                {"width": "100%"}))
        if spec["cards"]:
            body.append(self.count_strip(spec["cards"]))
        lists = [self.listing(item) for item in spec["lists"]]
        if spec.get("aside"):
            body.append(self.split(lists, [self.listing(item) for item in spec["aside"]]))
        else:
            body.extend(lists)
        return self.shell(key, spec.get("heading", heading), body, actions[:1],
                          menu=actions[1:])

    def shell(self, current, heading, body, actions=(), title=None, menu=()):
        """Side bar, then the page header with the page's actions above the body.

        current is the key of the menu entry to mark: a record's page marks its list.
        """
        narrow = {"mobileStyles": {"padding": "16px 12px"}}
        is_list = title is None and current in LIBRARY_PAGES
        title = title or self.text(heading, "text-xl", styles={"fontWeight": "600"})
        # On phones the main action is at the foot and the others are in a menu.
        # An action already hidden there is one the page places for phones itself.
        movable = [a for a in actions if a.get("mobileStyles", {}).get("display") != "none"]
        primary = [a for a in movable if a["componentProps"]["variant"] == "solid"
                   or a["componentProps"]["label"] == "Reject"]
        others = [a for a in movable if a not in primary]
        buttons = self.box(list(actions), direction="row", flexWrap="wrap",
                           justifyContent="flex-end", width="auto", margin="0 0 0 auto",
                           extra={"blockName": "actions", "mobileStyles": {"display": "none"}})
        more = []
        if menu:
            more = [self.more_menu(list(menu), everywhere=True)]
        elif others:
            more = [self.more_menu([self.copied(a) for a in others])]
        menus = self.box([*more, self.account_menu()],
                         direction="row", alignItems="center", width="auto",
                         extra={"mobileStyles": {"margin": "0 0 0 auto"}})
        header = [title, buttons, menus]
        if is_list:
            body = [self.library_row(current), *body]
        main = [
            self.block("header", children=header, mobileStyles={"padding": "8px 12px"}, styles={
                "display": "flex", "flexDirection": "row", "justifyContent": "space-between",
                "alignItems": "center", "gap": "8px", "width": "100%", "minHeight": "48px",
                # The column scrolls: without these the header is squeezed and its buttons
                # spill over the hint. On a phone they wrap below the title instead.
                "flexShrink": 0, "flexWrap": "wrap",
                "padding": "8px 20px", "borderStyle": "solid", "borderWidth": "0px 0px 1px 0px",
                "borderColor": "var(--outline-gray-1)"}),
            self.box(body, gap="24px", extra=dict(narrow, blockName="content"), width="100%",
                     padding="24px 20px 48px", flexShrink=0),
            *([self.foot_bar(primary)] if primary else []),
        ]
        children = [
            self.sidebar(current),
            self.tab_bar(current),
            self.box(main, gap="0px", extra={"blockName": "main"},
                     flex="1 1 0", minWidth="0px", height="100%", overflowY="auto"),
            # Keeps the last card and the foot button above the phone's tab bar, while there is one.
            self.phone_only(self.box([], extra={"blockName": "tab room",
                                                "visibilityCondition": HAS_TABS},
                                     height=PHONE_BAR, flexShrink=0)),
        ]
        return {
            "componentId": "root", "componentName": "div", "blockName": "body",
            "originalElement": "body",
            "baseStyles": {"display": "flex", "flexDirection": "row", "flexShrink": 0,
                           "width": "inherit", "overflowX": "hidden", "height": "100%"},
            "mobileStyles": {"flexDirection": "column"},
            "children": children,
        }


def _page_record(who):
    spec = SPECS[who.key]
    return _record(
        "%s home" % who.title, who.home_page, "/" + who.key,
        _Page().tree(who.key, who.title, spec), spec["resources"], spec.get("variables", []))


def _shared_part_record():
    """The supplier's own part page: only what is shared with the signed-in contact."""
    page = _Page()
    crumbs, actions = page.shared_part_header()
    blocks = page.shell("supplier", "Shared part", page.shared_part_body(), actions, crumbs)
    return _record("Shared part", "plm-shared-part", "/shared-part/:name", blocks,
                   {"parts": ("supplier.get_shared_parts", None)}, [])


def _part_record():
    page = _Page()
    crumbs, actions = page.part_header()
    blocks = page.shell("plm-item-revision", "Part", page.part_body(), actions, crumbs)
    return _record(
        "Part", "plm-part", "/part/:name", blocks,
        {"part": ("engineer.get_part", {"name": "{{ route.params.name }}"}),
         "bom": ("engineer.get_bom", {"item_revision": "{{ route.params.name }}"})},
        [("tab", "String", PART_TABS[0]), ("change", "String", CHANGE_FILTERS[0])])


def _compare_record():
    page = _Page()
    crumbs = page.crumbs(PARTS_CRUMB, _part_crumb("route.params.name"), ("'Compare BOM'", "route.path"))
    blocks = page.shell("plm-item-revision", "Compare BOM", page.compare_body(), title=crumbs)
    return _record(
        "Compare", "plm-compare", "/compare/:name", blocks,
        {"compare": ("engineer.get_compare", {"item_revision": "{{ route.params.name }}"})},
        [("show", "String", CHANGE_FILTERS[0]), ("line", "String", "")])


def _release_record():
    page = _Page()
    blocks = page.shell("manager", "Release",
                        page.release_body(), page.release_actions(),
                        title=page.crumbs(("'Today'", "'/manager'"), ("'Release ' + route.params.name", "route.path")))
    return _record(
        "Release", "plm-release", "/release/:name", blocks,
        {"preview": ("manager.get_release_preview", {"eco": "{{ route.params.name }}"})}, [])


def _review_record():
    page = _Page()
    blocks = page.shell("approver", "Review",
                        page.review_body(), page.review_actions(),
                        title=page.crumbs(REVIEW_CRUMB, ("route.params.name", "route.path")))
    return _record(
        "Review", "plm-review", "/review/:name", blocks,
        {"review": ("approver.get_eco_review", {"eco": "{{ route.params.name }}"})},
        [("comment", "String", ""), ("show", "String", CHANGE_FILTERS[0]),
         ("asking", "Boolean", "false")])


def _request_record():
    page = _Page()
    blocks = page.shell("plm-eco", "Change request",
                        page.request_body(), page.request_actions(),
                        title=page.crumbs(("'Changes'", "'/changes'"), ("'Change request'", "route.path")))
    return _record(
        "Request", "plm-request", "/request/:name", blocks,
        {"request": ("manager.get_request", {"name": "{{ route.params.name }}"})},
        [("reason", "String", "")])


def _document_release_record():
    page = _Page()
    release = page.button("Release", "solid", RELEASE_DOCUMENT,
                          visibilityCondition="subject.data?.state === 'Draft' "
                                              "&& subject.data?.version > 0")
    blocks = page.shell("doccontrol", "Document",
                        page.document_release_body(), [release],
                        title=page.crumbs(("'Documents'", "'/doccontrol'"), ("'Document'", "route.path")))
    return _record(
        "Document release", "plm-document-release", "/document-release/:name", blocks,
        {"subject": ("doccontrol.get_release_document", {"document": "{{ route.params.name }}"}),
         "parts": ("doccontrol.search_draft_parts",
                   {"text": "{{ search }}", "chosen": "{{ item_revision }}"})},
        [(name, "String", "") for name in ("item_revision", "search")])


def _share_record():
    page = _Page()
    share = page.button("Share", "solid", SHARE_PART, visibilityCondition="options.data")
    blocks = page.shell("doccontrol", "Share a part",
                        page.share_body(), [share],
                        title=page.crumbs(("'Documents'", "'/doccontrol'"), ("'Share a part'", "route.path")))
    return _record(
        "Share", "plm-share", "/share", blocks,
        {"options": ("doccontrol.get_share_options", None),
         "parts": ("doccontrol.search_released_parts",
                   {"text": "{{ search }}", "chosen": "{{ item_revision }}"}),
         "preview": ("doccontrol.get_share_preview",
                     {"item_revision": "{{ item_revision }}"})},
        [(name, "String", "") for name in ("item_revision", "supplier", "notes", "search")])


def _checkouts_record():
    page = _Page()
    table = _table(
        "checkouts", None, "checkouts.data",
        [("Document", "18rem", [_cell("text", "{{ dataItem.title }}")]),
         ("Held by", "10rem", [_cell("text", "{{ dataItem.holder }}")]),
         ("For", "6rem", [_cell("text", "{{ dataItem.days_waiting }} days")]),
         ("Action", "8rem", [_cell("lock", "Release lock", _release_lock(("checkouts",)))])],
        "No document is checked out")
    blocks = page.shell("checkouts", "Check-outs",
                        [page.listing(table)])
    return _record("Checkouts", "plm-checkouts", "/checkouts", blocks,
                   {"checkouts": ("doccontrol.get_checkouts", None)}, [])


def _shares_record():
    page = _Page()
    table = _table(
        "shares", "All shares", "shares.data",
        [("Part", "16rem", [_cell("link", "{{ dataItem.part_number }} rev {{ dataItem.revision }}",
                                  _go("plm-supplier-share", "name"))]),
         ("Supplier", "14rem", [_cell("text", "{{ dataItem.supplier }}")]),
         ("Shared", "8rem", [_cell("text", "{{ dataItem.shared }}")]),
         ("State", "9rem", [_cell("badge",
                                  "{{ dataItem.status }}",
                                  "{{ dataItem.status === 'Confirmed' ? 'green' : "
                                  "dataItem.status === 'Not confirmed' ? 'amber' : 'gray' }}")])],
        "No part is shared with a supplier")
    blocks = page.shell("shares", "Shares", [page.listing(table)],
                        [page.button("Share a part", "solid", OPEN_SHARE)])
    return _record("Shares", "plm-shares", "/shares", blocks,
                   {"shares": ("doccontrol.get_shares", None)}, [])


def _decided_record():
    page = _Page()
    blocks = page.shell("decided", "Decided", [page.listing(_decided())])
    return _record("Decided", "plm-decided", "/decided", blocks,
                   {"decided": ("approver.get_decisions", None)}, [])


def _impact_record():
    page = _Page()
    blocks = page.shell("planner", "Impact",
                        page.impact_body(), [page.save_decision()],
                        title=page.crumbs(("'Changes'", "'/planner'"), ("route.params.name + ' impact'", "route.path")))
    return _record(
        "Impact", "plm-impact", "/impact/:name", blocks,
        {"impact": ("planner.get_impact", {"eco": "{{ route.params.name }}"})},
        [("choices", "Object", "{}")])


def _work_orders_record():
    page = _Page()
    blocks = page.shell("work-orders", "Work orders",
                        page.work_orders_body(),
                        title=page.crumbs(("'Changes'", "'/planner'"), ("'Work Orders'", "route.path")))
    return _record("Work orders", "plm-work-orders", "/work-orders", blocks,
                   {"orders": ("planner.get_old_bom_work_orders", None)},
                   [("view", "String", "Table")])


def _upcoming_record():
    page = _Page()
    body = page.changes_by_date(
        "upcoming", "impact", "Effective",
        ("No upcoming release", "Open changes with an effective date show here."))
    blocks = page.shell("upcoming", "Upcoming releases", body,
                        title=page.crumbs(("'Changes'", "'/planner'"),
                                          ("'Upcoming releases'", "route.path")))
    return _record("Upcoming releases", "plm-upcoming", "/upcoming", blocks,
                   {"upcoming": ("planner.get_upcoming_releases", None)},
                   [("view", "String", "Table")])


def _new_change_record():
    page = _Page()
    crumbs, actions = page.new_change_header()
    blocks = page.shell("plm-eco", "Raise change",
                        page.new_change_body(), actions, crumbs)
    return _record(
        "New change", "plm-new-change", "/new-change/:name", blocks,
        {"options": ("engineer.get_change_options",
                     {"item_revision": "{{ route.params.name }}"})},
        [(name, "String", "") for name in ("title", "eco_type", "reason", "effective_date")])


def _parts_record():
    page = _Page()
    search = page.field("TextInput", "search", placeholder="Search by part number or title",
                        size="lg")
    blocks = page.shell("plm-item-revision", "Parts",
                        [search, page.listing(_found_parts())])
    return _record(
        "Parts", "plm-parts", "/parts", blocks,
        {"parts": ("engineer.search_parts", {"text": "{{ search }}"})}, [("search", "String", "")])


def _new_part_record():
    page = _Page()
    crumbs, actions = page.new_part_header()
    blocks = page.shell("plm-item-revision", "New part",
                        page.new_part_body(), actions, crumbs)
    return _record(
        "New part", "plm-new-part", "/new-part", blocks,
        {"options": ("engineer.get_new_part_options", None)},
        [(name, "String", "Nos" if name == "stock_uom" else "")
         for name in ("title", "part_number", "stock_uom", "item_group", "description", "saving",
                      "tried")])


def _bom_editor_record():
    page = _Page()
    crumbs = page.crumbs(PARTS_CRUMB,
                         _part_crumb("part.data?.part?.part_number || route.params.name"),
                         ("'BOM'", "route.path"))
    blocks = page.shell("plm-item-revision", "Edit BOM",
                        page.bom_editor_body(), title=crumbs)
    return _record(
        "BOM editor", "plm-bom-editor", "/bom/:name", blocks,
        {"part": ("engineer.get_part", {"name": "{{ route.params.name }}"}),
         "bom": ("engineer.get_bom", {"item_revision": "{{ route.params.name }}"}),
         "components": ("engineer.search_components", {
             "text": "{{ search }}", "item_revision": "{{ route.params.name }}"}),
         "levels": ("engineer.get_bom_levels", {
             "item_revision": "{{ all_levels ? route.params.name : '' }}"})},
        [("all_levels", "Boolean", "false"), ("search", "String", ""), ("add_qty", "String", "1"), ("line_id", "String", ""),
         ("line_qty", "String", ""), ("saving", "String", ""), ("picking", "Boolean", "false")])


def _document_record():
    page = _Page()
    crumbs, actions = page.document_header()
    blocks = page.shell("plm-document", "Check-in",
                        page.document_body(), actions, crumbs)
    return _record(
        "Document check-in", "plm-document-check-in", "/document/:name", blocks,
        {"document": ("engineer.get_document", {"name": "{{ route.params.name }}"})}, [])


def _edit_part_record():
    page = _Page()
    crumbs, actions = page.edit_part_header()
    blocks = page.shell("plm-item-revision", "Edit part",
                        page.edit_part_body(), actions, crumbs)
    return _record("Edit part", "plm-edit-part", "/edit-part/:name", blocks, {}, [])


def _add_document_record():
    page = _Page()
    crumbs, actions = page.add_document_header()
    blocks = page.shell("plm-item-revision", "Add document",
                        page.add_document_body(), actions, crumbs)
    return _record(
        "Add document", "plm-add-document", "/add-document/:name", blocks, {},
        [("title", "String", ""), ("doc_type", "String", DOCUMENT_TYPES[0]),
         ("usage", "String", "Primary"), ("saving", "String", "")])


def _change_record():
    page = _Page()
    crumbs, actions = page.change_header()
    blocks = page.shell("plm-eco", "Change",
                        page.change_body(), actions, crumbs)
    return _record(
        "Change", "plm-change", "/change/:name", blocks,
        {"change": ("engineer.get_change", {"eco": "{{ route.params.name }}"})}, [])


def _first_change_record():
    page = _Page()
    crumbs = page.crumbs(("'Changes'", "'/changes'"), ("'First change'", "route.path"))
    blocks = page.shell("plm-eco", "First change", page.first_change_body(), title=crumbs)
    return _record("First change", "plm-first-change", "/first-change", blocks,
                   {"guide": ("first_change.get_guide", None)}, [])


def _changes_record():
    page = _Page()
    body = page.changes_by_date(
        "changes", "change", "Decision or effective",
        ("No change order to show", "Change orders you may read show here."))
    blocks = page.shell("plm-eco", "Changes", [*body, page.listing(_request_table())])
    return _record("Changes", "plm-changes", "/changes", blocks,
                   {"changes": ("common.get_changes", None),
                    "requests": ("common.get_requests", None)}, [("view", "String", "Table")])


def _notifications_record():
    page = _Page()
    read = "call('%scommon.mark_notifications_read'%%s)" % API
    # The row opens its record even when it could not be marked.
    table = _table(
        "messages", "", "messages.data",
        [("Message", "24rem", [_cell("text", "{{ dataItem.text }}")]),
         ("When", "8rem", [_cell("text", "{{ dataItem.when }}")]),
         ("", "5rem", [_cell("badge", "New", "blue", "dataItem.unread")])],
        "No notifications yet",
        opens=read % ", {name: item.name}" + ".finally(() => { if (item.route) "
              "{ window.location.assign(item.route) } else { messages.reload()%s } })" % _refresh(()))
    done = page.button(
        "Mark all as read", "outline", _call("common.mark_notifications_read", "{}",
                                             "All marked as read", ("messages",)),
        visibilityCondition="messages.data?.some((m) => m.unread)")
    # As the only action it would sit alone in a phone's menu, so there it is above the list.
    above = page.phone_only(page.copied(done, alignSelf="flex-end"))
    done["mobileStyles"] = {"display": "none"}
    blocks = page.shell("notifications", "Notifications", [above, page.listing(table)], [done])
    return _record("Notifications", "plm-notifications", "/notifications", blocks,
                   {"messages": ("common.get_notifications", None)}, [])


def _documents_record():
    page = _Page()
    blocks = page.shell("plm-document", "Documents", [page.listing(_document_table())])
    return _record("Documents", "plm-documents", "/documents", blocks,
                   {"documents": ("common.get_library_documents", None)}, [])


def _sync_log_record():
    page = _Page()
    part = "dataItem.source_doctype === 'PLM Item Revision'"
    table = _table(
        "log", "Latest attempts", "log.data",
        [("Record", "14rem", [
            _cell("link", "{{ dataItem.source }}", _page_url(PART, "dataItem.source"), part),
            _cell("strong", "{{ dataItem.source }}", condition="!(%s)" % part)]),
         ("Result", "6rem", [_cell("badge", "{{ dataItem.result }}",
                                   "{{ dataItem.result === 'Failed' ? 'red' : 'green' }}")]),
         ("When", "9rem", [_cell("text", "{{ dataItem.when }}")]),
         ("Message", "20rem", [_cell("text", "{{ dataItem.message }}")])],
        "Nothing has been sent to ERPNext yet")
    blocks = page.shell("admin", "Sync log",
                        [page.listing(table)])
    return _record("Sync log", "plm-sync-log", "/sync-log", blocks,
                   {"log": ("admin.get_sync_log", None)}, [])


def _setup_record():
    page = _Page()
    crumbs, actions = page.setup_header()
    return _record(
        "Setup", "plm-setup", "/setup", page.shell("admin", "Setup", page.setup_body(), actions, crumbs),
        {"setup": ("setup.get_setup", None),
         "next": ("setup.get_next_part_number", {"series": "{{ series }}"}),
         "sources": ("setup.get_data_sources", None),
         "invite": ("invites.get_invite_options", {"people": "{{ people }}"})},
        [(name, "String", "") for name in ("at", "chosen", "series", "saving", "people", "full_name", "email",
                                           "role")] + [("typed", "Boolean", "false")])


def _manager_record(key, spec):
    page = _Page()
    body = [page.listing(item) for item in spec["lists"]]
    if spec.get("schedule"):
        body.append(page.box(
            [page.field("Select", "days", label="Show",
                        options=[{"label": label, "value": days}
                                 for label, days in SCHEDULE_PERIODS])], maxWidth="320px"))
        body.extend(page.changes_by_date(
            "schedule", "change", "Decision or effective",
            ("No change order to show", "Change orders show here with their dates.")))
    crumbs = page.crumbs(("'Today'", "'/manager'"), ("'%s'" % spec["heading"], "route.path"))
    blocks = page.shell(key, spec["heading"], body, title=crumbs)
    return _record(spec["heading"].replace("ERPNext ", ""), "plm-" + key, "/" + key, blocks,
                   spec["resources"], spec.get("variables", []))


def _inside(block):
    """The blocks directly under a block, those in its slots included."""
    slots = (block.get("componentSlots") or {}).values()
    return [*block.get("children", []),
            *(b for slot in slots for b in slot["slotContent"] if isinstance(b, dict))]


def _one_alert_each(block, shown, conditions=frozenset()):
    """Leave out an alert that would only repeat one already shown for the same request.

    `shown` collects (request error, conditions around the alert, alert) in page order. A list
    that loses its alert hides while its data is missing, so no bare heading stays behind.
    """
    condition = block.get("visibilityCondition")
    around = conditions | {condition} if condition else conditions
    for child in _inside(block):
        error = child.get("visibilityCondition") or ""
        if child["componentName"] != "Alert" or not error.endswith(".error"):
            _one_alert_each(child, shown, around)
            continue
        first = next((alert for source, wider, alert in shown
                      if source == error and wider <= around), None)
        if not first:
            shown.append((error, around, child))
            continue
        block["children"].remove(child)
        if first["componentProps"]["title"] == LIST_ERROR:
            first["componentProps"]["title"] = LISTS_ERROR
        data = error[:-len("error")] + "data"
        if condition and condition.startswith(data):
            continue  # hidden without data already
        loaded = "!(%s && !%s)" % (error, data)
        block["visibilityCondition"] = "(%s) && %s" % (condition, loaded) if condition else loaded


def _record(title, page_name, route, tree, resources, variables):
    _one_alert_each(tree, [])
    return {
        "doctype": "Studio Page",
        "name": title.replace(" ", "_").replace("-", "_").lower(),
        "page_name": page_name,
        "page_title": title,
        "route": route,
        "studio_app": APP,
        "published": 1,
        "allow_guest": 0,
        "is_standard": 1,
        "frappe_app": "chatnext_plm",
        "blocks": [tree],
        "resources": [
            {"doctype": "Studio Page Resource", "idx": i, "resource_name": name,
             "resource_type": "API Resource", "url": API + method, "method": "GET",
             "params": json.dumps(params) if params else None, "auto": 1}
            for i, (name, (method, params)) in enumerate(
                dict(resources, nav=("common.get_navigation", None),
                     counts=("counts.get_counts", None),
                     whoami=("common.get_user_name", None)).items(), 1)],
        "variables": [
            {"doctype": "Studio Page Variable", "idx": i, "variable_name": name,
             "variable_type": kind,
             "initial_value": json.dumps(value) if kind == "String" else value}
            for i, (name, kind, value) in enumerate(
                variables, 1)],
    }


def _icon_classes():
    """Studio's Tailwind build makes CSS only for class names it reads under studio/,
    and the side bar gets its icon names from the API at run time."""
    icons = set(persona.NAV_ICONS.values()) | {"lucide-layers", "lucide-log-out"}
    names = "".join('  "%s",\n' % name for name in sorted(icons))
    return ("// Copyright (c) 2026, Hybrowlabs and contributors\n"
            "// License: GNU Affero General Public License v3.0 or later. See LICENSE.\n"
            "// Generated by scripts/build_studio.py. Tailwind reads this list; nothing imports it.\n"
            "export default [\n" + names + "]\n")


def _page_script(record):
    """The script of a page that asks in a dialog or searches; None for other pages."""
    asks = "dialog.confirm(" in _render(record)
    searches = [r["resource_name"] for r in record.get("resources", ())
                if re.search(r"\{\{ (search|series|people) \}\}", r.get("params") or "")]
    if not asks and not searches:
        return None
    lines = ["// Copyright (c) 2026, Hybrowlabs and contributors",
             "// License: GNU Affero General Public License v3.0 or later. See LICENSE.",
             "// Generated by scripts/build_studio.py. Event scripts see only what a page script returns."]
    if searches:
        lines.append('import { watch } from "vue"')
    if asks:
        lines.append('import { dialog } from "frappe-ui"')
    lines += ["", "export default function setup(%s) {"
              % ("{ %s }" % ", ".join(searches) if searches else "")]
    if searches:
        lines += ["\t// Studio sets the new params just before it sends the request. Cancelling the one",
                  "\t// before it at that moment keeps a late answer from replacing a newer one."]
    lines += ['\twatch(() => %s.params, () => %s.abort(), { flush: "sync" })' % (name, name)
              for name in searches]
    lines += ["\treturn { dialog }" if asks else "\treturn {}", "}"]
    return "\n".join(lines) + "\n"


def _render(record):
    return json.dumps(record, indent=1, sort_keys=True) + "\n"


def _stamped(path, record):
    """``record`` as file content, with its own ``modified``.

    Frappe re-imports a file only when that is newer than the site's. Each file keeps its
    stamp until its record changes, so changes to different pages never touch the same line.
    """
    old = None
    if os.path.exists(os.path.join(ROOT, path)):
        with open(os.path.join(ROOT, path)) as handle:
            old = json.load(handle)
    if old and _render(old) == _render(dict(record, modified=old["modified"])):
        return _render(old)
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    if old:
        now = max(now, datetime.datetime.strptime(old["modified"], STAMP)
                  + datetime.timedelta(seconds=1))
    # Microseconds from the content: two branches never write the same stamp for different
    # pages, which git would merge without a conflict and the site would then skip.
    digest = hashlib.sha256(_render(record).encode()).hexdigest()
    now = now.replace(microsecond=int(digest, 16) % 1000000)
    return _render(dict(record, modified=now.strftime(STAMP)))


def files():
    """{path relative to the repository root: file content}."""
    app = {
        "doctype": "Studio App", "name": APP, "app_name": APP, "app_title": "Chatnext PLM",
        "route": APP, "app_home": persona.BY_KEY["viewer"].home_page, "is_standard": 1,
        "frappe_app": "chatnext_plm", "show_on_desktop": 1,
        "favicon": "/assets/chatnext_plm/images/chatnext-plm-logo.svg",
    }
    records = {"studio/%s/%s.json" % (APP, APP): app}
    for page in [_page_record(who) for who in persona.PERSONAS] + [
            _part_record(), _shared_part_record(), _release_record(), _review_record(),
            _new_change_record(), _change_record(), _parts_record(), _new_part_record(),
            _request_record(), _document_release_record(),
            _share_record(), _checkouts_record(), _shares_record(), _decided_record(),
            _impact_record(), _work_orders_record(), _upcoming_record(),
            _bom_editor_record(), _document_record(), _edit_part_record(), _add_document_record(),
            _compare_record(), _changes_record(), _sync_log_record(), _documents_record(),
            _notifications_record(), _setup_record(), _first_change_record()] + [
            _manager_record(key, spec) for key, spec in MANAGER_SCREENS.items()]:
        records["studio/%s/studio_page/%s/%s.json" % (APP, page["name"], page["name"])] = page
    written = {path: _stamped(path, record) for path, record in records.items()}
    for path, record in records.items():
        script = _page_script(record)
        if script:
            written[path[:-len("json")] + "ts"] = script
    written["studio/%s/icon_classes.js" % APP] = _icon_classes()
    return written
