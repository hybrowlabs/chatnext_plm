# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Why something was refused: as a sentence for the person, and as plain text for the add-in."""

from html import escape

import frappe

from chatnext_plm.cad.logic import plain_text
from chatnext_plm.cad.logic.problem import Problem


def refuse(problems, title):
    """Stop with every problem as a translated sentence. Do nothing when there is none."""
    if problems:
        frappe.throw("<br>".join(_sentence(problem) for problem in problems), title=title)


def translated(problem):
    """A warning for the add-in, which shows plain text."""
    values = [translated(value) if isinstance(value, Problem) else value for value in problem.values]
    return str(Problem(frappe._(problem.text), *values))


def reason(error):
    """The refusal as plain text, never empty."""
    said = str(error)
    if not said and isinstance(error, frappe.PermissionError):
        said = frappe.flags.error_message or ""  # Frappe leaves the exception itself without a text
    return plain_text.of(said) or frappe._("PLM refused this and gave no reason. Ask a PLM Administrator.")


def _sentence(problem):
    values = [_sentence(value) if isinstance(value, Problem) else escape(str(value))
              for value in problem.values]
    return str(Problem(frappe._(problem.text), *values))
