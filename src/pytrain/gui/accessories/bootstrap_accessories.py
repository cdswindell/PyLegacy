"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...accessories.bootstrap_accessories import *

sys.modules[__name__] = importlib.import_module("...accessories.bootstrap_accessories", __package__)
