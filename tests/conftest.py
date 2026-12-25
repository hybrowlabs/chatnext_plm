# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import os
import sys
import types

import pytest

# Make the repository root importable without installing the app.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

STUBBED = ("chatnext_plm", "frappe", "erpnext")


def _loaded():
    """{name: (module, the modules set as attributes on it)} for the app and the stand-ins."""
    return {name: (module, {k: v for k, v in vars(module).items() if isinstance(v, types.ModuleType)})
            for name, module in sys.modules.items()
            if name.split(".")[0] in STUBBED and isinstance(module, types.ModuleType)}


@pytest.fixture(autouse=True)
def _own_modules():
    """Undo what a test loads: an app module keeps the stand-in frappe it was imported with."""
    before = _loaded()
    yield
    for name in _loaded().keys() - before.keys():
        del sys.modules[name]
    for name, (module, attributes) in before.items():
        sys.modules[name] = module
        for key in [k for k, v in vars(module).items() if isinstance(v, types.ModuleType) and k not in attributes]:
            delattr(module, key)
        vars(module).update(attributes)
