#!/usr/bin/env python3
#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Run validation directly from a checkout without requiring an installed package."""

import sys
from pathlib import Path

# A directly executed script starts with cli/, rather than the repository root,
# on sys.path. Select this checkout's source tree before importing the command.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pytrain.cli.validate import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
