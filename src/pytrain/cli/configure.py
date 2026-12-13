#!/usr/bin/env python3
#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from ..accessories.config_catalog import AccessoryConfigCatalog
from ..accessories.accessory_registry import AccessoryRegistry, PortBehavior
from ..accessories.accessory_type import AccessoryType
from ..accessories.configured_accessory import DEFAULT_CONFIG_FILE
from ..utils.path_utils import cache_directory


def _clean_accessory_list(
    raw: Any,
    *,
    registry: AccessoryRegistry | None = None,
    validate_variants: bool = False,
    fix_variants: bool = False,
    drop_unknown_keys: bool = False,
) -> tuple[list[dict[str, Any]], list[tuple[Any, str]]]:
    """
    Validate and normalize a raw "accessories" list.

    Returns:
      kept: list of normalized dict entries
      removed: list of (original_entry, reason)

    Rules:
      - entry must be a dict
      - must have: gui (str), type (str), variant (str), instance_id (str)
      - optional: tmcc_ids (dict[str, int-like]), tmcc_id (int-like), display_name (str)
      - if drop_unknown_keys=True, unknown keys are removed from kept entries

    Variant validation:
      - if validate_variants=True, (type, variant) is validated against AccessoryRegistry
      - aliases/non-canonical variant names are resolved via registry.resolve_variant_key(...)
      - if fix_variants=True, the JSON variant value is rewritten to the resolved canonical key
    """
    if raw is None:
        return [], []

    if isinstance(raw, dict):
        # tolerate people passing the full payload dict
        raw = raw.get("accessories", [])

    if not isinstance(raw, list):
        return [], [(raw, "accessories is not a list")]

    required_str = ("gui", "type", "variant", "instance_id")
    optional_keys = {"tmcc_ids", "tmcc_id", "display_name"}

    kept: list[dict[str, Any]] = []
    removed: list[tuple[Any, str]] = []

    for entry in raw:
        original = entry

        if not isinstance(entry, dict):
            removed.append((original, "entry is not a dict"))
            continue

        # Required string fields
        missing = [k for k in required_str if k not in entry]
        if missing:
            removed.append((original, f"missing required field(s): {', '.join(missing)}"))
            continue

        bad = [k for k in required_str if not isinstance(entry.get(k), str) or not entry.get(k).strip()]
        if bad:
            removed.append((original, f"required field(s) must be non-empty strings: {', '.join(bad)}"))
            continue

        normalized: dict[str, Any] = {k: str(entry[k]).strip() for k in required_str}

        # Optional display_name
        if "display_name" in entry:
            dn = entry["display_name"]
            if dn is None:
                pass
            elif isinstance(dn, str):
                dn2 = dn.strip()
                if dn2:
                    normalized["display_name"] = dn2
            else:
                removed.append((original, "display_name must be a string (or omitted)"))
                continue

        # Optional tmcc_id (overall)
        if "tmcc_id" in entry:
            tid = entry["tmcc_id"]
            if tid is None:
                pass
            else:
                try:
                    normalized["tmcc_id"] = int(tid)
                except (TypeError, ValueError):
                    removed.append((original, "tmcc_id must be int-like"))
                    continue

        # Optional tmcc_ids (per-op)
        if "tmcc_ids" in entry:
            tids = entry["tmcc_ids"]
            if tids is None:
                pass
            elif not isinstance(tids, dict):
                removed.append((original, "tmcc_ids must be a dict (or omitted)"))
                continue
            else:
                out_ids: dict[str, int] = {}
                ok = True
                for k, v in tids.items():
                    if k is None:
                        ok = False
                        break
                    k2 = str(k).strip()
                    if not k2:
                        ok = False
                        break
                    try:
                        out_ids[k2] = int(v)
                    except (TypeError, ValueError):
                        ok = False
                        break

                if not ok:
                    removed.append((original, "tmcc_ids must map non-empty keys to int-like values"))
                    continue

                if out_ids:
                    normalized["tmcc_ids"] = out_ids

        # Variant validation + canonicalization
        if validate_variants:
            try:
                acc_type = AccessoryType[normalized["type"].strip().upper()]
            except KeyError:
                removed.append((original, f"unknown type {normalized['type']!r}"))
                continue

            if registry is None:
                removed.append((original, "internal error: registry not provided for variant validation"))
                continue

            try:
                resolved_key = registry.resolve_variant_key(acc_type, normalized["variant"])
            except ValueError as e:
                # resolve_variant_key should raise ValueError with a good message
                removed.append((original, str(e)))
                continue

            if fix_variants and resolved_key != normalized["variant"]:
                normalized["variant"] = resolved_key

        # Operation identifier validation (tmcc_ids keys)
        acc_type = AccessoryType[normalized["type"].strip().upper()]
        spec = registry.get_spec(acc_type)
        invalid_address = False
        for field in getattr(spec, "optional_addresses", ()):
            if field.key in entry:
                value = entry[field.key]
                if type(value) is not int or not 1 <= value <= 99:
                    removed.append((original, f"{field.key} must be an integer between 1 and 99"))
                    invalid_address = True
                    break
                normalized[field.key] = value
        if invalid_address:
            continue

        if getattr(spec, "presentation", "operations") == "launch_pad":
            if (
                isinstance(entry.get("tmcc_id"), bool)
                or type(normalized.get("tmcc_id")) is not int
                or not 1 <= normalized["tmcc_id"] <= 99
            ):
                removed.append((original, "Launch Pad tmcc_id must be between 1 and 99"))
                continue

        allowed_ops = {op.key for op in spec.operations if op.behavior != PortBehavior.COMMAND}

        tmcc_ids_norm = normalized.get("tmcc_ids")
        if tmcc_ids_norm is not None:
            # tmcc_ids_norm should already be a dict[str, int] at this point
            bad_ops = [k for k in tmcc_ids_norm.keys() if k not in allowed_ops]
            if bad_ops:
                bad_list = ", ".join(repr(k) for k in bad_ops)
                removed.append((original, f"unknown operation id(s) {bad_list} for type {acc_type.name}"))
                continue

        # Optionally drop unknown keys
        if not drop_unknown_keys:
            for k, v in entry.items():
                if k in normalized:
                    continue
                if k in optional_keys:
                    continue
                normalized[k] = v

        kept.append(normalized)

    return kept, removed


