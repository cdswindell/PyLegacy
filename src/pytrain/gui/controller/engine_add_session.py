"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...controls.engine_add_session import *

sys.modules[__name__] = importlib.import_module("...controls.engine_add_session", __package__)
