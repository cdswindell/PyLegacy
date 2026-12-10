"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ....accessories.defs.__init__ import *

sys.modules[__name__] = importlib.import_module("....accessories.defs.__init__", __package__)
