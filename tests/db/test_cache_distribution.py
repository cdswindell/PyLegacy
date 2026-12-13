"""Receipts use real loopback sockets and explicit request completion barriers."""

import base64
from contextlib import contextmanager
from queue import Queue
from threading import Thread
from unittest.mock import Mock

import pytest

from src.pytrain.db.cache_distribution import DistributionStore, content_hash
from src.pytrain.db.cache_sync import CacheSyncManager, CacheSyncPaths, CacheSyncTCPServer, CacheSyncHandler


# noinspection PyProtectedMember
@contextmanager
def distribution_node(root, *, is_server):
    """Own only the sidecar under test, avoiding unrelated polling workers."""
    manager = object.__new__(CacheSyncManager)
    manager._is_server = is_server
    manager._distribution = DistributionStore(CacheSyncPaths(root / "info", root / "images", root / "config"))
    manager._clients_provider = lambda: set()
    manager._regenerations = Queue()
    manager._server_advertised_sync = True
    manager.mark_cache_synced = Mock()
    server = CacheSyncTCPServer(("127.0.0.1", 0), CacheSyncHandler, manager)
    # Assertions wait for protocol receipts; this interval only bounds idle shutdown.
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    manager._sync_port = server.server_address[1]
    try:
        yield manager, server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        assert not thread.is_alive()


@pytest.fixture(autouse=True)
def layout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return b'{"accessories": []}'


# noinspection PyProtectedMember
def test_client_publication_confirms_active_file_backup_and_idempotent_retry(tmp_path, layout):
    active = tmp_path / "accessory_config.json"
    prior = b'{"accessories": [{"instance_id": "old", "type": "milk_loader"}]}'
    active.write_bytes(prior)
    with distribution_node(tmp_path / "server", is_server=True) as (server, server_port):
        with distribution_node(tmp_path / "client", is_server=False) as (client, client_port):
            server._sync_port = client_port
            server._clients_provider = lambda: {("127.0.0.1", 1234)}
            client._server_ip = "127.0.0.1"
            client._server_sync_port = server_port
            receipt = client.publish_accessory_config(layout)
            assert receipt["accepted"] is True
            assert receipt["status"] == "committed"
            assert len(receipt["nodes"]) == 2
            assert all(node["active_hash"] == content_hash(layout) for node in receipt["nodes"].values())
            assert active.read_bytes() == layout
            backups = list(tmp_path.glob("accessory_config.json.backup-*"))
            assert len(backups) == 1
            assert backups[0].read_bytes() == prior
            retry = client.publish_accessory_config(layout)
            assert retry["status"] == "unchanged"
            assert retry["revision"] == receipt["revision"]
            assert list(tmp_path.glob("accessory_config.json.backup-*")) == backups
            conflict = client.publish_accessory_config(layout, expected_hash="stale")
            assert conflict["status"] == "conflict"
            assert conflict["accepted"] is False


# noinspection PyProtectedMember
def test_receipts_distinguish_unsupported_and_offline_peers(tmp_path, layout):
    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        server._clients_provider = lambda: {("unsupported", 1), ("offline", 1)}
        real_request = server.sidecar_request

        def request(host, port, payload, body=None, **options):
            if host == "unsupported":
                return {"ok": True, "cache_sync": True}
            if host == "offline":
                raise ConnectionRefusedError("test offline node")
            return real_request(host, port, payload, body, **options)

        server.sidecar_request = request
        receipt = server.publish_accessory_config(layout)
        assert receipt["accepted"] is True
        assert receipt["status"] == "partial"
        statuses = {node["status"] for node in receipt["nodes"].values()}
        assert statuses == {"confirmed", "unsupported", "offline"}


