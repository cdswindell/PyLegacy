#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#

from __future__ import annotations

import base64
import json
import logging
import os
import socket
import socketserver
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePosixPath
from queue import Empty, Queue
from threading import Event, Lock, Thread, current_thread
from time import monotonic
from typing import Callable

from . import prod_info
from .cache_distribution import (
    DistributionStore,
    MAX_CONTENT,
    VERSION as DISTRIBUTION_VERSION,
    validate_content,
    validate_path,
)
from ..protocol.constants import DEFAULT_SERVER_PORT, PROGRAM_NAME
from ..utils.path_utils import cache_directory

if __package__.startswith("src."):
    from ...pytrain_env import merge_shared_environment, read_shared_environment, store_shared_environment
else:
    from pytrain_env import merge_shared_environment, read_shared_environment, store_shared_environment

log = logging.getLogger(__name__)

DEFAULT_CACHE_SYNC_DEBOUNCE = float(os.environ.get("PYTRAIN_CACHE_SYNC_DEBOUNCE", "1.0"))
DEFAULT_CACHE_SYNC_POLL = float(os.environ.get("PYTRAIN_CACHE_SYNC_POLL", "30.0"))
DEFAULT_CACHE_SYNC_TIMEOUT = float(os.environ.get("PYTRAIN_CACHE_SYNC_TIMEOUT", "30.0"))
DEFAULT_CACHE_SYNC_CONNECT_TIMEOUT = float(os.environ.get("PYTRAIN_CACHE_SYNC_CONNECT_TIMEOUT", "2.0"))
DEFAULT_CACHE_SYNC_MAX_PAYLOAD = int(os.environ.get("PYTRAIN_CACHE_SYNC_MAX_PAYLOAD", str(64 * 1024 * 1024)))
CONFIG_CACHE_DIR = str(cache_directory("config", "CONFIG_CACHE_DIR"))


class CacheSyncEvent(Enum):
    LOCAL_CHANGED = "local_changed"
    LOCAL_CLEARED = "local_cleared"
    REMOTE_CHANGED = "remote_changed"
    CLIENT_CONNECTED = "client_connected"


@dataclass(frozen=True)
class CachePeer:
    host: str
    port: int


@dataclass(frozen=True)
class CacheSyncPaths:
    engine_info: Path | None
    engine_images: Path | None
    config: Path | None = None

    @classmethod
    def current(cls, create: bool = False) -> "CacheSyncPaths":
        paths = cls(
            cls._path(prod_info.ENGINE_INFO_CACHE_DIR),
            cls._path(prod_info.ENGINE_IMAGES_CACHE_DIR),
            cls._path(CONFIG_CACHE_DIR),
        )
        if create:
            for path in paths.iter_existing_or_configured():
                path.mkdir(parents=True, exist_ok=True)
        return paths

    @staticmethod
    def _path(value: str | None) -> Path | None:
        return Path(value).expanduser().resolve() if value else None

    def as_wire_dict(self) -> dict[str, str | None]:
        return {
            "engine_info": str(self.engine_info) if self.engine_info else None,
            "engine_images": str(self.engine_images) if self.engine_images else None,
            "config": str(self.config) if self.config else None,
        }

    @classmethod
    def from_wire_dict(cls, data: dict) -> "CacheSyncPaths":
        return cls(
            cls._path(data.get("engine_info")),
            cls._path(data.get("engine_images")),
            cls._path(data.get("config")),
        )

    def iter_pairs(self, remote: "CacheSyncPaths"):
        if self.engine_info and remote.engine_info:
            yield "engine_info", self.engine_info, remote.engine_info
        if self.engine_images and remote.engine_images:
            yield "engine_images", self.engine_images, remote.engine_images
        if self.config and remote.config:
            yield "config", self.config, remote.config

    def iter_existing_or_configured(self):
        for path in (self.engine_info, self.engine_images, self.config):
            if path is not None:
                yield path


class CacheSyncTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address, request_handler_class, manager: "CacheSyncManager"):
        self.manager = manager
        super().__init__(server_address, request_handler_class)


class CacheSyncHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        manager: CacheSyncManager = self.server.manager
        self.connection.settimeout(DEFAULT_CACHE_SYNC_TIMEOUT)
        try:
            raw = self.rfile.readline(4096)
            request = json.loads(raw.decode("utf-8")) if raw else {}
            command = request.get("command")
            if command == "hello":
                response = {
                    "ok": True,
                    "program": PROGRAM_NAME,
                    "cache_sync": True,
                    "distribution_version": DISTRIBUTION_VERSION,
                    "paths": CacheSyncPaths.current(create=True).as_wire_dict(),
                }
            elif command in {"distribute", "commit"}:
                content_length = int(request.get("content_length") or 0)
                if not 0 < content_length <= DEFAULT_CACHE_SYNC_MAX_PAYLOAD:
                    raise ValueError("invalid distribution payload size")
                body = json.loads(self.rfile.read(content_length))
                response = manager.handle_distribution(command, body)
            elif command == "shared_env":
                # The ordinary trusted-LAN sidecar serves only registered keys.
                response = manager.shared_environment_snapshot()
            elif command == "changed":
                manager.enqueue(CacheSyncEvent.REMOTE_CHANGED)
                response = {"ok": True}
            elif command == "sync":
                content_length = int(request.get("content_length") or 0)
                if content_length < 0 or content_length > DEFAULT_CACHE_SYNC_MAX_PAYLOAD:
                    response = {"ok": False, "error": "cache sync payload too large"}
                else:
                    payload_raw = self.rfile.read(content_length)
                    payload = json.loads(payload_raw.decode("utf-8")) if payload_raw else {}
                    manager.apply_sync_payload(payload)
                    response = {"ok": True}
            elif command == "delete":
                propagate = bool(request.get("propagate", True))
                deleted = manager.delete_cache_file(
                    request.get("file_name"),
                    propagate=propagate,
                    log_not_found=propagate,
                )
                response = {"ok": True, "deleted": deleted}
            else:
                response = {"ok": False, "error": "unsupported command"}
        except Exception as e:
            log.debug(f"{PROGRAM_NAME} cache request failed: %s", e)
            response = {"ok": False, "error": str(e)}
        self.wfile.write((json.dumps(response) + "\n").encode("utf-8"))


