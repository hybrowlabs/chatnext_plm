# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A new site gets the default PLM CAD Settings at install. Give them to the sites that already have the app."""

from chatnext_plm.cad.install import fill_settings


def execute():
    fill_settings()