# noinspection PyProtectedMember
def test_invalidation_blocks_old_upload_and_notified_writer_regenerates(tmp_path, monkeypatch):
    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        store = server._distribution
        path = store.target("engine_info", "42.json")
        path.parent.mkdir(parents=True)
        path.write_bytes(b"old")
        deleted = server.invalidate_cache_file("engine_info", "42.json")
        assert deleted["status"] == "committed"
        assert not path.exists()
        old = {
            "caches": ["engine_info"],
            "files": [{"cache": "engine_info", "path": "42.json", "content": base64.b64encode(b"old").decode()}],
        }
        monkeypatch.setattr(CacheSyncPaths, "current", lambda create=False: store.paths)
        server.apply_sync_payload(old)
        assert not path.exists()
        # The instrumented writer has observed the tombstone and creates a new generation.
        path.write_bytes(b"fresh")
        server._capture_regenerations()
        server._publish_regenerations()
        assert path.read_bytes() == b"fresh"
        assert store.state["revision"] == deleted["revision"] + 1
        server.apply_sync_payload(old)
        assert path.read_bytes() == b"fresh"
        path.write_bytes(b"refreshed")
        server._capture_regenerations()
        server._publish_regenerations()
        assert path.read_bytes() == b"refreshed"
        assert store.state["revision"] == deleted["revision"] + 2
        restored = DistributionStore(store.paths)
        assert restored.state == store.state


# noinspection PyProtectedMember
def test_stale_regeneration_token_cannot_overwrite_later_publication(tmp_path):
    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        server.invalidate_cache_file("engine_images", "42.jpg")
        store = server._distribution
        token = [store.state["epoch"], store.state["revision"]]
        server.publish_cache_file("engine_images", "42.jpg", b"newer")
        result = server.handle_distribution(
            "distribute",
            {
                "cache": "engine_images",
                "path": "42.jpg",
                "content": base64.b64encode(b"late").decode(),
                "observed_generation": token,
            },
        )
        assert result["status"] == "conflict"
        assert store.target("engine_images", "42.jpg").read_bytes() == b"newer"


@pytest.mark.parametrize(
    "cache,path",
    [
        ("config", "../accessory_config.json"),
        ("config", "other.json"),
        ("unknown", "42.jpg"),
        ("engine_images", "/tmp/42.jpg"),
        ("engine_info", ".cache-distribution.state"),
    ],
)
def test_rejects_unregistered_or_unsafe_paths(tmp_path, cache, path):
    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        with pytest.raises(ValueError):
            server.invalidate_cache_file(cache, path)


def test_rejects_invalid_accessory_json_before_writing(tmp_path):
    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        with pytest.raises(ValueError, match="accessories list"):
            server.publish_accessory_config(b"{}")
        assert not (tmp_path / "server" / "config" / "accessory_config.json").exists()


# noinspection PyProtectedMember
def test_backup_failure_reports_partial_and_retry_repairs_same_revision(tmp_path, layout, monkeypatch):
    from src.pytrain.db import cache_distribution

    active = tmp_path / "accessory_config.json"
    prior = b'{"accessories": [{"instance_id": "prior", "type": "milk_loader"}]}'
    active.write_bytes(prior)
    write = cache_distribution.atomic_write

    def fail_backup(path, content):
        if ".backup-" in path.name:
            raise PermissionError("backup is not writable")
        write(path, content)

    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        monkeypatch.setattr(cache_distribution, "atomic_write", fail_backup)
        failed = server.publish_accessory_config(layout)
        assert failed["status"] == "partial"
        assert failed["nodes"]["server"]["status"] == "failed"
        assert active.read_bytes() == prior
        monkeypatch.setattr(cache_distribution, "atomic_write", write)
        repaired = server.publish_accessory_config(layout)
        assert repaired["status"] == "unchanged"
        assert repaired["revision"] == failed["revision"]
        assert active.read_bytes() == layout


# noinspection PyProtectedMember
def test_timeout_receipt_does_not_claim_confirmation(tmp_path, layout):
    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        server._clients_provider = lambda: {("slow", 1)}
        server.sidecar_request = Mock(side_effect=TimeoutError("test deadline"))
        receipt = server.publish_accessory_config(layout)
        assert receipt["status"] == "partial"
        assert receipt["accepted"] is True
        assert receipt["nodes"][f"slow:{server._sync_port}"]["status"] == "timeout"


