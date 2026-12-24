# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Names, filtering, body and signature of outbound webhooks (framework-free)."""

import hashlib
import hmac
import json
from fnmatch import fnmatchcase
from urllib.parse import urlsplit

RECORDS = {"PLM Item Revision": "item_revision", "PLM BOM": "bom",
           "PLM Document": "document", "PLM ECO": "eco"}
SIGNATURE_HEADER = "X-PLM-Signature"


def event_name(doctype, to_state):
    """For example ``item_revision.released`` or ``eco.in_approval``."""
    return "%s.%s" % (RECORDS[doctype], (to_state or "").lower().replace(" ", "_"))


def wants(events, event):
    """``events`` holds one name or ``*`` pattern per line; blank means every event."""
    patterns = [line.strip() for line in (events or "").splitlines() if line.strip()]
    return not patterns or any(fnmatchcase(event, pattern) for pattern in patterns)


def is_allowed_url(url):
    parts = urlsplit(url or "")
    return parts.scheme == "https" and bool(parts.hostname) and not parts.username


def body(payload):
    event = event_name(payload["doctype"], payload["to_state"])
    return json.dumps(dict(payload, event=event), sort_keys=True).encode()


def signature(secret, data):
    return "sha256=" + hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()
