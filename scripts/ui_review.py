# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Have a vision model compare the pictures of page_shots.py with their mock-ups (#572).

    UI_REVIEW_API_KEY=... python3 scripts/ui_review.py PAGE_SHOTS_DIR

It prints what the model finds and never fails the run: without a key nothing is sent, and when
the model API fails the rest is skipped. The pictures come from a site with synthetic data.
"""
import base64
import os
import pathlib
import sys
import urllib.request

import release
import release_agent

MODEL = {"MODEL_API_BASE": "https://router.hybrowlabs.com/v1", "MODEL_API_NAME": "vision"}
MOCKUPS = "docs/design/mockups/screens"

#: Picture to mock-up, both without the leading "desktop-" or "phone-" and the ending.
PAIRS = {
    "as-engineer": "engineer-home", "as-approver": "reviewer-home", "as-manager": "manager-home",
    "as-doccontrol": "controller-home", "as-planner": "planner-home", "as-viewer": "viewer-home",
    "as-supplier": "supplier-home", "as-supplier-shared-part": "supplier-part",
    "plm-part": "engineer-part", "plm-bom": "engineer-bom", "plm-compare": "engineer-compare",
    "plm-new-change": "engineer-change", "plm-change": "engineer-change-status",
    "plm-document": "engineer-document", "plm-parts": "engineer-lib-parts",
    "plm-changes": "engineer-lib-changes", "plm-documents": "engineer-lib-docs",
    "plm-review": "reviewer-review", "plm-release": "manager-release", "plm-stuck": "manager-stuck",
    "plm-schedule": "manager-schedule", "plm-sync": "manager-sync",
    "plm-document-release": "controller-release", "plm-share": "controller-share",
    "plm-shares": "controller-shares", "plm-checkouts": "controller-checkouts",
    "plm-setup": "admin-setup-site", "plm-impact": "planner-impact", "plm-work-orders": "planner-orders",
}

ASK = """The first picture is a page of our app, the second is its mock-up. The data differs; \
that is fine. The menu and the user's name may differ too. List what a user would notice as wrong \
or unfinished on the first page compared with the mock-up:
- text that is cut off, overlaps, or is squeezed onto many lines
- controls that look disabled, doubled, misplaced, or missing
- more than one main button, or no clear next step
- uneven spacing, a large empty area, or parts that do not line up
- raw codes, technical words or unformatted dates
Answer with at most five short lines, most serious first, each starting with HIGH, MEDIUM or LOW. \
Answer PASS if there is nothing worth fixing."""


def image(path):
    data = base64.b64encode(path.read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}}


def pairs(shots, root):
    """(picture, mock-up) for every picture that has one."""
    for shot in sorted(shots.glob("*.png")):
        width, _, name = shot.stem.partition("-")
        if name in PAIRS:
            yield shot, root / MOCKUPS / ("%s-%s.png" % (width, PAIRS[name]))


def main(argv, env=os.environ, send=urllib.request.build_opener(release_agent._NoRedirect).open,
         root=release.ROOT):
    if not env.get("UI_REVIEW_API_KEY"):
        print("UI_REVIEW_API_KEY is not set: pictures not reviewed")
        return 0
    settings = dict(MODEL, MODEL_API_KEY=env["UI_REVIEW_API_KEY"])
    for shot, mockup in pairs(pathlib.Path(argv[0]), root):
        try:
            answer = release_agent.ask(
                settings, [{"type": "text", "text": ASK}, image(shot), image(mockup)], send)
        except Exception as error:  # this review is advice and must not stop a release
            print("The review stopped at %s: %s" % (
                shot.name, getattr(error, "code", type(error).__name__)))
            return 0
        print("%s\n%s\n" % (shot.name, answer))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