# -----------------------------------------------------------------------------
# Small helpers
# -----------------------------------------------------------------------------


def _norm(s: str) -> str:
    return " ".join(str(s).strip().lower().split())


def _ask(prompt: str, *, default: str | None = None) -> str:
    if default is None:
        s = input(f"{prompt}: ").strip()
    else:
        s = input(f"{prompt} [{default}]: ").strip()
        if not s:
            s = default
    return s


def _ask_int(
    prompt: str, *, default: int | None = None, min_value: int | None = 1, max_value: int | None = 98
) -> int | None:
    while True:
        s = _ask(prompt, default=str(default) if default is not None else None)
        try:
            v = int(s)
            if min_value is not None and v < min_value:
                print(f"  Please enter an integer between {min_value} and {max_value}.")
                continue
            if max_value is not None and v > max_value:
                print(f"  Please enter an integer between {min_value} and {max_value}.")
                continue
            return v
        except ValueError:
            print("  Please enter a valid integer.")


def _ask_choice_index(prompt: str, choices: list[str], *, default_index: int | None = None) -> int | None:
    """
    Returns index into `choices`.
    Accepts: 1-based index or substring match.
    """
    if not choices:
        raise ValueError("No choices available")

    while True:
        default_txt = None
        if default_index is not None and 0 <= default_index < len(choices):
            default_txt = str(default_index + 1)

        s = _ask(prompt, default=default_txt)
        s_norm = _norm(s)

        # 1-based numeric selection
        if s_norm.isdecimal():
            idx = int(s_norm) - 1
            if 0 <= idx < len(choices):
                return idx
            print(f"  Choose 1..{len(choices)}")
            continue

        # substring match
        matches = [i for i, c in enumerate(choices) if s_norm in _norm(c)]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            print("  Ambiguous; matches:")
            for i in matches:
                print(f"   - {i + 1}) {choices[i]}")
            continue

        print("  Invalid selection.")


def _dedup_preserve(items: Iterable[str]) -> list[str]:
    """Deduplicates items while preserving original order"""
    seen: set[str] = set()
    out: list[str] = []
    for x in items:
        nx = _norm(x)
        if not nx or nx in seen:
            continue
        seen.add(nx)
        out.append(x)
    return out


