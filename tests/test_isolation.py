# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""A test never gets an app module that an earlier test loaded (#715).

Plain functions, because conftest.py gives this only to pytest. Each test loads the
module with a stand-in of its own and cleans nothing up, so they pass in either order.
"""

import importlib
import sys

from tests.fake_frappe import FakeFrappe


def _load_leaves_nothing_old():
    frappe = sys.modules["frappe"] = FakeFrappe()
    assert importlib.import_module("chatnext_plm.extensions").frappe is frappe


def test_one_load():
    _load_leaves_nothing_old()


def test_another_load():
    _load_leaves_nothing_old()
