"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...controls.ui_bindings import *

sys.modules[__name__] = importlib.import_module("...controls.ui_bindings", __package__)
