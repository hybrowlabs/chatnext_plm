# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""How texts show a quantity."""


def quantity(value):
    """The number in full, without trailing zeros. "%g" would show 1500000 as 1.5e+06."""
    return ("%.6f" % value).rstrip("0").rstrip(".")
