# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Sends one file as a binary download, piece by piece."""

import unicodedata
from urllib.parse import quote

CHUNK = 64 * 1024


def attachment(name, size, chunks):
    from werkzeug.wrappers import Response

    response = Response(chunks, mimetype="application/octet-stream", direct_passthrough=True)
    response.headers["Content-Length"] = str(size)
    response.headers.add("Content-Disposition", "attachment", **_filename(name))
    response.headers.add("Cache-Control", "private, no-store")
    response.headers.add("X-Content-Type-Options", "nosniff")
    return response


def pieces(content):
    return (content[i:i + CHUNK] for i in range(0, len(content), CHUNK))


def read(handle):
    # Runs after the request has ended, so it must not touch frappe.
    with handle:
        while part := handle.read(CHUNK):
            yield part


def _filename(name):
    """Content-Disposition parameters. Headers carry Latin-1 at most, so other names
    also go percent-encoded in ``filename*`` (RFC 5987)."""
    if name.isascii():
        return {"filename": name}
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return {"filename": plain, "filename*": "UTF-8''" + quote(name)}
