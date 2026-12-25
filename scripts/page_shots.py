# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Open every page of the app at desktop and phone width, save a picture of each, and fail
on the broken ones: a script error, a call that answers an error, sideways scrolling, an
empty page or a layout fault (layout_check.py). The pictures are for comparing with docs/design/mockups/screens.

    ADMIN_PASSWORD=... python page_shots.py http://127.0.0.1:8899 OUT_DIR
    FLOW_PASSWORD=... python page_shots.py http://127.0.0.1:8899 OUT_DIR --roles

Pages are opened as Administrator, so this does not check who may see what. A page of one
record shows the first record the site has; without one the check fails.
With --roles it opens each role's own home as the user bench_flows.setup makes for it, and
compares the phone's bottom bar with the mock-up. The supplier also opens the part shared with them.
"""
import json
import os
import pathlib
import sys
import urllib.parse

import capture_screens as capture
import layout_check
import viewer_check as viewer

WIDTHS = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
#: First part of a page's route to the DocType its `:name` is a record of.
RECORDS = {
    **dict.fromkeys(("part", "shared-part", "edit-part", "new-change", "add-document"),
                    "PLM Item Revision"),
    **dict.fromkeys(("bom", "compare"), "PLM BOM"),
    **dict.fromkeys(("change", "release", "impact", "review"), "PLM ECO"),
    **dict.fromkeys(("document", "document-release"), "PLM Document"),
    "request": "PLM ECR",
}
#: Which of them a page is for, when not all. The states are persona.ECO_OPEN_STATES; this
#: script cannot import the app.
FILTERS = {"impact": {"state": ["in", ["Submitted", "In Approval", "Approved"]]},
           "compare": {"state": "Draft"}, "bom": {"state": "Draft"},
           "new-change": {"state": "Draft", "previous_revision": ["is", "not set"]}}
#: The field that holds a page's `:name`, when it is not the record's own name.
FIELDS = {"PLM BOM": "item_revision"}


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
    overflow, text, layout = 0, "unmeasured", {"faults": [], "tabs": []}
    try:
        seen = page.evaluate(MEASURE)
        overflow, text = seen["overflow"], seen["text"]
        # Tall enough that nothing is left to scroll, so the picture shows the whole page.
        page.set_viewport_size(dict(viewport, height=viewport["height"] + seen["hidden"]))
        page.wait_for_timeout(300)  # charts and lists follow the new height
        layout = page.evaluate(layout_check.LAYOUT)
        page.screenshot(path=str(picture), full_page=True)
    except Exception as error:
        errors.append("could not be pictured: " + str(error).splitlines()[0])
    found = problems_of(errors, answers, overflow, text) + layout["faults"]
    page.close()
    return found, layout["tabs"]


def every_page(browser, base, out):
    """Each page at each width as Administrator; the faults found."""
    broken, unchecked = [], set()
    for width, viewport in WIDTHS.items():
        context = capture.sign_in(browser, base, "Administrator", os.environ["ADMIN_PASSWORD"])

        def first_record(doctype, filters):
            field = FIELDS.get(doctype, "name")
            listed = context.request.get(
                base + "/api/resource/" + doctype,
                params={"limit_page_length": 1, "fields": json.dumps([field]),
                        "filters": json.dumps(filters)}).json()
            return listed["data"][0][field] if listed.get("data") else None

        for route, address in addresses(routes(), first_record):
            if not address:
                unchecked.add(route)
                continue
            name = route.strip("/").replace("/:name", "").replace("/", "-")
            found, _tabs = open_page(context, base + address, viewport,
                                     out / ("%s-%s.png" % (width, name)))
            broken += ["%s %s: %s" % (width, route, p) for p in found]
        context.close()
    return broken + ["%s: the site has no record to open" % route for route in sorted(unchecked)]


def pages_of(who, request, base):
    """Picture name to address of the pages a role's own user opens: the home, and for the
    supplier the part shared with them, which Administrator cannot see."""
    pages = {who: "/plm/" + who}
    if who == "supplier":
        shared = request.get(
            base + "/api/method/chatnext_plm.api.supplier.get_shared_parts").json()["message"]
        if not shared:
            raise AssertionError("No part is shared with the supplier of the check")
        pages["supplier-shared-part"] = "/plm/shared-part/" + urllib.parse.quote(
            shared[0]["name"], safe="")
    return pages


def role_homes(browser, base, out):
    """Each role's own pages at each width as a user with that role only; the faults found."""
    broken, tabs_found = [], []
    for who in layout_check.TABS:
        context = capture.sign_in(browser, base, "gate-%s@example.com" % who,
                                  os.environ["FLOW_PASSWORD"])
        pages = pages_of(who, context.request, base)
        for width, viewport in WIDTHS.items():
            for name, address in pages.items():
                found, tabs = open_page(context, base + address, viewport,
                                        out / ("%s-as-%s.png" % (width, name)))
                broken += ["%s %s as the %s: %s" % (width, address, who, p) for p in found]
                if width == "phone" and name == who:
                    tabs_found += layout_check.tab_faults(who, tabs)
        context.close()
    return broken + layout_check.news(tabs_found)


def main(base, out, *options):
    from playwright.sync_api import sync_playwright

    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or None,
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        # The server may only just have been started.
        probe = browser.new_context()
        viewer.wait_for_server(probe.request, base)
        layout_check.check_samples(probe.new_page())
        probe.close()
        broken = (role_homes if "--roles" in options else every_page)(browser, base, out)
        browser.close()
    if broken:
        raise AssertionError("Broken pages:\n" + "\n".join(broken))
    print("page shots PASS")


if __name__ == "__main__":
    main(*sys.argv[1:])
