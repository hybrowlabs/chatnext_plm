# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Records each call; ``answers`` sets what the refusing hooks reply."""

calls = []
answers = {}


def _call(hook, *args):
    calls.append((hook, *args))
    return answers.get(hook)


def release_guard(doc):
    return _call("release_guard", doc.name)


def lifecycle(doctype, name, old_state, new_state):
    return _call("lifecycle", doctype, name, old_state, new_state)


def impact(eco):
    _call("impact", eco.name)
    return {"title": "Certificates", "lines": ["1 certificate to renew"]}


def bom_validator(doc):
    return _call("bom_validator", doc.name)


def sync_extension(doctype, name, target):
    return _call("sync_extension", doctype, name, target)


def approval_gate(doc, user):
    return _call("approval_gate", doc.name, user)


def watermark(document, filename, content):
    _call("watermark", document, filename)
    return content + b" [copy]"


def item_file_filter(doc, item):
    _call("item_file_filter", doc.name, item)
    return doc.name not in answers.get("item_file_filter", ())


def parse_xyz(data, triangles, segments):
    segments.append((0.0, 0.0, 0.0, 1.0, 1.0, 1.0))
    return {"units": "mm"}


def abac(doc, ptype, user):
    return _call("abac", doc.get("name"), ptype, user)


def form_section(doc):
    return {"title": "Compliance", "rows": [["Status", "Checked"], ["Note", None]]}


def ai_context(doc):
    return {"title": "Origin", "rows": [["Part", doc.name]]}


def webhook(payload):
    return _call("webhook", payload)