def _make_instance_id(
    gui_key: str, variant_key: str | None, *, tmcc_ids: dict[str, int] | None, tmcc_id: int | None
) -> str:
    """
    Human-readable, deterministic-ish.
      - includes gui key
      - includes variant keys (short)
      - includes TMCC ids (sorted numerically) and/or the accessory tmcc_id
    """
    parts: list[str] = [_norm(gui_key).replace(" ", "_")]

    if variant_key:
        vk = _norm(variant_key).replace(" ", "_")
        if len(vk) > 24:
            vk = vk[:24]
        parts.append(vk)

    nums: list[str] = []
    if tmcc_id is not None:
        nums.append(str(tmcc_id))

    if tmcc_ids:
        for _, v in sorted(tmcc_ids.items(), key=lambda kv: int(kv[1])):
            nums.append(str(int(v)))

    if nums:
        parts.append("-".join(nums))

    return "_".join(parts)


# -----------------------------------------------------------------------------
# Existing file resolution + validation/cleanup
# -----------------------------------------------------------------------------


def _resolve_existing_path(out_path: Path) -> Path:
    """
    Determine where we should read from / write to.

    Priority:
      1) If out_path exists at top level/as given, use it.
      2) Else try ./cache/config/<filename>.
      3) Else use out_path as provided (new file).
    """
    if out_path.exists():
        return out_path

    if out_path.is_absolute() or out_path.parent != Path("."):
        return out_path

    cached_path = (Path.cwd() / cache_directory("config", "CONFIG_CACHE_DIR")) / out_path.name
    if cached_path.exists():
        return cached_path

    return out_path


def _is_default_config_location(path: Path) -> bool:
    return not path.is_absolute() and path.parent == Path(".")


def _top_level_config_path(path: Path) -> Path:
    return Path.cwd() / path.name


def _cache_config_path(path: Path) -> Path:
    return (Path.cwd() / cache_directory("config", "CONFIG_CACHE_DIR")) / path.name


def _require_default_config_location(path: Path, action: str) -> None:
    if not _is_default_config_location(path):
        raise ValueError(f"{action} requires a bare config filename, not {path}")


def _copy_cache_to_local(out_path: Path, *, force: bool = False) -> Path:
    """
    Copy the shared cache config to the top level so this node can override it.
    """
    _require_default_config_location(out_path, "Copying cache config to top level")
    src = _cache_config_path(out_path)
    dst = _top_level_config_path(out_path)

    if not src.exists():
        raise FileNotFoundError(f"Cache config file not found: {src}")
    if dst.exists() and not force:
        raise FileExistsError(f"Top-level config file already exists: {dst} (use --force to overwrite)")

    shutil.copy2(src, dst)
    return dst


def _move_local_to_cache(out_path: Path, *, force: bool = False) -> Path:
    """
    Move the top-level config into cache so it can be shared across nodes.
    """
    _require_default_config_location(out_path, "Moving top-level config to cache")
    src = _top_level_config_path(out_path)
    dst = _cache_config_path(out_path)

    if not src.exists():
        raise FileNotFoundError(f"Top-level config file not found: {src}")
    if dst.exists():
        if not force:
            raise FileExistsError(f"Cache config file already exists: {dst} (use --force to overwrite)")
        dst.unlink()

    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return dst


def _confirm_overwrite(path: Path) -> bool:
    answer = _ask(f"Overwrite existing file {path.resolve()}? (y/n)", default="n")
    return _norm(answer) in ("y", "yes")


def _copy_cache_to_local_interactive(out_path: Path) -> Path | None:
    dst = _top_level_config_path(out_path)
    force = dst.exists() and _confirm_overwrite(dst)
    if dst.exists() and not force:
        print("Copy canceled.")
        return None

    copied = _copy_cache_to_local(out_path, force=force)
    print(f"Copied cache config to top level: {copied.resolve()}")
    return copied


def _move_local_to_cache_interactive(out_path: Path) -> Path | None:
    dst = _cache_config_path(out_path)
    force = dst.exists() and _confirm_overwrite(dst)
    if dst.exists() and not force:
        print("Move canceled.")
        return None

    moved = _move_local_to_cache(out_path, force=force)
    print(f"Moved top-level config to cache: {moved.resolve()}")
    return moved


def _run_config_file_transfer(args: argparse.Namespace, out_path: Path) -> bool:
    if args.copy_cache_to_local:
        copied = _copy_cache_to_local(out_path, force=args.force)
        print(f"Copied cache config to top level: {copied.resolve()}")
        return True

    if args.move_local_to_cache:
        moved = _move_local_to_cache(out_path, force=args.force)
        print(f"Moved top-level config to cache: {moved.resolve()}")
        return True

    return False