class SidecarCacheTransport:
    def __init__(self, *, timeout: float = DEFAULT_CACHE_SYNC_TIMEOUT) -> None:
        self._timeout = timeout

    @property
    def available(self) -> bool:
        return True

    def sync_to_peer(
        self,
        host: str,
        port: int,
        local_paths: CacheSyncPaths,
        remote_paths: CacheSyncPaths,
        *,
        delete: bool,
    ) -> bool:
        try:
            body = json.dumps(self.build_payload(local_paths, remote_paths, delete=delete)).encode("utf-8")
            if len(body) > DEFAULT_CACHE_SYNC_MAX_PAYLOAD:
                log.warning(
                    "Cache sync skipped for %s: payload is larger than %s bytes",
                    host,
                    DEFAULT_CACHE_SYNC_MAX_PAYLOAD,
                )
                return False
            response = CacheSyncManager.sidecar_request(
                host,
                port,
                {"command": "sync", "content_length": len(body)},
                body,
                timeout=self._timeout,
            )
            if response.get("ok"):
                return True
            log.warning(
                f"{PROGRAM_NAME} cache rejected sync to %s:%s: %s",
                host,
                port,
                response.get("error", "unknown error"),
            )
        except Exception as e:
            log.warning(f"{PROGRAM_NAME} cache transfer failed to %s:%s: %s", host, port, e)
        return False

    def delete_from_peer(self, host: str, port: int, file_name: str, *, propagate: bool) -> bool:
        try:
            response = CacheSyncManager.sidecar_request(
                host,
                port,
                {"command": "delete", "file_name": self._safe_file_name(file_name), "propagate": propagate},
                timeout=self._timeout,
            )
            if response.get("ok"):
                return True
            log.warning(
                f"{PROGRAM_NAME} cache rejected delete request to %s:%s: %s",
                host,
                port,
                response.get("error", "unknown error"),
            )
        except Exception as e:
            log.warning(f"{PROGRAM_NAME} cache delete request failed to %s:%s: %s", host, port, e)
        return False

    @classmethod
    def build_payload(cls, local_paths: CacheSyncPaths, remote_paths: CacheSyncPaths, *, delete: bool) -> dict:
        payload = {"delete": delete, "caches": [], "files": []}
        state = DistributionStore(local_paths, repair=False).snapshot()
        if state["records"]:
            payload["distribution"] = state
        for cache_name, local_path, _remote_path in local_paths.iter_pairs(remote_paths):
            payload["caches"].append(cache_name)
            if not local_path.is_dir():
                continue
            for path in cls._iter_sync_files(cache_name, local_path):
                try:
                    rel = path.relative_to(local_path).as_posix()
                    content = base64.b64encode(path.read_bytes()).decode("ascii")
                    stat = path.stat()
                    payload["files"].append(
                        {
                            "cache": cache_name,
                            "path": rel,
                            "content": content,
                            "mtime_ns": stat.st_mtime_ns,
                        }
                    )
                except OSError as e:
                    log.debug("Skipping cache file %s during sync: %s", path, e)
        return payload

    @classmethod
    def apply_payload(
        cls,
        local_paths: CacheSyncPaths,
        payload: dict,
        skip_file_names: set[str] | None = None,
        protected_paths: set[tuple[str, str]] | None = None,
    ) -> None:
        roots = cls._roots(local_paths)
        caches = [cache_name for cache_name in payload.get("caches", []) if cache_name in roots]
        incoming: dict[str, set[str]] = {cache_name: set() for cache_name in caches}
        skip_file_names = skip_file_names or set()
        protected_paths = protected_paths or set()

        for item in payload.get("files", []):
            cache_name = item.get("cache")
            if cache_name not in roots:
                continue
            rel = cls._safe_relative_path(item.get("path"))
            if not cls._sync_file_allowed(cache_name, rel):
                continue
            if rel.name in skip_file_names or (cache_name, rel.as_posix()) in protected_paths:
                continue
            incoming.setdefault(cache_name, set()).add(rel.as_posix())
            target = roots[cache_name].joinpath(*rel.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(base64.b64decode(item.get("content") or ""))
            mtime_ns = item.get("mtime_ns")
            if isinstance(mtime_ns, int):
                os.utime(target, ns=(mtime_ns, mtime_ns))

        if payload.get("delete"):
            cls._delete_stale_files(roots, incoming, protected_paths)

    @classmethod
    def delete_matching_files(cls, local_paths: CacheSyncPaths, file_name: str) -> int:
        file_name = cls._safe_file_name(file_name)
        deleted = 0
        roots = cls._roots(local_paths)
        for cache_name, root in roots.items():
            if not root.is_dir():
                continue
            for path in cls._iter_sync_files(cache_name, root):
                if path.name != file_name or not (path.is_file() or path.is_symlink()):
                    continue
                try:
                    path.unlink()
                    deleted += 1
                except OSError as e:
                    log.debug("Failed to delete cache file %s: %s", path, e)
        cls._delete_empty_dirs(roots)
        return deleted

    @staticmethod
    def _roots(paths: CacheSyncPaths) -> dict[str, Path]:
        roots: dict[str, Path] = {}
        if paths.engine_info is not None:
            roots["engine_info"] = paths.engine_info
        if paths.engine_images is not None:
            roots["engine_images"] = paths.engine_images
        if paths.config is not None:
            roots["config"] = paths.config
        return roots

    @staticmethod
    def _safe_relative_path(value: str | None) -> PurePosixPath:
        if not value:
            raise ValueError("cache sync file path is required")
        rel = PurePosixPath(value)
        if "\\" in value or rel.is_absolute() or any(part in {"", ".", ".."} for part in rel.parts):
            raise ValueError(f"unsafe cache sync file path: {value}")
        return rel

    @staticmethod
    def _safe_file_name(value: str | None) -> str:
        if not isinstance(value, str) or not value:
            raise ValueError("cache file name is required")
        if "/" in value or "\\" in value or value in {".", ".."}:
            raise ValueError(f"unsafe cache file name: {value}")
        return value

    @staticmethod
    def _delete_stale_files(
        roots: dict[str, Path],
        incoming: dict[str, set[str]],
        protected_paths: set[tuple[str, str]] | None = None,
    ) -> None:
        for cache_name, root in roots.items():
            keep = incoming.get(cache_name)
            if keep is None or not root.is_dir():
                continue
            for path in SidecarCacheTransport._iter_sync_files(cache_name, root):
                rel = path.relative_to(root).as_posix()
                if (
                    (cache_name, rel) in (protected_paths or set())
                    or rel in keep
                    or SidecarCacheTransport._preserve_file(cache_name, rel)
                ):
                    continue
                try:
                    path.unlink()
                except OSError as e:
                    log.debug("Failed to delete stale cache file %s: %s", path, e)
        SidecarCacheTransport._delete_empty_dirs(roots)

    @staticmethod
    def _delete_empty_dirs(roots: dict[str, Path]) -> None:
        for root in roots.values():
            if not root.is_dir():
                continue
            for path in sorted((p for p in root.rglob("*") if p.is_dir()), reverse=True):
                try:
                    path.rmdir()
                except OSError:
                    pass

    @staticmethod
    def _preserve_file(cache_name: str, rel: str) -> bool:
        path = PurePosixPath(rel)
        return cache_name == "engine_images" and path.stem.isdigit() and path.name.endswith(".jpg")

    @staticmethod
    def _iter_sync_files(cache_name: str, root: Path):
        paths = root.glob("*.json") if cache_name == "config" else root.rglob("*")
        for path in paths:
            if path.is_file() and not any(part.startswith(".") for part in path.relative_to(root).parts):
                yield path

    @staticmethod
    def _sync_file_allowed(cache_name: str, rel: PurePosixPath) -> bool:
        if cache_name != "config":
            return True
        return len(rel.parts) == 1 and rel.suffix == ".json"


class CacheSyncManager(Thread):
    _instance: "CacheSyncManager | None" = None
    _lock = Lock()

    @classmethod
    def build(
        cls,
        *,
        enabled: bool,
        is_server: bool,
        sync_port: int,
        server_ip: str | None = None,
        server_sync_port: int | None = None,
        server_advertised_sync: bool | None = None,
        clients_provider: Callable[[], set[tuple[str, int]]] | None = None,
        transport: SidecarCacheTransport | None = None,
    ) -> "CacheSyncManager | None":
        if not enabled:
            return None
        with cls._lock:
            if cls._instance is None:
                cls._instance = CacheSyncManager(
                    is_server=is_server,
                    sync_port=sync_port,
                    server_ip=server_ip,
                    server_sync_port=server_sync_port,
                    server_advertised_sync=server_advertised_sync,
                    clients_provider=clients_provider,
                    transport=transport,
                )
            elif cls._instance._shutdown.is_set():
                raise RuntimeError("Cache sync manager is stopping; retry stop before building a replacement")
            return cls._instance

    @classmethod
    def current(cls) -> "CacheSyncManager | None":
        from ..cli.pytrain import PyTrain

        if cls._instance is None:
            pytrain = PyTrain.current(raise_exception=False)
            if pytrain:
                if pytrain.is_client:
                    log.warning(
                        "Cache sync skipped: the connected server does not advertise cache sync support. "
                        "Upgrade the server or restart it with cache sync enabled to accept client cache files."
                    )
                else:
                    log.warning(
                        "Cache sync skipped: cache sync is disabled or unavailable. Restart without -no_cache_sync."
                    )
        return cls._instance

    @classmethod
    def notify_cache_changed(cls) -> None:
        if cls._instance is not None:
            cls._instance._capture_regenerations()
            cls._instance.enqueue(CacheSyncEvent.LOCAL_CHANGED)

    @classmethod
    def notify_cache_cleared(cls) -> None:
        if cls._instance is not None:
            cls._instance.enqueue(CacheSyncEvent.LOCAL_CLEARED)

    @classmethod
    def stop(cls) -> None:
        with cls._lock:
            if cls._instance is not None:
                cls._instance.shutdown()
                cls._instance = None

    def __init__(
        self,
        *,
        is_server: bool,
        sync_port: int,
        server_ip: str | None,
        server_sync_port: int | None,
        server_advertised_sync: bool | None,
        clients_provider: Callable[[], set[tuple[str, int]]] | None,
        transport: SidecarCacheTransport | None,
        debounce: float = DEFAULT_CACHE_SYNC_DEBOUNCE,
        poll_interval: float = DEFAULT_CACHE_SYNC_POLL,
    ) -> None:
        super().__init__(daemon=True, name=f"{PROGRAM_NAME} Cache Sync Manager")
        self._is_server = is_server
        self._sync_port = sync_port
        self._server_ip = server_ip
        self._server_sync_port = server_sync_port or sync_port
        self._server_advertised_sync = server_advertised_sync
        self._clients_provider = clients_provider or (lambda: set())
        self._transport = transport or SidecarCacheTransport()
        self._debounce = debounce
        self._poll_interval = poll_interval
        self._queue: Queue[tuple[CacheSyncEvent, CachePeer | None]] = Queue()
        self._shutdown = Event()
        self._server: CacheSyncTCPServer | None = None
        self._server_thread: Thread | None = None
        self._delete_tombstones: dict[str, int] = {}
        self._delete_tombstone_lock = Lock()
        self._shutdown_lock = Lock()
        self._regenerations: Queue[dict] = Queue()
        self._distribution = DistributionStore(CacheSyncPaths.current(create=True))
        self._manifest = self._cache_manifest()
        self._sidecar_available = self._start_sidecar()
        self.start()
        self._log_lifecycle("Cache sync manager created")

    def _log_lifecycle(self, event: str) -> None:
        log.debug(
            "%s pid=%s manager=%#x thread=%s role=%s port=%s",
            event,
            os.getpid(),
            id(self),
            current_thread().name,
            "server" if self._is_server else "client",
            self._sync_port,
        )

    @property
    def sidecar_available(self) -> bool:
        return self._sidecar_available

    @property
    def available(self) -> bool:
        return self._sidecar_available and (not self._is_server or self._transport.available)

    def enqueue(self, event: CacheSyncEvent, peer: CachePeer | None = None) -> None:
        self._queue.put((event, peer))

    def force_sync(self) -> None:
        if not self._is_server and self._server_advertised_sync is False:
            log.info("Cache sync skipped: server does not advertise cache sync support")
            return
        if not self._sidecar_available:
            log.info(f"Cache sync skipped: local {PROGRAM_NAME} cache listener is unavailable")
            return
        if self._is_server:
            self._sync_to_clients()
        else:
            self._sync_to_server()
        self._manifest = self._cache_manifest()

    def apply_sync_payload(self, payload: dict) -> None:
        store = getattr(self, "_distribution", None)
        if store is None:
            self._apply_legacy_sync_payload(payload)
            return
        with store.lock:
            # Legacy snapshots can still supply unrelated files, but authority
            # records always win, including durable deletion markers.
            if not self._is_server and payload.get("distribution"):
                store.accept_snapshot(payload["distribution"])
            protected = {(record["cache"], record["path"]) for record in store.state["records"].values()}
            self._apply_legacy_sync_payload(payload, protected_paths=protected)
            store.repair()
            self.mark_cache_synced()

    def _apply_legacy_sync_payload(self, payload: dict, protected_paths: set[tuple[str, str]] | None = None) -> None:
        skip_file_names = self._delete_tombstone_snapshot() if self._is_server else set()
        SidecarCacheTransport.apply_payload(
            CacheSyncPaths.current(create=True),
            payload,
            skip_file_names=skip_file_names,
            protected_paths=protected_paths,
        )
        self.mark_cache_synced()

    def publish_accessory_config(self, content: bytes, **options) -> dict:
        """Publish stored configuration bytes; call from a worker thread.

        This does not reload in-memory accessories. A top-level local override
        is backed up before replacement on every responding node.
        """
        return self.publish_cache_file("config", "accessory_config.json", content, **options)

    def publish_cache_file(self, cache: str, path: str, content: bytes, **options) -> dict:
        """Explicitly publish or regenerate a cache file; blocks for receipts.

        Optional expected_hash compares the server's stored bytes (None means
        expected absent). Omitting it allows an unconditional replacement.
        """
        validate_path(cache, path)
        validate_content(cache, content)
        return self._distribute(cache, path, base64.b64encode(content).decode("ascii"), **options)

    def invalidate_cache_file(self, cache: str, path: str, **options) -> dict:
        """Delete one precise relative path, retaining a durable tombstone.

        Reconnect repairs missed deletions. Explicit publish_cache_file is
        available for external writers; notified cache writers regenerate automatically.
        """
        validate_path(cache, path)
        return self._distribute(cache, path, None, **options)

    def _distribute(self, cache: str, path: str, content: str | None, **options) -> dict:
        if set(options) - {"expected_hash"}:
            raise TypeError("only expected_hash is supported")
        request = {"cache": cache, "path": path, "content": content, **options}
        if self._is_server:
            return self.handle_distribution("distribute", request)
        if not self._server_ip or self._server_advertised_sync is False:
            return {"status": "unavailable", "nodes": {}, "accepted": False}
        return self._distribution_request(self._server_ip, self._server_sync_port, "distribute", request)

    def _distribution_request(self, host: str, port: int, command: str, body: dict) -> dict:
        try:
            hello = self.sidecar_request(host, port, {"command": "hello"})
            if not isinstance(hello, dict):
                raise ValueError("invalid cache capability response")
            if hello.get("distribution_version") != DISTRIBUTION_VERSION:
                return {"status": "unsupported", "accepted": False}
            raw = json.dumps(body).encode()
            if len(raw) > DEFAULT_CACHE_SYNC_MAX_PAYLOAD:
                return {"status": "failed", "accepted": False, "error": "distribution payload too large"}
            response = self.sidecar_request(
                host,
                port,
                {"command": command, "content_length": len(raw)},
                raw,
                timeout=DEFAULT_CACHE_SYNC_TIMEOUT,
            )
            if not isinstance(response, dict):
                raise ValueError("invalid cache distribution receipt")
            if "status" in response and not isinstance(response["status"], str):
                raise ValueError("invalid cache distribution status")
            return (
                response
                if "status" in response
                else {"status": "failed", "accepted": False, "error": response.get("error", "missing receipt")}
            )
        except (ValueError, TypeError) as error:
            return {"status": "failed", "accepted": None, "error": str(error)}
        except TimeoutError as error:
            return {"status": "timeout", "accepted": None, "error": str(error)}
        except OSError as error:
            return {
                "status": "offline",
                "accepted": False if isinstance(error, ConnectionRefusedError) else None,
                "error": str(error),
            }

    def handle_distribution(self, command: str, body: dict) -> dict:
        store = self._distribution
        with store.lock:
            if command == "commit":
                if self._is_server:
                    raise ValueError("the server does not accept peer authority commits")
                try:
                    store.accept_snapshot(body["state"])
                except (OSError, ValueError) as error:
                    return {"status": "failed", "error": str(error)}
                return store.outcome(body["cache"], body["path"])
            if not self._is_server:
                raise ValueError("distribution requests must be sent to the server")
            # Capture the target set once. Each receipt confirms this server
            # revision, rather than merely acknowledging a queued request.
            peers = sorted(
                {CachePeer(host, self._sync_port) for host, _ in self._clients_provider()},
                key=lambda peer: (peer.host, peer.port),
            )
            try:
                result = store.commit(body)
            except (OSError, ValueError) as error:
                return {
                    "status": "failed",
                    "accepted": False,
                    "nodes": {"server": {"status": "failed", "error": str(error)}},
                }
            if result["status"] == "conflict":
                return {**result, "accepted": False, "nodes": {}}
            nodes = {"server": store.outcome(body["cache"], body["path"])}
            if result["status"] == "failed":
                nodes["server"] = {**nodes["server"], "status": "failed", "error": result["error"]}
            snapshot = {"state": store.snapshot(), "cache": body["cache"], "path": body["path"]}
            for peer in peers:
                nodes[f"{peer.host}:{peer.port}"] = self._distribution_request(peer.host, peer.port, "commit", snapshot)
            confirmed = all(
                node["status"] in {"confirmed", "stored_but_overridden"}
                and node.get("hash") == result["hash"]
                and node.get("revision") == result["revision"]
                and (body["cache"] != "config" or body["content"] is None or node.get("active_hash") == result["hash"])
                for node in nodes.values()
            )
            self.mark_cache_synced()
            return {
                **result,
                "status": result["status"] if confirmed else "partial",
                "accepted": True,
                "epoch": store.state["epoch"],
                "nodes": nodes,
            }

    # noinspection PyProtectedMember
    def delete_cache_file(self, file_name: str, *, propagate: bool = True, log_not_found: bool = True) -> int:
        file_name = SidecarCacheTransport._safe_file_name(file_name)
        if propagate and self._is_server:
            self._add_delete_tombstone(file_name)
            try:
                deleted = self._delete_local_cache_file(file_name, log_not_found=log_not_found)
                self._delete_from_clients(file_name)
                return deleted
            finally:
                self._remove_delete_tombstone(file_name)
                self._manifest = self._cache_manifest()

        deleted = self._delete_local_cache_file(file_name, log_not_found=log_not_found)
        if propagate:
            self._delete_from_server(file_name)
        self._manifest = self._cache_manifest()
        return deleted

    def shutdown(self) -> None:
        with self._shutdown_lock:
            self._shutdown.set()
            self._sidecar_available = False
            self._log_lifecycle("Cache sync stop attempt")
            if current_thread() is self or current_thread() is self._server_thread:
                raise RuntimeError("Cache sync cannot stop from its own thread")
            if self._server is not None:
                if self._server_thread is not None and self._server_thread.ident is not None:
                    self._server.shutdown()
                self._server.server_close()
                self._server = None
            if self._server_thread is not None:
                self._join_owned_thread(self._server_thread)
                self._server_thread = None
            self._join_owned_thread(self)
            self._log_lifecycle("Cache sync stop completed")

    @staticmethod
    def _join_owned_thread(thread: Thread) -> None:
        if thread.ident is not None:
            thread.join(timeout=2.0)
        if thread.is_alive():
            raise RuntimeError(f"Cache sync thread did not terminate: {thread.name}")

    def _start_sidecar(self) -> bool:
        started = False
        try:
            self._server = CacheSyncTCPServer(("", self._sync_port), CacheSyncHandler, self)
            self._server_thread = Thread(
                target=self._server.serve_forever,
                daemon=True,
                name=f"{PROGRAM_NAME} Cache",
            )
            self._server_thread.start()
            started = True
        except (OSError, RuntimeError) as e:
            log.warning("Cache sync disabled: unable to listen on port %s: %s", self._sync_port, e)
            return False
        finally:
            if not started and self._server is not None:
                if self._server_thread is None or self._server_thread.ident is None:
                    self._server.server_close()
                    self._server = None
                    self._server_thread = None
        log.info("%s cache listening on port %s", PROGRAM_NAME, self._sync_port)
        return True

    def run(self) -> None:
        if not self._is_server and self._server_ip and self._server_advertised_sync is not False:
            self.enqueue(CacheSyncEvent.LOCAL_CHANGED)

        next_poll = monotonic() + self._poll_interval
        while not self._shutdown.is_set():
            timeout = max(0.1, min(0.5, next_poll - monotonic()))
            try:
                event, peer = self._queue.get(timeout=timeout)
            except Empty:
                if monotonic() >= next_poll:
                    self._poll_for_changes()
                    next_poll = monotonic() + self._poll_interval
                continue
            try:
                self._drain_debounce()
                self._handle_event(event, peer)
                self._manifest = self._cache_manifest()
            finally:
                self._queue.task_done()

    def _drain_debounce(self) -> None:
        deadline = monotonic() + self._debounce
        while not self._shutdown.is_set():
            remaining = deadline - monotonic()
            if remaining <= 0:
                return
            try:
                self._queue.get(timeout=remaining)
                self._queue.task_done()
                deadline = monotonic() + self._debounce
            except Empty:
                return

    def _capture_regenerations(self) -> None:
        """Capture actual cache-writer output, never untrusted sync uploads."""
        store = self._distribution
        with store.lock:
            for record in store.state["records"].values():
                if record["cache"] == "config":
                    continue
                try:
                    target = store.target(record["cache"], record["path"])
                    if not target.is_file():
                        continue
                    with target.open("rb") as stream:
                        content = stream.read(MAX_CONTENT + 1)
                    validate_content(record["cache"], content)
                    encoded = base64.b64encode(content).decode("ascii")
                    if encoded != record["content"]:
                        self._regenerations.put(
                            {
                                "cache": record["cache"],
                                "path": record["path"],
                                "content": encoded,
                                "observed_generation": [store.state["epoch"], record["revision"]],
                            }
                        )
                except (OSError, ValueError) as error:
                    log.warning("Cache regeneration skipped for %s/%s: %s", record["cache"], record["path"], error)

    def _publish_regenerations(self) -> None:
        while True:
            try:
                request = self._regenerations.get_nowait()
            except Empty:
                return
            if self._is_server:
                self.handle_distribution("distribute", request)
            elif self._server_ip:
                self._distribution_request(self._server_ip, self._server_sync_port, "distribute", request)

    def _handle_event(self, event: CacheSyncEvent, peer: CachePeer | None) -> None:
        if hasattr(self, "_regenerations"):
            self._publish_regenerations()
        if self._is_server:
            if event == CacheSyncEvent.CLIENT_CONNECTED and peer is not None:
                self._sync_to_client(peer)
            else:
                self._sync_to_clients()
        elif event in {CacheSyncEvent.LOCAL_CHANGED, CacheSyncEvent.LOCAL_CLEARED}:
            self._sync_to_server()

    def _poll_for_changes(self) -> None:
        self.sync_shared_environment()
        manifest = self._cache_manifest()
        if manifest != self._manifest:
            self.enqueue(CacheSyncEvent.LOCAL_CHANGED)
            self._manifest = manifest

    def _sync_to_server(self) -> None:
        if not self._server_ip:
            return
        self.sync_shared_environment()
        remote_paths = self._probe(self._server_ip, self._server_sync_port)
        if remote_paths is None:
            return
        if self._transport.sync_to_peer(
            self._server_ip, self._server_sync_port, CacheSyncPaths.current(create=True), remote_paths, delete=False
        ):
            self._notify_peer_changed(self._server_ip, self._server_sync_port)

    def shared_environment_snapshot(self) -> dict:
        """Serve the current server file, never a client's local credentials."""
        if not self._is_server:
            return {"ok": False}
        root = CacheSyncPaths.current().config
        values = read_shared_environment(root / "shared.env") if root else None
        return {"ok": values is not None, "values": values}

    def sync_shared_environment(self) -> bool:
        """Pull from the selected server using the existing bounded sidecar RPC.

        This runs in the cache worker. It does not alter captured runtime settings,
        create threads/listeners, or publish a client's credentials upstream.
        """
        if self._is_server or not self._server_ip or self._server_advertised_sync is False:
            return False
        if self._shutdown.is_set():
            return False
        try:
            response = self.sidecar_request(
                self._server_ip,
                self._server_sync_port,
                {"command": "shared_env"},
                timeout=min(DEFAULT_CACHE_SYNC_CONNECT_TIMEOUT, 0.5),
            )
            if self._shutdown.is_set() or not response.get("ok"):
                return False
            root = CacheSyncPaths.current().config
            if root is None:
                return False
            changed = store_shared_environment(root / "shared.env", response.get("values"))
            if changed:
                active_env = Path.cwd() / ".env"
                if active_env.is_file():
                    merge_shared_environment(active_env)
                log.info("Shared environment cache updated; restart consumers to reload settings")
            return True
        except Exception:
            # Keep error details and response data out of logs: they may contain keys.
            log.debug("Shared environment sync unavailable; retaining the local copy")
            return False

    def _sync_to_clients(self) -> None:
        for client_ip, _client_port in self._clients_provider():
            self._sync_to_client(CachePeer(client_ip, self._sync_port))

    def _sync_to_client(self, peer: CachePeer) -> None:
        remote_paths = self._probe(peer.host, peer.port)
        if remote_paths is None:
            return
        self._transport.sync_to_peer(
            peer.host,
            peer.port,
            CacheSyncPaths.current(create=True),
            remote_paths,
            delete=True,
        )

    @staticmethod
    def _delete_local_cache_file(file_name: str, *, log_not_found: bool = True) -> int:
        deleted = SidecarCacheTransport.delete_matching_files(CacheSyncPaths.current(create=False), file_name)
        if deleted:
            log.info("Deleted %s cache file%s named %s", deleted, "" if deleted == 1 else "s", file_name)
        elif log_not_found:
            log.info("No cache files named %s found", file_name)
        return deleted

    def _delete_from_server(self, file_name: str) -> None:
        if not self._server_ip:
            return
        if self._server_advertised_sync is False:
            log.info("Cache delete propagation skipped: server does not advertise cache sync support")
            return
        self._transport.delete_from_peer(self._server_ip, self._server_sync_port, file_name, propagate=True)

    def _delete_from_clients(self, file_name: str) -> None:
        for client_ip, _client_port in self._clients_provider():
            self._transport.delete_from_peer(client_ip, self._sync_port, file_name, propagate=False)

    def _add_delete_tombstone(self, file_name: str) -> None:
        lock = self._get_delete_tombstone_lock()
        with lock:
            self._delete_tombstones[file_name] = self._delete_tombstones.get(file_name, 0) + 1

    def _remove_delete_tombstone(self, file_name: str) -> None:
        lock = self._get_delete_tombstone_lock()
        with lock:
            count = self._delete_tombstones.get(file_name, 0)
            if count <= 1:
                self._delete_tombstones.pop(file_name, None)
            else:
                self._delete_tombstones[file_name] = count - 1

    def _delete_tombstone_snapshot(self) -> set[str]:
        lock = self._get_delete_tombstone_lock()
        with lock:
            return set(self._delete_tombstones)

    def _get_delete_tombstone_lock(self) -> Lock:
        lock = getattr(self, "_delete_tombstone_lock", None)
        if lock is None:
            lock = Lock()
            self._delete_tombstone_lock = lock
        if not hasattr(self, "_delete_tombstones"):
            self._delete_tombstones = {}
        return lock

    def _probe(self, host: str, port: int) -> CacheSyncPaths | None:
        try:
            response = self.sidecar_request(host, port, {"command": "hello"})
            if response.get("ok") is True and response.get("cache_sync") is True:
                return CacheSyncPaths.from_wire_dict(response.get("paths") or {})
        except OSError:
            log.debug("Cache sync peer unavailable at %s:%s", host, port)
        except Exception as e:
            log.debug("Cache sync probe failed for %s:%s: %s", host, port, e)
        return None

    def _notify_peer_changed(self, host: str, port: int) -> None:
        try:
            self.sidecar_request(host, port, {"command": "changed"})
        except Exception as e:
            log.debug("Cache sync changed notification failed for %s:%s: %s", host, port, e)

    @staticmethod
    def sidecar_request(
        host: str,
        port: int,
        payload: dict,
        body: bytes | None = None,
        *,
        timeout: float = DEFAULT_CACHE_SYNC_CONNECT_TIMEOUT,
    ) -> dict:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            if body:
                sock.sendall(body)
            with sock.makefile("rb") as f:
                raw = f.readline(DEFAULT_CACHE_SYNC_MAX_PAYLOAD + 1)
                if len(raw) > DEFAULT_CACHE_SYNC_MAX_PAYLOAD:
                    raise ValueError("cache response exceeds payload limit")
        return json.loads(raw.decode("utf-8")) if raw else {}

    def mark_cache_synced(self) -> None:
        self._manifest = self._cache_manifest()

    # noinspection PyProtectedMember
    @staticmethod
    def _cache_manifest() -> tuple[tuple[str, int, int], ...]:
        entries: list[tuple[str, int, int]] = []
        paths = CacheSyncPaths.current(create=False)
        for cache_name, root in (
            ("engine_info", paths.engine_info),
            ("engine_images", paths.engine_images),
            ("config", paths.config),
        ):
            if root is None or not root.is_dir():
                continue
            for path in SidecarCacheTransport._iter_sync_files(cache_name, root):
                try:
                    stat = path.stat()
                    rel = path.relative_to(root).as_posix()
                    entries.append((f"{cache_name}/{rel}", stat.st_size, stat.st_mtime_ns))
                except OSError:
                    continue
        return tuple(sorted(entries))


def default_cache_sync_port(server_port: int | None = DEFAULT_SERVER_PORT) -> int:
    server_port = server_port or DEFAULT_SERVER_PORT
    return int(server_port) + 100