@pytest.mark.parametrize(
    "method,arguments",
    [
        ("publish_accessory_config", (b'{"accessories": []}',)),
        ("invalidate_cache_file", ("engine_info", "42.json")),
    ],
)
# noinspection PyProtectedMember
def test_pytrain_public_facade_reports_unavailable_and_delegates(method, arguments):
    from src.pytrain.cli.pytrain import PyTrain

    pytrain = object.__new__(PyTrain)
    pytrain._cache_sync_manager = None
    assert getattr(pytrain, method)(*arguments)["status"] == "unavailable"
    manager = Mock()
    pytrain._cache_sync_manager = manager
    expected = {"status": "committed", "accepted": True}
    getattr(manager, method).return_value = expected
    assert getattr(pytrain, method)(*arguments, expected_hash=None) == expected
    getattr(manager, method).assert_called_once_with(*arguments, expected_hash=None)


# noinspection PyProtectedMember
def test_journal_failure_does_not_accept_or_leave_an_unpersisted_revision(tmp_path, layout, monkeypatch):
    from src.pytrain.db import cache_distribution

    write = cache_distribution.atomic_write

    def fail_journal(path, content):
        if path.name == ".cache-distribution.state":
            raise PermissionError("journal is not writable")
        write(path, content)

    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        monkeypatch.setattr(cache_distribution, "atomic_write", fail_journal)
        failed = server.publish_accessory_config(layout)
        assert failed["status"] == "failed"
        assert failed["accepted"] is False
        assert server._distribution.state["revision"] == 0
        monkeypatch.setattr(cache_distribution, "atomic_write", write)
        retried = server.publish_accessory_config(layout)
        assert retried["status"] == "committed"
        assert retried["revision"] == 1


# noinspection PyProtectedMember
def test_legacy_snapshot_never_writes_or_unlinks_managed_path(tmp_path, monkeypatch):
    from pathlib import Path

    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        store = server._distribution
        server.publish_cache_file("engine_info", "managed/42.json", b"authoritative")
        managed = store.target("engine_info", "managed/42.json")
        server.invalidate_cache_file("engine_info", "managed/deleted.json")
        invalidated = store.target("engine_info", "managed/deleted.json")
        unrelated = store.target("engine_info", "other/42.json")
        write_bytes, unlink = Path.write_bytes, Path.unlink

        def guarded_write(path: Path, content: bytes) -> int:
            assert path not in {managed, invalidated}, "Legacy bytes must never reach a managed path"
            # Invoke the saved unbound descriptor to avoid recursing through the spy.
            # noinspection PyTypeChecker
            return write_bytes(path, content)

        def guarded_unlink(path: Path, *arguments, **options) -> None:
            assert path != managed, "Legacy deletion must never target the managed path"
            # Invoke the saved unbound descriptor to avoid recursing through the spy.
            # noinspection PyTypeChecker
            unlink(path, *arguments, **options)

        monkeypatch.setattr(Path, "write_bytes", guarded_write)
        monkeypatch.setattr(Path, "unlink", guarded_unlink)
        monkeypatch.setattr(CacheSyncPaths, "current", lambda create=False: store.paths)
        server.apply_sync_payload(
            {
                "delete": True,
                "caches": ["engine_info"],
                "files": [
                    {"cache": "engine_info", "path": "managed/42.json", "content": base64.b64encode(b"stale").decode()},
                    {
                        "cache": "engine_info",
                        "path": "managed/deleted.json",
                        "content": base64.b64encode(b"resurrected").decode(),
                    },
                    {
                        "cache": "engine_info",
                        "path": "other/42.json",
                        "content": base64.b64encode(b"ordinary").decode(),
                    },
                ],
            }
        )
        assert managed.read_bytes() == b"authoritative"
        assert unrelated.read_bytes() == b"ordinary"
        assert not invalidated.exists()
        server.apply_sync_payload({"delete": True, "caches": ["engine_info"], "files": []})
        assert managed.read_bytes() == b"authoritative"
        assert not unrelated.exists()


# noinspection PyProtectedMember
def test_startup_resource_repair_failure_is_retained_and_other_resources_recover(tmp_path, layout, monkeypatch):
    from src.pytrain.db import cache_distribution

    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        server.publish_accessory_config(layout)
        server.publish_cache_file("engine_info", "42.json", b"authoritative")
        paths = server._distribution.paths
        active = tmp_path / "accessory_config.json"
        active.write_bytes(b"local prior version")
        engine = paths.engine_info / "42.json"
        engine.write_bytes(b"interrupted replacement")
        write = cache_distribution.atomic_write

        def fail_backup(path, content):
            if ".backup-" in path.name:
                raise PermissionError("startup backup is not writable")
            write(path, content)

        monkeypatch.setattr(cache_distribution, "atomic_write", fail_backup)
        restored = DistributionStore(paths)
        assert restored.outcome("config", "accessory_config.json")["status"] == "failed"
        assert restored.outcome("engine_info", "42.json")["status"] == "confirmed"
        assert engine.read_bytes() == b"authoritative"
        assert active.read_bytes() == b"local prior version"
        monkeypatch.setattr(cache_distribution, "atomic_write", write)
        restored.repair()
        assert restored.outcome("config", "accessory_config.json")["status"] == "confirmed"
        assert active.read_bytes() == layout


