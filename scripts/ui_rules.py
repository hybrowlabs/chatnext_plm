# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Fail when a generated page breaks a layout rule the product owner has set (#572).

A failure that predates its rule is listed in ``ui_known_failures.json``, by rule.
The list may only shrink: fix the page, then delete its line.
"""
import itertools
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGES = ROOT / "studio" / "plm" / "studio_page"
KNOWN = ROOT / "scripts" / "ui_known_failures.json"

MAX_HEADER_ACTIONS = 2
HEADINGS = ("text-lg", "text-xl", "text-2xl")
MENUS = ("Popover", "Dropdown")
SIDE_BAR = ("SidebarHeader", "SidebarLabel", "SidebarItem")
#: Stored dates and times. The APIs send a worded field beside each for the screens.
STORED_DATE = re.compile(r"\.(released_on|effective_date|submitted_on|decided_on|acknowledged_on|"
                         r"timestamp|creation|modified)\b")

#: Header actions the server never offers together, which the page's conditions do not show.
ONE_AT_A_TIME = {
    "plm-part": {"New revision", "Raise change"},  # a Released part; a Draft one
    "plm-request": {"Submit for Review", "Approve"},  # a Draft request; a Submitted one
    "plm-setup": {"Next: choose a setup", "Save and continue", "Next: invite people",
                  "{{ invite.data?.may_invite && !invite.data.mail_ready ? "
                  "'Create users and continue' : 'Invite and continue' }}",
                  "Finish setup"},  # one for each step
}

MESSAGES = {
    "layout": "build the page with shell()",
    "back-button": "use breadcrumbs instead of a Back button",
    "hint": "drop the sentence under the header",
    "header-primary": "keep one primary action in the header",
    "header-actions": "show at most %d actions in the header; move the rest to a Dropdown" % MAX_HEADER_ACTIONS,
    "side-bar": "build the side bar from the Studio Sidebar components",
    "raw-date": "show the worded date the API sends, not the stored one",
    "repeated-heading": "show each heading once",
}


def _children(block):
    yield from block.get("children") or []
    for slot in (block.get("componentSlots") or {}).values():
        content = slot.get("slotContent")
        yield from content if isinstance(content, list) else []


def walk(block, shown=()):
    """(block, conditions) for a block and all below it, with every condition that shows it."""
    condition = block.get("visibilityCondition")
    shown = (*shown, condition) if condition else shown
    yield block, shown
    for child in _children(block):
        yield from walk(child, shown)


def _prop(block, name):
    value = (block.get("componentProps") or {}).get(name)
    return value if isinstance(value, str) else ""


def _header_and_body(page):
    """The header and the page body, which is the block after it; found by place, not by name."""
    for block, _shown in walk(page["blocks"][0]):
        siblings = block.get("children") or []
        for header, body in zip(siblings, siblings[1:]):
            if header["componentName"] == "header":
                return header, body
    return None, None


def _buttons(block):
    return [b for b, _shown in walk(block) if b["componentName"] == "Button"]


def _label(button):
    return _prop(button, "label") or _prop(button, "icon")


def _opposite(condition):
    if " === " in condition:
        return condition.replace(" === ", " !== ")
    if " !== " in condition:
        return condition.replace(" !== ", " === ")
    return condition[1:] if condition.startswith("!") else "!" + condition


def _parts(shown):
    """The conditions joined by && that must all hold; one with || or brackets stays whole."""
    return {part for condition in shown
            for part in ([condition] if "||" in condition or "(" in condition else condition.split(" && "))}


def together(first, second):
    """Whether two blocks can be on the screen at once, going by their conditions."""
    second = _parts(second)
    return not any(_opposite(part) in second for part in _parts(first))


def _most_at_once(blocks, apart=frozenset()):
    """The largest group of (block, conditions) that can all show together.

    At most one of the labels in ``apart`` is in it.
    """
    for size in range(len(blocks), 0, -1):
        for group in itertools.combinations(blocks, size):
            if sum(_label(b) in apart for b, _shown in group) < 2 and all(
                    together(a[1], b[1]) for a, b in itertools.combinations(group, 2)):
                return [b for b, _shown in group]
    return []


def back_button(page):
    return [_label(b) for b in _buttons(page["blocks"][0])
            if re.match(r"back\b", _prop(b, "label"), re.I)
            or "arrow-left" in json.dumps(b.get("componentProps") or {})]


def hint(page):
    """A fixed sentence that opens the page body. One shown only in some state is a message."""
    _head, block = _header_and_body(page)
    while block and block["componentName"] == "div" and block.get("children"):
        block = block["children"][0]
        if block.get("visibilityCondition"):
            return []
    text = _prop(block or {}, "text")
    return [text] if "{{" not in text and len(text.split()) > 3 else []


def _in_view(block, shown=()):
    """walk() without what a desktop hides until asked: menus, and blocks made for phones."""
    if block["componentName"] in MENUS or (block.get("baseStyles") or {}).get("display") == "none":
        return
    condition = block.get("visibilityCondition")
    shown = (*shown, condition) if condition else shown
    yield block, shown
    for child in _children(block):
        yield from _in_view(child, shown)


def _header(page, keep=lambda button: True):
    header, _body = _header_and_body(page)
    buttons = [(b, shown) for b, shown in _in_view(header or {"componentName": "div"})
               if b["componentName"] == "Button" and keep(b)]
    return _most_at_once(buttons, ONE_AT_A_TIME.get(page["page_name"], frozenset()))


def header_primary(page):
    solid = _header(page, lambda b: _prop(b, "variant") == "solid")
    return [", ".join(map(_label, solid))] if len(solid) > 1 else []


def header_actions(page):
    buttons = _header(page)
    return [", ".join(map(_label, buttons))] if len(buttons) > MAX_HEADER_ACTIONS else []


def side_bar(page):
    bars = [b for b, _ in walk(page["blocks"][0]) if b["componentName"] == "Sidebar"]
    if len(bars) != 1:
        return ["%d Sidebar components" % len(bars)]
    inside = {b["componentName"] for b, _ in walk(bars[0])}
    return ["no %s" % name for name in SIDE_BAR if name not in inside] + (
        ["a Button in the Sidebar"] if "Button" in inside else [])


def raw_date(page):
    return [value for b, _ in walk(page["blocks"][0])
            for value in (b.get("componentProps") or {}).values() if isinstance(value, str)
            and any(STORED_DATE.search(binding) for binding in re.findall(r"\{\{(.*?)\}\}", value, re.S))]


def repeated_heading(page):
    """A heading shown twice. One bound to its row differs from row to row."""
    seen = {}
    for b, shown in walk(page["blocks"][0]):
        text = _prop(b, "text")
        if b["componentName"] == "TextBlock" and _prop(b, "fontSize") in HEADINGS and text and "dataItem" not in text:
            seen.setdefault(text, []).append((b, shown))
    return [text for text, blocks in seen.items() if len(_most_at_once(blocks)) > 1]


def layout(page):
    """The header rules find nothing on a page without a header, so that is a failure too."""
    return [] if _header_and_body(page)[0] else ["no header above the page body"]


RULES = {
    "layout": layout,
    "back-button": back_button,
    "hint": hint,
    "header-primary": header_primary,
    "header-actions": header_actions,
    "side-bar": side_bar,
    "raw-date": raw_date,
    "repeated-heading": repeated_heading,
}


def check_page(page):
    """[(rule, "page: what")] for one Studio page."""
    return [(rule, "%s: %s" % (page["page_name"], what))
            for rule, check in RULES.items() for what in check(page)]


def load_known(path=KNOWN):
    """{rule: ["page: what"]} of the failures that predate their rule."""
    return json.loads(pathlib.Path(path).read_text())


def compare(found, known, rules):
    """(new failures, listed ones that are fixed), looking only at these rules."""
    listed = {(rule, what) for rule in rules for what in known.get(rule, [])}
    return sorted(set(found) - listed), sorted(listed - set(found))


def grown(before, now):
    """Entries added to a rule that was already listed. A new rule may bring its own list."""
    return sorted((rule, what) for rule in now if rule in before
                  for what in set(now[rule]) - set(before[rule]))


def main(pages=PAGES, known=KNOWN):
    found = [finding for path in sorted(pathlib.Path(pages).glob("*/*.json"))
             for finding in check_page(json.loads(path.read_text()))]
    new, fixed = compare(found, load_known(known), RULES)
    for rule, what in new:
        print("%s: %s: %s" % (rule, what, MESSAGES[rule]))
    for rule, what in fixed:
        print("%s: %s: fixed, so delete it from %s" % (rule, what, pathlib.Path(known).name))
    print("ui rules: %d finding(s)" % len(new + fixed))
    return 1 if new or fixed else 0


if __name__ == "__main__":
    sys.exit(main())
