# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

from html import escape

import frappe

from chatnext_plm.cad.logic.problem import Problem


def refuse(problems, title):
    """Stop with every problem as a translated sentence. Do nothing when there is none."""
    if problems:
        frappe.throw("<br>".join(_sentence(problem) for problem in problems), title=title)


def translated(problem):
    """A warning for the add-in, which shows plain text."""
    values = [translated(value) if isinstance(value, Problem) else value for value in problem.values]
    return str(Problem(frappe._(problem.text), *values))


def _sentence(problem):
    values = [_sentence(value) if isinstance(value, Problem) else escape(str(value))
              for value in problem.values]
    return str(Problem(frappe._(problem.text), *values))