@pytest.mark.parametrize(
    "responses",
    [
        [[]],
        [{"distribution_version": 1}, []],
        [{"distribution_version": 1}, "invalid receipt"],
        [ValueError("malformed JSON response")],
    ],
)
# noinspection PyProtectedMember
def test_malformed_peer_response_returns_failed_receipt(tmp_path, responses):
    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        server.sidecar_request = Mock(side_effect=responses)
        receipt = server._distribution_request("peer", 1234, "distribute", {})
        assert receipt["status"] == "failed"
        assert receipt["accepted"] is None


# noinspection PyProtectedMember
def test_peer_request_preserves_genuine_cancellation(tmp_path):
    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        server.sidecar_request = Mock(side_effect=KeyboardInterrupt)
        with pytest.raises(KeyboardInterrupt):
            server._distribution_request("peer", 1234, "distribute", {})


# noinspection PyProtectedMember
def test_regeneration_read_failures_and_oversize_preserve_other_captures_and_legacy_event(
    tmp_path, monkeypatch, caplog
):
    from pathlib import Path
    from io import BytesIO
    from src.pytrain.db.cache_distribution import MAX_CONTENT
    from src.pytrain.db.cache_sync import CacheSyncEvent

    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        for name in ("unreadable.json", "oversized.json", "healthy.json"):
            server.publish_cache_file("engine_info", name, b"prior")
        store = server._distribution
        unreadable = store.target("engine_info", "unreadable.json")
        oversized = store.target("engine_info", "oversized.json")
        healthy = store.target("engine_info", "healthy.json")
        healthy.write_bytes(b"fresh")
        open_file = Path.open
        reads = {}

        class RecordingReader(BytesIO):
            def __init__(self, path, content):
                super().__init__(content)
                self.path = path

            def read(self, size=-1):
                reads.setdefault(self.path, []).append(size)
                return super().read(size)

        def guarded_open(path: Path, *arguments, **options):
            if path == unreadable:
                raise PermissionError("regenerated file is unreadable")
            if path == oversized:
                return RecordingReader(path, b"x" * (MAX_CONTENT + 1))
            if path == healthy:
                return RecordingReader(path, b"fresh")
            # Invoke the saved unbound descriptor to avoid recursing through the spy.
            # noinspection PyTypeChecker
            return open_file(path, *arguments, **options)

        monkeypatch.setattr(Path, "open", guarded_open)
        monkeypatch.setattr(CacheSyncManager, "_instance", server)
        server._queue = Queue()
        CacheSyncManager.notify_cache_changed()
        assert server._queue.get_nowait() == (CacheSyncEvent.LOCAL_CHANGED, None)
        captured = server._regenerations.get_nowait()
        assert captured["path"] == "healthy.json"
        assert base64.b64decode(captured["content"]) == b"fresh"
        assert server._regenerations.empty()
        assert reads == {oversized: [MAX_CONTENT + 1], healthy: [MAX_CONTENT + 1]}
        assert "regenerated file is unreadable" in caplog.text
        assert "exceeds distribution limit" in caplog.text
        server._regenerations.put(captured)
        server._publish_regenerations()
        assert store.state["records"]["engine_info/healthy.json"]["hash"] == content_hash(b"fresh")


# noinspection PyProtectedMember
def test_regeneration_capture_preserves_genuine_cancellation(tmp_path, monkeypatch):
    from pathlib import Path

    with distribution_node(tmp_path / "server", is_server=True) as (server, _):
        server.publish_cache_file("engine_info", "42.json", b"prior")
        monkeypatch.setattr(Path, "open", Mock(side_effect=KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            server._capture_regenerations()
