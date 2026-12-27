# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A refusal is one translated sentence per problem, safe to show in the browser."""

import pytest

from chatnext_plm.cad.logic.problem import Problem
from tests.cad.stand_in import Refused, load


def test_a_problem_reads_as_a_sentence():
    assert str(Problem("{0} is listed twice.", "Long")) == "Long is listed twice."
    assert str(Problem("Braces { stay.")) == "Braces { stay."


def test_the_sentence_is_translated_before_the_values_go_in_and_values_are_escaped(monkeypatch):
    stand_in, refusal = load(monkeypatch, "chatnext_plm.cad.refusal")
    stand_in.translations["{0} is listed twice."] = "{0} steht zweimal da."
    with pytest.raises(Refused) as refused:
        refusal.refuse([Problem("{0} is listed twice.", "<b>A</b>"), Problem("Second.")], "Title")
    assert str(refused.value) == "&lt;b&gt;A&lt;/b&gt; steht zweimal da.<br>Second."


def test_nothing_is_refused_without_a_problem(monkeypatch):
    _stand_in, refusal = load(monkeypatch, "chatnext_plm.cad.refusal")
    refusal.refuse([], "Title")
