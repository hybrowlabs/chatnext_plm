# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Which sample records can go, and in which order. Framework-free.

A record is a (doctype, name) pair. ``uses`` maps a sample record to the records that point at it.
``contents`` maps a sample record to the company records that it names itself.
"""


def kept(samples, uses, contents=None):
    """{sample record: the record that needs it or is in it}, for each one that has to stay.

    A company record keeps the sample it uses, and the sample that somebody put it in. That sample then
    keeps the samples it uses itself.
    """
    found = {}
    waiting = [(target, user) for target, users in uses.items() for user in users if user not in samples]
    waiting += [(holder, record) for holder, records in (contents or {}).items() for record in records]
    while waiting:
        target, user = waiting.pop(0)
        if target in found:
            continue
        found[target] = user
        waiting += [(other, target) for other, users in uses.items() if target in users]
    return found


def removal_order(samples, uses):
    """The samples with every user before what it uses. Records that use each other come in any order."""
    order, seen = [], set()
    for start in sorted(samples):
        # A stack instead of recursion: a chain of BOMs can be deep.
        stack = [(start, False)]
        while stack:
            record, users_done = stack.pop()
            if users_done:
                order.append(record)
            elif record not in seen:
                seen.add(record)
                stack.append((record, True))
                stack += [(user, False) for user in sorted(uses.get(record, ())) if user in samples]
    return order
