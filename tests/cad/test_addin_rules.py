# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The lowest add-in version, the sign-in client and plain refusals."""

import pytest

from chatnext_plm.cad.logic import addin, plain_text


@pytest.mark.parametrize("sent", ["1.2.0", "1.10.0", "2.0.0"])
def test_a_new_enough_add_in_is_accepted(sent):
    assert addin.problems(sent, "1.2.0") == []


@pytest.mark.parametrize("sent", ["1.1.9", "0.9.0", "1.2.0-beta", "1.2", "", None, 12, ["1.2.0"]])
def test_an_old_or_unknown_add_in_is_refused_and_told_what_it_needs(sent):
    (problem,) = addin.problems(sent, "1.2.0")
    assert "1.2.0 or newer" in str(problem)


def test_versions_are_compared_as_numbers():
    assert addin.problems("1.9.0", "1.10.0")
    assert not addin.problems("1.10.0", "1.9.0")


def test_the_sign_in_client_keeps_no_secret_and_returns_only_to_this_computer():
    client = addin.OAUTH_CLIENT
    assert client["token_endpoint_auth_method"] == "None"
    assert (client["grant_type"], client["response_type"]) == ("Authorization Code", "Code")
    assert client["scopes"] == "all"  # get_session says who is signed in, so no OpenID token is needed
    # A space, because Frappe accepts any white space for the code but only a space for the token.
    assert client["redirect_uris"].split(" ") == [
        f"http://127.0.0.1:{port}/callback" for port in (47821, 47822, 47823)]
    assert client["default_redirect_uri"] == client["redirect_uris"].split()[0]


def test_only_roles_that_may_use_the_connector_can_sign_in():
    # Without a role Frappe would let every desk user sign in.
    assert [row["role"] for row in addin.OAUTH_CLIENT["allowed_roles"]] == [
        "PLM Engineer", "PLM Manager", "PLM Administrator"]


@pytest.mark.parametrize("html, text", [
    ("One.<br>Two.<br/>Three.", "One.\nTwo.\nThree."),
    ("<a href='/x'>DOC-1</a> is <b>Released</b>", "DOC-1 is Released"),
    ("A &amp; B &lt;4 mm&gt;", "A & B <4 mm>"),
    ("  plain ", "plain"),
])
def test_a_refusal_is_readable_outside_a_browser(html, text):
    assert plain_text.of(html) == text
