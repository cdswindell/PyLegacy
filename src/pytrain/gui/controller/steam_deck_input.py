"""Compatibility import for the GUI-independent core module."""

import importlib
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...controls.steam_deck_input import *

sys.modules[__name__] = importlib.import_module("...controls.steam_deck_input", __package__)
