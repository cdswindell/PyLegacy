# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Tk accessory interfaces; shared definitions live in ``pytrain.accessories``.

The retired metadata import paths below are compatibility aliases only. They
resolve to the authoritative modules without maintaining duplicate source files.
New code must import metadata from ``pytrain.accessories`` directly.
"""

from importlib import import_module as _import_module
from pkgutil import iter_modules as _iter_modules
import sys as _sys


def _install_legacy_metadata_aliases() -> None:
    for name in ("accessory_registry", "accessory_type", "bootstrap_accessories", "config", "configured_accessory"):
        module = _import_module(f"...accessories.{name}", __name__)
        _sys.modules[f"{__name__}.{name}"] = module
        globals()[name] = module

    definitions = _import_module("...accessories.defs", __name__)
    _sys.modules[f"{__name__}.defs"] = definitions
    _sys.modules[f"{__name__}.defs.__init__"] = definitions
    globals()["defs"] = definitions
    for entry in _iter_modules(definitions.__path__):
        if not entry.ispkg:
            module = _import_module(f"{definitions.__name__}.{entry.name}")
            _sys.modules[f"{__name__}.defs.{entry.name}"] = module


_install_legacy_metadata_aliases()
del _install_legacy_metadata_aliases
