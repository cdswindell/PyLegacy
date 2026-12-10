"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...controls.route_draft import *

sys.modules[__name__] = importlib.import_module("...controls.route_draft", __package__)
