# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What the add-in needs before it can work: a version that is new enough, and a way to sign in."""

from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.logic.settings import VERSION

CLIENT_ID = "chatnext-plm-cad"
# The same three addresses are fixed in the add-in, because Frappe compares them exactly.
CALLBACKS = [f"http://127.0.0.1:{port}/callback" for port in (47821, 47822, 47823)]
OAUTH_CLIENT = {
    "app_name": "Chatnext PLM for SolidWorks",
    "grant_type": "Authorization Code",
    "response_type": "Code",
    "token_endpoint_auth_method": "None",  # a program on a PC cannot keep a secret
    "scopes": "all",
    # Frappe splits these at any white space for the code, but only at a space for the token.
    "redirect_uris": " ".join(CALLBACKS),
    "default_redirect_uri": CALLBACKS[0],
    "allowed_roles": [{"role": role} for role in ("PLM Engineer", "PLM Manager", "PLM Administrator")],
}


def problems(sent, lowest):
    """Return a Problem when the add-in is older than the settings allow."""
    if isinstance(sent, str) and VERSION.fullmatch(sent) and _numbers(sent) >= _numbers(lowest):
        return []
    return [Problem(_("This add-in is too old for this site. Install version {0} or newer."), lowest)]


def _numbers(version):
    return [int(number) for number in version.split(".")]
