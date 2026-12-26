# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Which file names the server accepts, and how two names are compared."""

import pytest

from chatnext_plm.cad.logic import file_names


@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        ("Frame.SLDASM", "Frame.SLDASM"),
        (r"C:\Users\a.person\Vault\Frame.SLDASM", "Frame.SLDASM"),
        ("../../etc/Frame.sldprt", "Frame.sldprt"),
        ("  Base plate.SLDPRT ", "Base plate.SLDPRT"),
    ],
)
def test_only_the_name_part_is_kept(sent, kept):
    assert file_names.clean(sent) == kept


@pytest.mark.parametrize(
    "sent",
    [None, 7, "", "   ", "Frame", "Frame.exe", ".sldprt", "Frame.sldprt/", "Frame.sldprt.exe",
     "~$Frame.SLDASM", "Fra\x00me.SLDPRT", "Fra\nme.SLDPRT", "a" * 134 + ".sldprt",
     "a:b.sldprt", "a?.sldprt", "a*.sldprt", "a<b.sldprt", "a>b.sldprt", "a|b.sldprt", 'a"b.sldprt'],
)
def test_other_names_are_refused(sent):
    with pytest.raises(file_names.FileNameError):
        file_names.clean(sent)


def test_the_longest_name_that_fits_the_field_is_accepted():
    name = "a" * 133 + ".sldprt"
    assert len(name) == 140
    assert file_names.clean(name) == name


def test_names_that_differ_only_in_case_have_one_key():
    assert file_names.key("FRAME.SldAsm") == file_names.key("frame.sldasm")
    assert file_names.key("TRÄGER.SLDPRT") == file_names.key("Träger.sldprt")


@pytest.mark.parametrize("other", ["Trager.sldprt", "Tra\u0308ger.sldprt", "Träger.sldasm"])
def test_names_that_differ_otherwise_have_other_keys(other):
    assert file_names.key("Träger.sldprt") != file_names.key(other)


@pytest.mark.parametrize("name", ["Träger.sldprt", "Straße.sldprt", "部品.sldprt", "a" * 133 + ".sldprt"])
def test_a_key_has_only_characters_the_database_cannot_mix_up(name):
    assert set(file_names.key(name)) <= set("0123456789abcdef")
    assert len(file_names.key(name)) <= file_names.LONGEST


@pytest.mark.parametrize(
    ("name", "cad_type"),
    [("a.sldprt", "Part"), ("a.SLDASM", "Assembly"), ("a.SldDrw", "Drawing"),
     ("a.step", None), ("a.STP", None), ("a.pdf", None)],
)
def test_the_type_follows_the_extension(name, cad_type):
    assert file_names.cad_type(name) == cad_type
