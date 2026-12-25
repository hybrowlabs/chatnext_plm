# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What page_shots.py looks for on a rendered page besides plain breakage (#572)."""
import ui_rules

#: Layout faults a person would report, in words. Run once the whole page is in the window, so
#: that a bar kept at the bottom does not lie over the page.
LAYOUT = r"""() => {
  const found = []
  // The part of a box that its scrolling or clipping ancestors leave visible.
  const seen = (e, own = e.getBoundingClientRect()) => {
    const style = getComputedStyle(e)
    if (style.visibility === "hidden" || style.pointerEvents === "none") return null
    let box = {left: own.left, top: own.top, right: own.right, bottom: own.bottom}
    for (let up = e; up; up = up.parentElement) {
      const s = getComputedStyle(up)
      if (Number(s.opacity) === 0) return null
      if (up !== e && s.overflowX !== "visible") {
        const r = up.getBoundingClientRect()
        box = {left: Math.max(box.left, r.left), top: Math.max(box.top, r.top),
               right: Math.min(box.right, r.right), bottom: Math.min(box.bottom, r.bottom)}
      }
    }
    return box.right - box.left > 1 && box.bottom - box.top > 1 ? box : null
  }
  const named = (e) => (e.innerText || e.ariaLabel || e.placeholder || e.tagName)
    .trim().replace(/\s+/g, " ").slice(0, 40)

  const dates = new Set(document.body.innerText.match(/\b\d{4}-\d\d-\d\d\b/g))
  if (dates.size) found.push("raw date: " + [...dates].slice(0, 3).join(", "))

  const header = document.querySelector("header")
  if (header) {
    const parts = [...header.children].map((e) => seen(e)).filter(Boolean)
    if (parts.some((a) => parts.some((b) => a.top >= b.bottom - 1)))
      found.push("header wraps onto a second line")
  }

  for (const e of document.querySelectorAll("header *, h1, h2, h3, button, button *")) {
    const text = [...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim())
    if (!text || !seen(e)) continue
    for (let up = e; up && up !== document.body; up = up.parentElement) {
      const hides = /hidden|clip/.test(getComputedStyle(up).overflowX)
      if (hides && up.scrollWidth > up.clientWidth + 1) {
        found.push("text cut off: " + named(e))
        break
      }
      if (/^(BUTTON|HEADER)$/.test(up.tagName)) break
    }
  }

  // Lines of text and controls, each with what it belongs to.
  const things = [...document.querySelectorAll("button, a[href], input, select, textarea")]
    .map((e) => [e, seen(e)])
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (walker.nextNode()) {
    const parent = walker.currentNode.parentElement
    if (!walker.currentNode.data.trim() || /^(STYLE|SCRIPT|OPTION)$/.test(parent.tagName)) continue
    const range = document.createRange()
    range.selectNodeContents(walker.currentNode)
    for (const line of range.getClientRects()) things.push([parent, seen(parent, line)])
  }
  const shown = things.filter(([, box]) => box)
  shown.forEach(([a, p], i) => shown.slice(i + 1).forEach(([b, q]) => {
    if (a.contains(b) || b.contains(a)) return
    const wide = Math.min(p.right, q.right) - Math.max(p.left, q.left)
    const high = Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top)
    // The boxes of tightly set lines touch, so only a deeper overlap counts.
    if (wide > 2 && high > 0.35 * Math.min(p.bottom - p.top, q.bottom - q.top))
      found.push("overlap: " + named(a) + " / " + named(b))
  }))

  const bar = [...document.querySelectorAll("#app div")].find((e) => {
    const s = getComputedStyle(e)
    return s.position === "fixed" && s.bottom === "0px" && e.querySelector("button") && seen(e)
  })
  const tabs = bar ? [...bar.querySelectorAll("button")].map((e) => e.ariaLabel) : []
  return {faults: [...new Set(found)], tabs}
}"""

#: One page per fault, on which LAYOUT must find it, and a good page. They are opened before the
#: site's pages, so a rule that has stopped working fails the run instead of passing everything.
SAMPLES = {
    "raw date": "<p>Due 2026-12-24</p>",
    "header wraps": """<header style="display:flex;flex-wrap:wrap"><b style="width:80%">Parts</b>
        <button style="width:60%">New part</button></header>""",
    "text cut off": """<button style="width:60px;overflow:hidden;white-space:nowrap">
        Confirm I have revision C</button>""",
    "overlap": """<button>Approve</button>
        <button style="position:relative;left:-30px">Reject</button>""",
    "overlap: PN-0001": """<p style="margin:0">PN-0001</p><p style="margin:-14px 0">Changed</p>""",
    None: """<header style="display:flex"><b>ECO-2026-00001</b><button>New part</button></header>
        <p>Due 24 Dec</p><a href="#">Bracket</a>""",
}

#: The bottom bar of each role in docs/design/mockups; the administrator has no mock-up.
#: A role with one page has no bar.
TABS = {
    "engineer": ["My work", "Parts", "Changes", "Documents"],
    "approver": ["To review", "Decided", "Library"],
    "manager": ["Today", "Stuck", "Schedule", "Sync", "Library"],
    "doccontrol": ["Documents", "Shares", "Check-outs", "Library"],
    "planner": ["Changes", "Work orders", "Upcoming", "Library"],
    "viewer": ["Search", "Library"],
    "supplier": [],
    "quality": ["To review", "Decided", "Library"],
    "admin": ["Admin", "Library"],
}


def check_samples(page):
    """Fail unless LAYOUT finds the fault of every sample, and nothing on the good one."""
    for fault, html in SAMPLES.items():
        page.set_content(html)
        faults = page.evaluate(LAYOUT)["faults"]
        if [f for f in faults if not fault or fault not in f] or bool(faults) != bool(fault):
            raise AssertionError("The layout check answers %s for the sample %r" % (faults, fault))


def tab_faults(who, tabs):
    """How the bottom bar of a role differs from its mock-up."""
    found = ["the %s's tabs lack %s" % (who, t) for t in TABS[who] if t not in tabs]
    found += ["the %s's tabs have %s, which the mock-up has not" % (who, t)
              for t in tabs if t not in TABS[who]]
    if len(tabs) > 5:
        found.append("the %s has %d tabs, at most 5" % (who, len(tabs)))
    return found


def news(found, known=None):
    """What to fail on: faults not in ui_known_failures.json, and lines there that are fixed."""
    known = ui_rules.load_known() if known is None else known
    new, fixed = ui_rules.compare([("phone-tabs", f) for f in found], known, ("phone-tabs",))
    return [what for _rule, what in new] + [
        "fixed, so delete it from %s: %s" % (ui_rules.KNOWN.name, what) for _rule, what in fixed]
