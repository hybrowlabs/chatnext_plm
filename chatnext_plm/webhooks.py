# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""``plm_webhook_events``: post a state change to the endpoints in PLM Extension Registry.

Runs in the background job of :func:`chatnext_plm.extensions.deliver_webhook_event`.
Each endpoint is tried once; a failure is written to the Error Log.
"""

from urllib.parse import urlsplit

import frappe
import requests

from chatnext_plm.logic import webhooks as logic

TIMEOUT = 10


def deliver(payload):
    data = logic.body(payload)
    event = logic.event_name(payload["doctype"], payload["to_state"])
    for row in frappe.get_single("PLM Extension Registry").get("webhooks") or []:
        if row.enabled and logic.wants(row.events, event) and logic.is_allowed_url(row.url):
            _post(row, event, data)


def _post(row, event, data):
    headers = {"Content-Type": "application/json"}
    try:
        # The field holds asterisks when a secret was entered. With raise_exception=False an
        # unreadable one looks like none at all, and the event would go out unsigned.
        secret = row.get_password("secret") if row.secret else None
    except frappe.ValidationError:
        _log(row, event, "the signing secret cannot be read; enter it again")
        return
    if secret:
        headers[logic.SIGNATURE_HEADER] = logic.signature(secret, data)
    try:
        # No redirects: the body and signature go only where the administrator said.
        status = requests.post(row.url, data=data, headers=headers, timeout=TIMEOUT,
                               allow_redirects=False).status_code
        problem = None if status < 300 else "HTTP %s" % status
    except requests.RequestException as error:
        problem = type(error).__name__
    if problem:
        _log(row, event, problem)


def _log(row, event, problem):
    # The host only: a URL path or query often carries a token.
    frappe.log_error(title="PLM webhook not delivered",
                     message="%s to %s: %s" % (event, urlsplit(row.url).hostname, problem))
