# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""One fault, kept as a text and its values so that the text can be translated."""


def _(text):
    """Mark a text for the translation files. The caller with Frappe translates it."""
    return text


class Problem:
    def __init__(self, text, *values):
        self.text = text
        self.values = values

    def __str__(self):
        return self.text.format(*self.values) if self.values else self.text
