"""Compatibility import for the GUI-independent accessory configuration."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...accessories.config import *

sys.modules[__name__] = importlib.import_module("...accessories.config", __package__)