def _config_path_location(path: Path, requested: Path) -> str:
    if requested.is_absolute() or requested.parent != Path("."):
        return "specified"

    top_level_path = _top_level_config_path(requested).resolve()
    cache_path = _cache_config_path(requested).resolve()
    resolved_path = path.resolve()

    if resolved_path == cache_path:
        return "cache"
    if resolved_path == top_level_path:
        return "top-level"
    return "specified"


def _print_edit_target(path: Path, requested: Path) -> None:
    location = _config_path_location(path, requested)
    if location == "cache":
        print(f"\nEditing cache config file: {path.resolve()}")
    elif location == "top-level":
        print(f"\nEditing top-level config file: {path.resolve()}")
    else:
        print(f"\nEditing specified config file: {path.resolve()}")


def _load_existing_payload(path: Path) -> tuple[list[Any], dict[str, Any] | None]:
    """
    Loads existing JSON.

    Returns:
      - existing accessories list (may contain non-dicts before validation)
      - full payload dict if the source was dict-shaped, else None
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"Warning: failed to read existing JSON from {path} ({e}); treating as empty.")
        return [], None

    if not raw.strip():
        return [], None

    try:
        obj = json.loads(raw)
    except Exception as e:
        print(f"Warning: failed to parse existing JSON from {path} ({e}); treating as empty.")
        return [], None

    if isinstance(obj, dict):
        accessories = obj.get("accessories", [])
        if isinstance(accessories, list):
            return list(accessories), obj
        print("Warning: existing JSON dict did not contain 'accessories' list; treating as empty.")
        return [], obj

    if isinstance(obj, list):
        return list(obj), None

    print("Warning: existing JSON shape not recognized; treating as empty.")
    return [], None


def _write_payload(path: Path, accessories: list[dict[str, Any]]) -> None:
    payload = {
        "schema": "pytrain.accessory_config.v1",
        "accessories": accessories,
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def _configured_accessory_summary(entry: dict[str, Any]) -> str:
    label = entry.get("display_name") or entry.get("instance_id") or entry.get("gui") or "<unnamed>"
    parts: list[str] = []

    instance_id = entry.get("instance_id")
    if instance_id and instance_id != label:
        parts.append(f"id={instance_id}")

    acc_type = entry.get("type")
    variant = entry.get("variant")
    if acc_type:
        parts.append(str(acc_type))
    if variant:
        parts.append(str(variant))

    tmcc_ids: list[int] = []
    if isinstance(entry.get("tmcc_id"), int):
        tmcc_ids.append(entry["tmcc_id"])
    if isinstance(entry.get("tmcc_ids"), dict):
        for value in entry["tmcc_ids"].values():
            if isinstance(value, int):
                tmcc_ids.append(value)
    if tmcc_ids:
        parts.append("tmcc=" + "/".join(str(v) for v in sorted(set(tmcc_ids))))

    return f"{label} ({', '.join(parts)})" if parts else str(label)


def _choose_delete_index(choices: list[str]) -> int | None:
    while True:
        s = _ask("Delete accessory by number/name, or press Enter when done", default="")
        s_norm = _norm(s)
        if s_norm in ("", "q", "quit", "done", "n", "no"):
            return None

        if s_norm.isdecimal():
            idx = int(s_norm) - 1
            if 0 <= idx < len(choices):
                return idx
            print(f"  Choose 1..{len(choices)}")
            continue

        matches = [i for i, choice in enumerate(choices) if s_norm in _norm(choice)]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            print("  Ambiguous; matches:")
            for i in matches:
                print(f"   - {i + 1}) {choices[i]}")
            continue

        print("  Invalid selection.")


def _delete_configured_accessories_interactive(
    accessories: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    remaining = list(accessories)
    deleted = 0

    while remaining:
        choices = [_configured_accessory_summary(entry) for entry in remaining]
        print("\nConfigured accessories:")
        for i, choice in enumerate(choices, start=1):
            print(f"  {i}) {choice}")

        idx = _choose_delete_index(choices)
        if idx is None:
            break

        choice = choices[idx]
        answer = _ask(f"Delete {choice}? (y/n)", default="n")
        if _norm(answer) not in ("y", "yes"):
            print("Delete canceled.")
            continue

        remaining.pop(idx)
        deleted += 1
        print(f"Deleted: {choice}")

    return remaining, deleted


def _delete_existing_config_flow(
    out_path: Path,
    *,
    registry: AccessoryRegistry,
    verify_existing: bool = False,
    clean_existing: bool = False,
) -> None:
    resolved = _resolve_existing_path(out_path)
    _print_edit_target(resolved, out_path)

    if not resolved.exists():
        print(f"No config file found: {resolved}")
        return

    raw_accessories, _payload = _load_existing_payload(resolved)
    kept, removed = _clean_accessory_list(
        raw_accessories,
        registry=registry,
        validate_variants=verify_existing or clean_existing,
        fix_variants=clean_existing,
    )
    if removed:
        print(f"Note: {len(removed)} malformed/invalid entries were ignored.")

    if not kept:
        print("No configured accessories to delete.")
        return

    remaining, deleted = _delete_configured_accessories_interactive(kept)
    if deleted:
        _write_payload(resolved, remaining)
        print(f"\nWrote: {resolved.resolve()}")
        print(f"Accessories: {len(remaining)}")
    else:
        print("No accessories deleted.")


def _open_in_editor(path: Path) -> None:
    """
    Open file in $EDITOR if available; otherwise best-effort platform default.
    Blocks until editor exits.
    """
    editor = os.environ.get("EDITOR")
    if editor:
        try:
            subprocess.call([editor, str(path)])
            return
        except Exception as e:
            print(f"Warning: failed to launch $EDITOR={editor!r}: {e}")

    if sys.platform == "darwin":
        subprocess.call(["open", str(path)])
    elif os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        subprocess.call(["xdg-open", str(path)])


def _startup_existing_file_flow(
    out_path: Path,
    *,
    registry: AccessoryRegistry,
    default_choice: str | None = None,
    verify_existing: bool = False,
    clean_existing: bool = False,
    clean_only: bool = False,
) -> None | tuple[Path, list[Any]] | tuple[Path, list[dict[str, Any]]]:
    """
    If an existing file is present:
      - If it's empty / has no accessories, do NOT prompt; treat as empty and proceed.
      - Otherwise, optionally verify/clean before the normal Clear/Edit/Append prompt.

    IMPORTANT CHANGE:
      - Variant validation/canonicalization happens ONLY in _clean_accessory_list(...)
      - We DO NOT do the second-pass _validate_variants_in_entries(...) anymore.
        That second pass was redundant and could disagree with the canonicalization pass.

    Returns:
      (resolved_path, existing_accessories)
    """
    resolved = _resolve_existing_path(out_path)
    _print_edit_target(resolved, out_path)

    if not resolved.exists():
        return resolved, []

    raw_accessories, _payload = _load_existing_payload(resolved)

    do_validate = verify_existing or clean_existing or clean_only
    do_fix = clean_existing or clean_only

    kept, removed = _clean_accessory_list(
        raw_accessories,
        registry=registry,
        validate_variants=do_validate,
        fix_variants=do_fix,
    )

    if do_validate:
        if removed:
            print(f"\nExisting config validation: {resolved}")
            print(f"  Total entries: {len(raw_accessories)}")
            print(f"  Valid entries: {len(kept)}")
            print(f"  Removed entries: {len(removed)}")
            reasons: dict[str, int] = {}
            for _, r in removed:
                reasons[r] = reasons.get(r, 0) + 1
            for r, n in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0])):
                print(f"   - {r}: {n}")
        else:
            print(f"\nExisting config validation: {resolved} (all entries look valid)")

        if do_fix:
            _write_payload(resolved, kept)
            print(f"Cleaned file written: {resolved} (accessories={len(kept)})")

        if clean_only:
            raise SystemExit(0)

    # If empty / no configured accessories, don't prompt
    if len(kept) == 0:
        return resolved, []

    existing = kept

    print(f"\nFound existing config: {resolved}")
    print(f"Existing accessories: {len(existing)}")

    default_choice = _norm(default_choice or "")
    dflt = "A" if default_choice in ("a", "append") else "A"

    try:
        while True:
            can_transfer = _is_default_config_location(out_path)
            can_copy_cache_to_local = can_transfer and _cache_config_path(out_path).exists()
            can_move_local_to_cache = can_transfer and _top_level_config_path(out_path).exists()
            prompt_options = ["(C)lear", "(D)elete", "(E)dit", "(A)append"]
            valid_choices = ["C", "D", "E", "A"]
            if can_copy_cache_to_local:
                prompt_options.append("copy cache to (L)ocal")
                valid_choices.append("L")
            if can_move_local_to_cache:
                prompt_options.append("move local to (S)hared cache")
                valid_choices.append("S")
            prompt_options.append("(Q)uit")
            valid_choices.append("Q")

            prompt = f"Use existing file? {' / '.join(prompt_options)}"
            choice = _ask(prompt, default=dflt).strip().lower()

            if choice in ("a", "append", ""):
                return resolved, existing

            if choice in ("c", "clear", "new", "reset"):
                return resolved, []

            if choice in ("d", "delete", "remove"):
                existing, deleted = _delete_configured_accessories_interactive(existing)
                if deleted:
                    _write_payload(resolved, existing)
                    print(f"\nWrote: {resolved.resolve()}")
                    print(f"Accessories: {len(existing)}")
                if len(existing) == 0:
                    return resolved, []
                continue

            if choice in ("e", "edit"):
                if not resolved.exists():
                    _write_payload(resolved, [])
                _open_in_editor(resolved)

                raw2, _ = _load_existing_payload(resolved)
                kept2, removed2 = _clean_accessory_list(
                    raw2,
                    registry=registry,
                    validate_variants=True,
                    fix_variants=do_fix,  # canonicalize on edit if we're in a clean flow
                )

                if removed2:
                    print(f"Note: after edit, {len(removed2)} malformed/invalid entries were ignored.")
                if len(kept2) == 0:
                    return resolved, []
                print(f"Reloaded accessories: {len(kept2)}")
                existing = kept2
                continue

            if can_copy_cache_to_local and choice in ("l", "local", "copy-local", "copy"):
                try:
                    copied = _copy_cache_to_local_interactive(out_path)
                except (FileNotFoundError, ValueError) as e:
                    print(f"  {e}")
                    continue
                if copied is None:
                    continue

                resolved = copied
                _print_edit_target(resolved, out_path)
                raw2, _ = _load_existing_payload(resolved)
                kept2, removed2 = _clean_accessory_list(
                    raw2,
                    registry=registry,
                    validate_variants=do_validate,
                    fix_variants=do_fix,
                )
                if removed2:
                    print(f"Note: after copy, {len(removed2)} malformed/invalid entries were ignored.")
                existing = kept2
                print(f"Reloaded accessories: {len(existing)}")
                continue

            if can_move_local_to_cache and choice in ("s", "shared", "cache", "move-cache", "move"):
                try:
                    moved = _move_local_to_cache_interactive(out_path)
                except (FileNotFoundError, ValueError) as e:
                    print(f"  {e}")
                    continue
                if moved is None:
                    continue

                resolved = moved
                _print_edit_target(resolved, out_path)
                raw2, _ = _load_existing_payload(resolved)
                kept2, removed2 = _clean_accessory_list(
                    raw2,
                    registry=registry,
                    validate_variants=do_validate,
                    fix_variants=do_fix,
                )
                if removed2:
                    print(f"Note: after move, {len(removed2)} malformed/invalid entries were ignored.")
                existing = kept2
                print(f"Reloaded accessories: {len(existing)}")
                continue

            if choice in ("q", "quit", "exit"):
                raise SystemExit(0)

            print(f"  Please choose {', '.join(valid_choices)}.")
    except (KeyboardInterrupt, EOFError):
        raise SystemExit(0)


# -----------------------------------------------------------------------------
# Config model we emit for EngineGui
# -----------------------------------------------------------------------------


@dataclass(frozen=True)
class AccessoryConfig:
    """
    What we serialize.

    - gui: the short key from AccessoryConfigCatalog ("milk", "gas", ...)
    - type: AccessoryType name (string) so you can resolve in EngineGui
    - variant: variant key (stable)
    - instance_id: human readable id
    - tmcc_ids: per-operation ids (ASC2-style)
    - tmcc_id: overall tmcc id for COMMAND-style accessories (optional)
    """

    gui: str
    type: str
    variant: str
    instance_id: str
    tmcc_ids: dict[str, int] | None = None
    tmcc_id: int | None = None
    display_name: str | None = None
    addresses: dict[str, int] | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "gui": self.gui,
            "type": self.type,
            "variant": self.variant,
            "instance_id": self.instance_id,
        }
        if self.tmcc_ids:
            d["tmcc_ids"] = self.tmcc_ids
        if self.tmcc_id is not None:
            d["tmcc_id"] = self.tmcc_id
        if self.display_name:
            d["display_name"] = self.display_name
        if self.addresses:
            d.update(self.addresses)
        return d


# -----------------------------------------------------------------------------
# Catalog / registry integration
# -----------------------------------------------------------------------------


# noinspection PyTypeChecker
def _catalog_entries(catalog: AccessoryConfigCatalog) -> list[Any]:
    """
    Returns a list of catalog entries.

    Tries common public APIs first; falls back to internal storage.
    """
    for attr in ("entries", "all_entries", "list_entries"):
        fn = getattr(catalog, attr, None)
        if callable(fn):
            # noinspection calling-non-callable
            v = fn()
            if isinstance(v, dict):
                return list(v.values())
            return list(v)

    d = getattr(catalog, "_entries", None)
    if isinstance(d, dict):
        return list(d.values())

    raise RuntimeError("AccessoryConfig: cannot enumerate entries (no entries() and no _entries)")


def _entry_key(entry: Any) -> str:
    return getattr(entry, "key", None) or getattr(entry, "name", None) or str(entry)


def _entry_type(entry: Any) -> AccessoryType:
    t = getattr(entry, "accessory_type", None) or getattr(entry, "type", None)
    if not isinstance(t, AccessoryType):
        raise RuntimeError(f"Catalog entry {_entry_key(entry)!r} has no AccessoryType")
    return t


# -----------------------------------------------------------------------------
# Interactive prompts
# -----------------------------------------------------------------------------


def prompt_accessory(catalog: AccessoryConfigCatalog, registry: AccessoryRegistry) -> AccessoryConfig:
    entries = _catalog_entries(catalog)
    labels = [f"{_entry_type(e).clean_title}" for e in entries]

    print("\nAccessory type:")
    for i, lab in enumerate(labels, start=1):
        print(f"  {i}) {lab}")

    idx = _ask_choice_index("Choose accessory", labels)
    entry = entries[idx]
    gui_key = _entry_key(entry)
    acc_type = _entry_type(entry)

    spec = registry.get_spec(acc_type)
    variants = list(spec.variants)

    if not variants:
        raise RuntimeError(f"{acc_type.name}: no variants registered")

    if len(variants) == 1:
        vs = variants[0]
        print(f"Variant: only one available -> {vs.display} ({vs.key})")
    else:
        print("\nVariant:")
        v_labels = [f"{v.display}  [{v.key}]" for v in variants]
        for i, lab in enumerate(v_labels, start=1):
            mark = " (default)" if getattr(variants[i - 1], "default", False) else ""
            print(f"  {i}) {lab}{mark}")
        default_idx = next((i for i, v in enumerate(variants) if getattr(v, "default", False)), 0)
        vid_x = _ask_choice_index("Choose variant", v_labels, default_index=default_idx)
        vs = variants[vid_x]

    variant_key = vs.key

    has_command_ops = any(op.behavior == PortBehavior.COMMAND for op in spec.operations)

    tmcc_ids: dict[str, int] = {}
    tmcc_id_overall: int | None = None

    if has_command_ops:
        tmcc_id_overall = _ask_int(
            f"{spec.address_scope.name} TMCC ID for {gui_key} ({acc_type.name})",
            default=spec.default_tmcc_id,
            max_value=99 if spec.address_scope.name == "ENGINE" else 98,
        )

    addresses: dict[str, int] = {}
    for field in spec.optional_addresses:
        while True:
            answer = _ask(f"{field.label} {field.scope.name} TMCC ID (leave blank to omit)")
            if not answer:
                break
            if answer.isdecimal() and 1 <= int(answer) <= 99:
                addresses[field.key] = int(answer)
                break
            print("  Please enter an integer between 1 and 99, or leave blank.")

    for op in spec.operations:
        if op.behavior == PortBehavior.COMMAND:
            continue
        tmcc_ids[op.key] = _ask_int(f"TMCC ID for operation '{op.key}' ({op.label})")

    default_display_name = vs.title
    display_name = _ask("Display name override (leave blank to use default)", default=default_display_name).strip()

    if not display_name or display_name == default_display_name:
        display_name = None

    instance_id = _make_instance_id(
        gui_key=gui_key,
        variant_key=variant_key,
        tmcc_ids=tmcc_ids if tmcc_ids else None,
        tmcc_id=tmcc_id_overall,
    )

    return AccessoryConfig(
        gui=gui_key,
        type=acc_type.name.lower(),
        variant=variant_key,
        instance_id=instance_id,
        tmcc_ids=tmcc_ids if tmcc_ids else None,
        tmcc_id=tmcc_id_overall,
        display_name=display_name,
        addresses=addresses or None,
    )


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------


class Configure:
    def __init__(self, argv: list[str] | None = None) -> None:
        default = DEFAULT_CONFIG_FILE
        ap = argparse.ArgumentParser(
            description="Interactive builder for accessory config (JSON).",
        )
        ap.add_argument(
            "-o",
            "--out",
            default=default,
            help=f"Output JSON path (default: {default!r})",
        )
        ap.add_argument(
            "--append",
            action="store_true",
            help="Default to 'append' when an existing file is found.",
        )
        transfer = ap.add_mutually_exclusive_group()
        transfer.add_argument(
            "--copy-cache-to-local",
            "--copy-cache-to-top-level",
            action="store_true",
            help="Copy ./cache/config/<file> to the top level (locally override shared config) then exit.",
        )
        transfer.add_argument(
            "--move-local-to-cache",
            "--move-top-level-to-cache",
            action="store_true",
            help="Move the top-level config into ./cache/config so it can be shared, then exit.",
        )
        transfer.add_argument(
            "--delete",
            action="store_true",
            help="Interactively delete configured accessories from the config file, then exit.",
        )
        ap.add_argument(
            "--force",
            action="store_true",
            help="Overwrite the destination for --copy-cache-to-local or --move-local-to-cache.",
        )
        ap.add_argument(
            "--verify-existing",
            action="store_true",
            help="Validate existing file and report malformed/invalid entries (does not modify file).",
        )
        ap.add_argument(
            "--clean-existing",
            action="store_true",
            help="Validate existing file, remove malformed/invalid entries, and write cleaned file before continuing.",
        )
        ap.add_argument(
            "--clean-only",
            action="store_true",
            help="Clean existing file (like --clean-existing) and exit.",
        )
        args = ap.parse_args(argv)

        if args.clean_only:
            args.clean_existing = True

        out_path = Path(args.out)

        if _run_config_file_transfer(args, out_path):
            return

        catalog = AccessoryConfigCatalog()
        registry = AccessoryRegistry.get()
        registry.bootstrap()

        if args.delete:
            _delete_existing_config_flow(
                out_path,
                registry=registry,
                verify_existing=args.verify_existing,
                clean_existing=args.clean_existing,
            )
            return

        resolved_path, existing = _startup_existing_file_flow(
            out_path,
            registry=registry,
            default_choice="append" if args.append else None,
            verify_existing=args.verify_existing,
            clean_existing=args.clean_existing,
            clean_only=args.clean_only,
        )

        accessories: list[AccessoryConfig] = []
        seen_instance_ids = {a.get("instance_id") for a in existing if isinstance(a, dict)}

        print("\nAccessory Configurator")
        print("Press Ctrl+C to quit at any prompt.\n")

        try:
            while True:
                cfg = prompt_accessory(catalog, registry)

                if cfg.instance_id in seen_instance_ids:
                    print(f"Error: duplicate instance_id: {cfg.instance_id}")
                    print("Pick a different variant/IDs or edit the JSON later.\n")
                    continue

                seen_instance_ids.add(cfg.instance_id)
                accessories.append(cfg)

                more = _ask("Add another accessory? (y/n)", default="y")
                if _norm(more) not in ("y", "yes"):
                    break
        except (KeyboardInterrupt, EOFError):
            pass

        payload_accessories = [*existing, *(a.to_dict() for a in accessories)]
        payload = {
            "schema": "pytrain.accessory_config.v1",
            "accessories": payload_accessories,
        }

        if accessories or existing:
            resolved_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
            print(f"\nWrote: {resolved_path.resolve()}")
            print(f"Accessories: {len(payload['accessories'])}")
        else:
            print("\nNo accessories configured.")


def main(args: list[str] | None = None) -> int:
    if args is None:
        args = sys.argv[1:]
    from ..utils.logging_manager import LoggingManager

    if not LoggingManager.initialize():
        raise RuntimeError("Failed to initialize PyTrain logging")
    try:
        Configure(args)
        return 0
    except Exception as e:
        sys.exit(f"{__file__}: error: {e}\n")
