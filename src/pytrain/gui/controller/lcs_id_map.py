"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...controls.lcs_id_map import *

sys.modules[__name__] = importlib.import_module("...controls.lcs_id_map", __package__)
