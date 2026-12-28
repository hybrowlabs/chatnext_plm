# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Refusals are written for a browser. The add-in shows text."""

import html
import re

LINE_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
TAG = re.compile(r"<[^>]+>")


def of(message):
    return html.unescape(TAG.sub("", LINE_BREAK.sub("\n", message))).strip()
