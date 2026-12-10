# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...accessories.configured_accessory import (
    AccessoryRegistry as AccessoryRegistry,
    AccessoryType as AccessoryType,
    Any as Any,
    ConfigVerificationResult as ConfigVerificationResult,
    ConfiguredAccessory as ConfiguredAccessory,
    ConfiguredAccessorySet as ConfiguredAccessorySet,
    DEFAULT_CONFIG_CACHE_DIR as DEFAULT_CONFIG_CACHE_DIR,
    DEFAULT_CONFIG_FILE as DEFAULT_CONFIG_FILE,
    GuiCtorSpec as GuiCtorSpec,
    Mapping as Mapping,
    OperationAssets as OperationAssets,
    Path as Path,
    TYPE_CHECKING as TYPE_CHECKING,
    _filter_kwargs_for_ctor as _filter_kwargs_for_ctor,
    cache_directory as cache_directory,
    cast as cast,
    dataclass as dataclass,
    inspect as inspect,
    instantiate_gui as instantiate_gui,
    json as json,
    log as log,
    logging as logging,
    singleton as singleton,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...accessories.configured_accessory", __package__)
