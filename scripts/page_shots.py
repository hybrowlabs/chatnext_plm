# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Open every page of the app at desktop and phone width, save a picture of each, and fail
on the broken ones: a script error, a call that answers an error, sideways scrolling or an
empty page. The pictures are for comparing with docs/design/mockups/screens.

    ADMIN_PASSWORD=... python page_shots.py http://127.0.0.1:8899 OUT_DIR

Pages are opened as Administrator, so this does not check who may see what. A page of one
record shows the first record the site has; without one it is listed as not checked.
"""
import json
import os
import pathlib
import sys
import urllib.parse

import capture_screens as capture
import viewer_check as viewer

WIDTHS = {"desktop": {"width": 1280, "height": 800}, "phone": {"width": 390, "height": 844}}
#: First part of a page's route to the DocType its `:name` is a record of.
RECORDS = {
    **dict.fromkeys(("part", "shared-part", "bom", "compare", "edit-part", "new-change", "add-document"),
                    "PLM Item Revision"),
    **dict.fromkeys(("change", "release", "impact", "review"), "PLM ECO"),
    **dict.fromkeys(("document", "document-release"), "PLM Document"),
    "request": "PLM ECR",
}
#: Which of them a page is for, when not all. The states are persona.ECO_OPEN_STATES; this
#: script cannot import the app.
FILTERS = {"impact": {"state": ["in", ["Submitted", "In Approval", "Approved"]]}}


def routes():
    for path in sorted(viewer.STUDIO.glob("*/studio_page/*/*.json")):
        yield "/%s%s" % (path.parts[-4], json.loads(path.read_text())["route"])


def addresses(found, first_record):
    """(route, address to open) pairs; the address is None when there is no record to show."""
    for route in found:
        if ":name" not in route:
            yield route, route
            continue
        page = route.split("/")[2]
        name = first_record(RECORDS[page], FILTERS.get(page, {}))
        yield route, name and route.replace(":name", urllib.parse.quote(name, safe=""))


def problems_of(errors, answers, overflow, text):
    """What is wrong with a page, in words. The check site runs no realtime server."""
    problems = [e for e in errors if "socket.io" not in e]
    problems += ["%s answered %s" % (url, status) for url, status in answers
                 if status >= 400 and "/api/" in url]
    if overflow > 1:
        problems.append("%dpx wider than the window" % overflow)
    if not text.strip():
        problems.append("nothing on the page")
    return problems


#: The pages clip and scroll inside their own containers, so the document never grows. Measure
#: the page-tall containers instead. A short scroller, such as tabs or a chart, is meant to scroll.
MEASURE = """() => {
  const tall = [document.documentElement, ...document.querySelectorAll("body *")].filter((e) =>
    e.clientHeight >= 0.8 * window.innerHeight &&
    (e === document.documentElement || getComputedStyle(e).overflowX !== "visible"))
  // A closed dialog leaves an empty layer over the window that ignores the pointer.
  const scrolls = tall.filter((e) => /auto|scroll/.test(getComputedStyle(e).overflowY) &&
    getComputedStyle(e).pointerEvents !== "none")
  // The root clips too, so the content column is the widest scroller with none inside it.
  const inner = scrolls.filter((e) => !scrolls.some((o) => o !== e && e.contains(o)))
  const main = inner.sort((a, b) => b.clientWidth - a.clientWidth)[0] || document.body
  return {
    overflow: Math.max(0, ...tall.map((e) => e.scrollWidth - e.clientWidth)),
    hidden: Math.max(0, ...scrolls.map((e) => e.scrollHeight - e.clientHeight)),
    text: main.innerText,
  }
}"""


def open_page(context, url, viewport, picture):
    page = context.new_page()
    page.set_viewport_size(viewport)
    errors, answers = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    # Chrome's text for a failed request has no address, so add it.
    page.on("console", lambda m: m.type == "error" and errors.append(
        "%s (%s)" % (m.text, m.location.get("url", ""))))
    page.on("response", lambda r: answers.append((r.url.split("?")[0], r.status)))
    # One stuck page must not lose the rest of the run.
    try:
        page.goto(url)
        page.wait_for_load_state("networkidle", timeout=viewer.MINUTE)
    except Exception as error:
        errors.append("did not finish loading: " + str(error).splitlines()[0])
    overflow, text = 0, "unmeasured"
    try:
        seen = page.evaluate(MEASURE)
        overflow, text = seen["overflow"], seen["text"]
        # Tall enough that nothing is left to scroll, so the picture shows the whole page.
        page.set_viewport_size(dict(viewport, height=viewport["height"] + seen["hidden"]))
        page.screenshot(path=str(picture), full_page=True)
    except Exception as error:
        errors.append("could not be pictured: " + str(error).splitlines()[0])
    found = problems_of(errors, answers, overflow, text)
    page.close()
    return found


def main(base, out):
    from playwright.sync_api import sync_playwright

    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    broken, unchecked = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or None,
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        # The server may only just have been started.
        probe = browser.new_context()
        viewer.wait_for_server(probe.request, base)
        probe.close()
        for width, viewport in WIDTHS.items():
            context = capture.sign_in(browser, base, "Administrator", os.environ["ADMIN_PASSWORD"])

            def first_record(doctype, filters):
                listed = context.request.get(
                    base + "/api/resource/" + doctype,
                    params={"limit_page_length": 1, "filters": json.dumps(filters)}).json()
                return listed["data"][0]["name"] if listed.get("data") else None

            for route, address in addresses(routes(), first_record):
                if not address:
                    unchecked.append(route)
                    continue
                name = route.strip("/").replace("/:name", "").replace("/", "-")
                found = open_page(context, base + address, viewport,
                                  out / ("%s-%s.png" % (width, name)))
                broken += ["%s %s: %s" % (width, route, p) for p in found]
            context.close()
        browser.close()
    for route in sorted(set(unchecked)):
        print("not checked, no record: " + route)
    if broken:
        raise AssertionError("Broken pages:\n" + "\n".join(broken))
    print("page shots PASS")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
