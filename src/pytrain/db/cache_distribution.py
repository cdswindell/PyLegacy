"""Acknowledged cache updates, ordered by the server.

Call these blocking APIs from a worker, never a GUI event thread. Receipts describe
stored bytes, not a live accessory reload. Cache writers notify regeneration
after observing an invalidation; ordinary cache sync cannot remove its tombstone.
External writers can publish explicitly.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path, PurePosixPath
from threading import RLock
from uuid import uuid4

log = logging.getLogger(__name__)

VERSION = 1
MAX_CONTENT = 4 * 1024 * 1024


def content_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def validate_path(cache: str, path: str) -> str:
    if cache not in {"config", "engine_info", "engine_images"} or not isinstance(path, str):
        raise ValueError("unregistered cache or invalid relative path")
    rel = PurePosixPath(path)
    if not path or "\\" in path or rel.is_absolute() or any(p in {"", ".", ".."} for p in path.split("/")):
        raise ValueError("unsafe cache-relative path")
    if cache == "config" and (len(rel.parts) != 1 or path != "accessory_config.json"):
        raise ValueError("only accessory_config.json is registered for configuration distribution")
    if any(part.startswith(".") for part in rel.parts):
        raise ValueError("hidden cache paths are reserved")
    return f"{cache}/{path}"


def validate_content(cache: str, content: bytes) -> None:
    if len(content) > MAX_CONTENT:
        raise ValueError("cache file exceeds distribution limit")
    if cache == "config":
        obj = json.loads(content)
        entries = obj.get("accessories") if isinstance(obj, dict) else obj
        if not isinstance(entries, list):
            raise ValueError("accessory configuration must contain an accessories list")
        ids = set()
        for entry in entries:
            if not isinstance(entry, dict) or any(
                not isinstance(entry.get(key), str) or not entry[key].strip() for key in ("instance_id", "type")
            ):
                raise ValueError("each accessory requires instance_id and type strings")
            if entry["instance_id"] in ids:
                raise ValueError("duplicate accessory instance_id")
            ids.add(entry["instance_id"])


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".distribution-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


class DistributionStore:
    """Durable authority records; hidden state is excluded from legacy transfers."""

    def __init__(self, paths, *, repair: bool = True) -> None:
        self.paths = paths
        self._last_backups: dict[str, str] = {}
        self._repair_failures: dict[str, str] = {}
        self.lock = RLock()
        root = paths.config or paths.engine_info or paths.engine_images
        self.journal = root / ".cache-distribution.state" if root else None
        self.state = {"epoch": str(uuid4()), "revision": 0, "records": {}}
        if self.journal and self.journal.exists():
            self.state = json.loads(self.journal.read_bytes())
            if repair:
                self.repair(best_effort=True)

    def target(self, cache: str, path: str) -> Path:
        validate_path(cache, path)
        root = getattr(self.paths, cache)
        if root is None:
            raise ValueError("cache is not configured on this node")
        target = root / path
        if not target.resolve().is_relative_to(root.resolve()) or target.is_symlink():
            raise ValueError("cache path escapes its configured root")
        return target

    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.state))

    def repair(self, *, best_effort: bool = False) -> None:
        for key, record in self.state["records"].items():
            try:
                self._write_record(record)
            except (OSError, ValueError) as error:
                self._repair_failures[key] = str(error)
                if not best_effort:
                    raise
                log.warning("Cache authority repair failed for %s: %s", key, error)

    def _write_record(self, record: dict) -> None:
        key = validate_path(record["cache"], record["path"])
        target = self.target(record["cache"], record["path"])
        if record["content"] is None:
            target.unlink(missing_ok=True)
        else:
            content = base64.b64decode(record["content"], validate=True)
            validate_content(record["cache"], content)
            if content_hash(content) != record["hash"]:
                raise ValueError("distribution content hash mismatch")
            if record["cache"] == "config":
                active = Path.cwd() / record["path"]
                if active.is_file() and active.resolve() != target.resolve():
                    self._replace_with_backup(active, content)
                self._replace_with_backup(target, content)
            else:
                atomic_write(target, content)
        self._repair_failures.pop(key, None)

    def _replace_with_backup(self, target: Path, content: bytes) -> None:
        if target.is_file():
            previous = target.read_bytes()
            if previous == content:
                return
            backup = target.with_name(target.name + ".backup-" + content_hash(previous))
            if not backup.exists():
                atomic_write(backup, previous)
            elif backup.read_bytes() != previous:
                raise ValueError("existing configuration backup does not match prior bytes")
            self._last_backups[str(target)] = str(backup)
        atomic_write(target, content)

    def _save(self) -> None:
        if self.journal is None:
            raise ValueError("no configured cache root for distribution journal")
        atomic_write(self.journal, json.dumps(self.state).encode())

    def accept_snapshot(self, state: dict) -> None:
        with self.lock:
            # A new server epoch is authoritative after a server handoff.
            if state["epoch"] == self.state["epoch"] and state["revision"] < self.state["revision"]:
                return
            for record in state["records"].values():
                self._write_record(record)
            previous_state = self.state
            self.state = state
            try:
                self._save()
            except OSError:
                self.state = previous_state
                raise

    def commit(self, request: dict) -> dict:
        with self.lock:
            cache, path = request["cache"], request["path"]
            key = validate_path(cache, path)
            target = self.target(cache, path)
            current_hash = content_hash(target.read_bytes()) if target.is_file() else None
            token = request.get("observed_generation")
            previous_record = self.state["records"].get(key)
            if token is not None and (
                token != [self.state["epoch"], previous_record["revision"] if previous_record else None]
                or previous_record is None
            ):
                return {"status": "conflict", "hash": current_hash, "revision": self.state["revision"]}
            if "expected_hash" in request and request["expected_hash"] != current_hash:
                return {"status": "conflict", "hash": current_hash, "revision": self.state["revision"]}
            encoded = request.get("content")
            content = base64.b64decode(encoded, validate=True) if encoded is not None else None
            if content is not None:
                validate_content(cache, content)
            desired_hash = content_hash(content) if content is not None else None
            previous = self.state["records"].get(key)
            if previous and previous["hash"] == desired_hash:
                try:
                    self._write_record(previous)
                except (OSError, ValueError) as error:
                    return {
                        "status": "failed",
                        "hash": desired_hash,
                        "revision": self.state["revision"],
                        "error": str(error),
                    }
                return {"status": "unchanged", "hash": desired_hash, "revision": self.state["revision"]}
            previous_state = self.snapshot()
            self.state["revision"] += 1
            self.state["records"][key] = {
                "cache": cache,
                "path": path,
                "content": encoded,
                "hash": desired_hash,
                "revision": self.state["revision"],
            }
            # Journal first: startup repairs an interrupted file replacement.
            try:
                self._save()
            except (OSError, ValueError):
                self.state = previous_state
                raise
            try:
                self._write_record(self.state["records"][key])
            except (OSError, ValueError) as error:
                return {
                    "status": "failed",
                    "hash": desired_hash,
                    "revision": self.state["revision"],
                    "error": str(error),
                }
            return {"status": "committed", "hash": desired_hash, "revision": self.state["revision"]}

    def outcome(self, cache: str, path: str) -> dict:
        try:
            key = validate_path(cache, path)
            if key in self._repair_failures:
                raise ValueError(self._repair_failures[key])
            target = self.target(cache, path)
            active = Path.cwd() / path if cache == "config" and (Path.cwd() / path).is_file() else target
            return {
                "status": "confirmed",
                "hash": content_hash(target.read_bytes()) if target.is_file() else None,
                "active_hash": content_hash(active.read_bytes()) if active.is_file() else None,
                "active_path": str(active),
                "backups": dict(self._last_backups),
                "revision": self.state["revision"],
            }
        except (OSError, ValueError) as error:
            return {"status": "failed", "revision": self.state["revision"], "error": str(error)}
