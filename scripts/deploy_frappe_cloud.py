# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Ask Frappe Cloud to start a deployment. The address and body come from the CI secrets.

    FC_DEPLOY_URL   the API method that starts the deployment, https only
    FC_API_KEY, FC_API_SECRET
    FC_TEAM         optional, sent as X-Press-Team
    FC_DEPLOY_BODY  optional JSON object to send
    PILOT_TOKEN     a Pilot site token, sent instead of the key pair (a site on a Pilot bench)
    FC_SOURCE_REPO  optional repository the site installs from. The call waits until its
                    `deploy` branch has GITHUB_SHA, as a mirror can lag behind

Without FC_DEPLOY_URL nothing is sent. No value is printed.
"""
import json
import os
import subprocess
import sys
import time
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
    scheme, value = "token", "%s:%s" % (env.get("FC_API_KEY"), env.get("FC_API_SECRET"))
    if env.get("PILOT_TOKEN"):
        scheme, value = "Bearer", env["PILOT_TOKEN"]
    headers = {"Content-Type": "application/json"}
    headers["Authorization"] = scheme + " " + value
    if env.get("FC_TEAM"):
        headers["X-Press-Team"] = env["FC_TEAM"]
    return urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # a redirect would carry the key to another address


def deploy_has(source, commit):
    """Whether the source repository's `deploy` branch contains the commit."""
    fetch = subprocess.run(["git", "fetch", "-q", source, "deploy"], timeout=120)
    if fetch.returncode:
        return False
    check = ["git", "merge-base", "--is-ancestor", commit, "FETCH_HEAD"]
    return subprocess.run(check, stderr=subprocess.DEVNULL).returncode == 0


def mirrored(source, commit, has=deploy_has, sleep=time.sleep, tries=40):
    """Wait up to 20 minutes for the released commit to reach the source repository."""
    for _ in range(tries):
        if has(source, commit):
            return True
        sleep(30)
    return False


def main(env=os.environ, send=urllib.request.build_opener(_NoRedirect).open, wait=mirrored):
    if not env.get("FC_DEPLOY_URL"):
        print("FC_DEPLOY_URL is not set: no deployment started")
        return 0
    request = build_request(env)
    if env.get("FC_SOURCE_REPO") and not wait(env["FC_SOURCE_REPO"], env["GITHUB_SHA"]):
        print("The source repository has not caught up: no deployment started", file=sys.stderr)
        return 1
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
