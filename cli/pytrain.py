#!/usr/bin/env python3
#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
import sys
from pathlib import Path

# Prefer the source package over this directory's pytrain.py, including when
# generated service launchers set PYTHONPATH to the checkout root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pytrain.cli.pytrain import PyTrain  # noqa: E402

if __name__ == "__main__":
    PyTrain()
