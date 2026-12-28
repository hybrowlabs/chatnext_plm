# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Which stored files belong to one assembly or drawing."""


def follow(top, below):
    """Return (nodes from the top down, names of the files that are needed in two versions).

    A node has at least `file` and `saved_on`. `below(nodes)` gives the nodes that these use. SolidWorks
    cannot open two versions of one file name together, so the version that was stored last is taken.
    """
    chosen, twice = {top["file"]: top}, set()
    while True:
        found, settled = _walk(top, below, chosen, twice)
        if settled:
            return found, twice & {node["file"] for node in found}


def _walk(top, below, chosen, twice):
    """One walk with the versions chosen so far. A newer version can use other files, so walk again."""
    found, level, settled = {top["file"]: top}, [top], True
    while level:
        following = []
        for node in below(level):
            name = node["file"]
            if name == top["file"]:
                continue
            best = chosen.setdefault(name, node)
            if not _same(node, best):
                twice.add(name)
                if _age(node) > _age(best):
                    chosen[name] = best = node
                    settled = settled and name not in found
            if name not in found:
                found[name] = best
                following.append(best)
        level = following
    return list(found.values()), settled


def _same(one, other):
    return (one["document"], one["version"]) == (other["document"], other["version"])


def _age(node):
    return str(node["saved_on"] or ""), node["version"]
