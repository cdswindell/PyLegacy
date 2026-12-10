# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only

"""Compatibility exports for the GUI-independent core module."""

import importlib as _compat_importlib
import sys as _compat_sys

from ...controls.route_draft import (
    BaseReq as BaseReq,
    Callable as Callable,
    Iterable as Iterable,
    LEFT_OUT_SWITCH as LEFT_OUT_SWITCH,
    PdiCommand as PdiCommand,
    RIGHT_OUT_SWITCH as RIGHT_OUT_SWITCH,
    RouteComponent as RouteComponent,
    RouteData as RouteData,
    RouteDraft as RouteDraft,
    RouteLookup as RouteLookup,
    RouteState as RouteState,
    cast as cast,
)

_compat_sys.modules[__name__] = _compat_importlib.import_module("...controls.route_draft", __package__)
