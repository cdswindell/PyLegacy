"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...accessories.accessory_type import *

sys.modules[__name__] = importlib.import_module("...accessories.accessory_type", __package__)
