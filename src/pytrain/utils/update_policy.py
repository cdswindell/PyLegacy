#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Policy for in-place PyTrain updates managed by external packaging."""

import os


def self_update_disabled() -> bool:
    """True when the distributor, rather than PyTrain, owns application updates."""
    return os.environ.get("PYTRAIN_DISABLE_SELF_UPDATE", "").lower() in {"1", "true", "yes", "on"}
