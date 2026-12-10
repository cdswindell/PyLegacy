# SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only
"""Shared presentation resources supplied by the core distribution."""

from pathlib import Path


def gui_resource(relative_name: str) -> Path:
    """Locate a bundled image or font independently of the GUI checkout."""
    resource = Path(__file__).resolve().parent / "gui" / relative_name
    if not resource.is_file():
        raise FileNotFoundError(f"Missing PyTrain resource: {relative_name}")
    return resource
