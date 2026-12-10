"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...accessories.configured_accessory import *

sys.modules[__name__] = importlib.import_module("...accessories.configured_accessory", __package__)
