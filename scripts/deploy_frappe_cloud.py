# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Ask Frappe Cloud to start a deployment. The address and body come from the CI secrets.

    FC_DEPLOY_URL   the API method that starts the deployment, https only
    FC_API_KEY, FC_API_SECRET
    FC_TEAM         optional, sent as X-Press-Team
    FC_DEPLOY_BODY  optional JSON object to send

Without FC_DEPLOY_URL nothing is sent. No value is printed.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def build_request(env):
    url = env["FC_DEPLOY_URL"]
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("FC_DEPLOY_URL must start with https://")
    body = json.loads(env.get("FC_DEPLOY_BODY") or "{}")
    if not isinstance(body, dict):
        raise ValueError("FC_DEPLOY_BODY must be a JSON object")
    headers = {"Authorization": "token %s:%s" % (env["FC_API_KEY"], env["FC_API_SECRET"]),
               "Content-Type": "application/json"}
    if env.get("FC_TEAM"):
        headers["X-Press-Team"] = env["FC_TEAM"]
    return urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # a redirect would carry the key to another address


def main(env=os.environ, send=urllib.request.build_opener(_NoRedirect).open):
    if not env.get("FC_DEPLOY_URL"):
        print("FC_DEPLOY_URL is not set: no deployment started")
        return 0
    request = build_request(env)
    try:
        with send(request, timeout=60) as response:
            status = response.status
    except urllib.error.HTTPError as error:
        print("Frappe Cloud answered %s" % error.code, file=sys.stderr)
        return 1
    except OSError as error:  # no connection, or no answer in time
        print("Frappe Cloud was not reached: %s" % type(error).__name__, file=sys.stderr)
        return 1
    print("Frappe Cloud answered %s" % status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
