#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

"""Policy for in-place PyTrain updates managed by external packaging."""

import hashlib
import os
from pathlib import Path
import logging
import sys

log = logging.getLogger(__name__)


def self_update_disabled() -> bool:
    """True when the distributor, rather than PyTrain, owns application updates."""
    return os.environ.get("PYTRAIN_DISABLE_SELF_UPDATE", "").lower() in {"1", "true", "yes", "on"}


def startup_update_receipt() -> Path:
    """Identify the app/environment, so independent applications do not share attempts."""
    identity = "\0".join((str(Path(sys.argv[0]).absolute()), sys.executable, str(Path.cwd())))
    key = hashlib.sha256(identity.encode()).hexdigest()
    return Path.home() / ".cache" / "pytrain" / "startup-updates" / key


def consume_startup_update_attempt() -> bool:
    """Consume one update/relaunch handoff, including service-managed restarts."""
    try:
        startup_update_receipt().unlink()
    except FileNotFoundError:
        return False
    except OSError:
        log.warning(
            "Cannot clear the startup update receipt; continuing without another automatic update", exc_info=True
        )
    return True


def record_startup_update_attempt() -> bool:
    """Persist before updating; an unwritable receipt must never create an update loop."""
    try:
        receipt = startup_update_receipt()
        receipt.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        receipt.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        log.warning("Startup update receipt already exists or is unavailable; continuing with the installed client")
        return False
    except OSError:
        log.warning("Cannot record the startup update attempt; continuing with the installed client", exc_info=True)
        return False
    return True
