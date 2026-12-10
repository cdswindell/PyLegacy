# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...accessories.accessory_registry import (
    AccessoryDefinition as AccessoryDefinition,
    AccessoryRegistry as AccessoryRegistry,
    AccessoryState as AccessoryState,
    AccessoryStateBinding as AccessoryStateBinding,
    AccessoryType as AccessoryType,
    AccessoryTypeSpec as AccessoryTypeSpec,
    AnalogInputSpec as AnalogInputSpec,
    Callable as Callable,
    CommandDefEnum as CommandDefEnum,
    DEFAULT_OPERATION_REPEAT_MS as DEFAULT_OPERATION_REPEAT_MS,
    DEFAULT_PULSE_DURATION_MS as DEFAULT_PULSE_DURATION_MS,
    Enum as Enum,
    InputOrientation as InputOrientation,
    Mixins as Mixins,
    OperationAssets as OperationAssets,
    OperationSpec as OperationSpec,
    PortBehavior as PortBehavior,
    RLock as RLock,
    TMCC1AuxCommandEnum as TMCC1AuxCommandEnum,
    VariantSpec as VariantSpec,
    _NORM_TOKEN_RE as _NORM_TOKEN_RE,
    _variant_norm as _variant_norm,
    dataclass as dataclass,
    log as log,
    logging as logging,
    re as re,
    singleton as singleton,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...accessories.accessory_registry", __package__)
