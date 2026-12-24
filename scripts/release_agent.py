# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The release job's model agent: look at the retaken screenshots, then write release notes.

    python3 scripts/release_agent.py SCREENSHOTS_DIR VERSION

MODEL_API_BASE is an OpenAI-compatible API, MODEL_API_NAME a model that reads images and
MODEL_API_KEY its key. Without MODEL_API_BASE nothing is sent. A screenshot the model rejects
fails the run, so it is not published. The pictures come from a site with synthetic data.
"""
import base64
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import release

NOTES_DIR = "docs/releases"
WAITS = (30, 60, 120)  # seconds, while the model API says it is too busy
TITLE = re.compile(r"^Merge pull request '(.+)' \(#(\d+)\)", re.M)
REVIEW = ("You check a product screenshot before it is published. It should show: {caption}. "
          "Reply PASS if it does. Reply FAIL and a short reason if it is blank, still loading, "
          "shows an error or a sign-in form, or shows something else.")
NOTES = ("Write release notes in plain English for users of a product lifecycle management app. "
         "Use only the merged changes listed below. Group them under short Markdown headings. "
         "Leave out changes that only concern tests or build tooling. Do not add a title.\n\n")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # a redirect would carry the key to another address


def endpoint(env):
    base = env["MODEL_API_BASE"].rstrip("/")
    if env.get("MODEL_API_KEY") and urllib.parse.urlsplit(base).scheme != "https":
        raise ValueError("MODEL_API_BASE must start with https:// when a key is sent")
    return base + ("" if base.endswith("/v1") else "/v1") + "/chat/completions"


def ask(env, content, send):
    headers = {"Content-Type": "application/json"}
    if env.get("MODEL_API_KEY"):
        headers["Authorization"] = "Bearer " + env["MODEL_API_KEY"]
    body = {"model": env["MODEL_API_NAME"], "max_tokens": 2000,
            "messages": [{"role": "user", "content": content}]}
    request = urllib.request.Request(endpoint(env), data=json.dumps(body).encode(),
                                     headers=headers, method="POST")
    for wait in (*WAITS, None):
        try:
            with send(request, timeout=300) as response:
                return json.load(response)["choices"][0]["message"]["content"].strip()
        except urllib.error.HTTPError as error:
            if error.code != 429 or wait is None:
                raise
            time.sleep(wait)


def caption(readme, name):
    """The alt text of the README picture ``name``."""
    found = re.search(r"!\[([^\]]*)\]\(docs/images/%s\)" % re.escape(name), readme)
    return found.group(1) if found else name


def review(env, path, shown, send):
    image = base64.b64encode(path.read_bytes()).decode()
    return ask(env, [{"type": "text", "text": REVIEW.format(caption=shown)},
                     {"type": "image_url",
                      "image_url": {"url": "data:image/png;base64," + image}}], send)


def merged_titles(root):
    """Titles of the pull requests merged since the last release tag."""
    tags = release.git("tag", "--list", "v*", "--merged", "HEAD", "--sort=-v:refname",
                       root=root).split()
    since = "%s..HEAD" % tags[0] if tags else "HEAD"
    return ["%s (#%s)" % found for found in
            TITLE.findall(release.git("log", "--format=%s", since, root=root))]


def main(argv, env=os.environ, send=urllib.request.build_opener(_NoRedirect).open,
         root=release.ROOT):
    screenshots, version = pathlib.Path(argv[0]), argv[1]
    if not env.get("MODEL_API_BASE"):
        print("MODEL_API_BASE is not set: screenshots not reviewed, no release notes")
        return 0
    readme = (root / "README.md").read_text()
    pictures = sorted(screenshots.glob("*.png"))
    if not pictures:
        print("No screenshots in %s" % screenshots, file=sys.stderr)
        return 1
    rejected = 0
    for path in pictures:
        verdict = review(env, path, caption(readme, path.name), send)
        print("%s: %s" % (path.name, verdict))
        rejected += not verdict.upper().startswith("PASS")
    if rejected:
        return 1
    titles = merged_titles(root)
    if titles:
        notes = ask(env, NOTES + "\n".join(titles), send)
        target = root / NOTES_DIR / ("v%s.md" % version)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# %s\n\n%s\n" % (version, notes))
        print("release notes written to %s" % target.relative_to(root))
    return 0


def run(argv):
    try:
        return main(argv)
    except OSError as error:  # an HTTP error, no connection, or no answer in time
        print("The model API failed: %s" % getattr(error, "code", type(error).__name__),
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
