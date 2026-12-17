"""Shared settings use the existing cache listener and lifecycle ownership."""

import json
from threading import Event, Thread
from unittest.mock import Mock

import pytest
from dotenv import dotenv_values

from src.pytrain.db import cache_sync as module
from src.pytrain.db.cache_sync import (
    CacheSyncHandler,
    CacheSyncManager,
    CacheSyncPaths,
    CacheSyncTCPServer,
    SidecarCacheTransport,
)
from src.pytrain.db.prod_info import ProdInfo
from src.pytrain_env import read_shared_environment, store_shared_environment


# noinspection PyProtectedMember
# Inert worker state exercises public sync APIs without starting PyTrain or hardware.
def inert_manager(*, is_server=False, port=5210):
    manager = object.__new__(CacheSyncManager)
    manager._is_server = is_server
    manager._server_ip = "127.0.0.1"
    manager._server_sync_port = port
    manager._server_advertised_sync = True
    stopped = Event()
    manager._shutdown = stopped
    return manager, stopped


@pytest.fixture
def cache_paths(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CONFIG_CACHE_DIR", raising=False)
    monkeypatch.setenv("PYTRAIN_CACHE_DIR", str(tmp_path / "cache"))
    paths = CacheSyncPaths(tmp_path / "cache/engine_info", tmp_path / "cache/engine_images", tmp_path / "cache/config")
    for path in paths.iter_existing_or_configured():
        path.mkdir(parents=True)
    monkeypatch.setattr(module, "CONFIG_CACHE_DIR", str(paths.config))
    return paths


def test_server_snapshot_filters_app_settings_and_clients_do_not_serve(cache_paths):
    common = cache_paths.config / "shared.env"
    common.write_text("OPENAI_API_KEY=shared-key\nAPI_TOKEN=private-app-token\nSECRET_KEY=private-app-secret\n")
    server, _ = inert_manager(is_server=True)
    assert server.shared_environment_snapshot() == {"ok": True, "values": {"OPENAI_API_KEY": "shared-key"}}
    client, _ = inert_manager()
    assert client.shared_environment_snapshot() == {"ok": False}
    common.unlink()
    assert server.shared_environment_snapshot()["ok"] is False


def test_real_sidecar_pull_merges_only_shared_keys_and_tracks_server_changes(cache_paths, monkeypatch, tmp_path):
    source = tmp_path / "server.env"
    source.write_text("OPENAI_API_KEY=server-key\nAPI_TOKEN=never-transfer\n")
    server_manager, _ = inert_manager(is_server=True)
    monkeypatch.setattr(
        server_manager, "shared_environment_snapshot", lambda: {"ok": True, "values": read_shared_environment(source)}
    )
    server = CacheSyncTCPServer(("127.0.0.1", 0), CacheSyncHandler, server_manager)
    worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    worker.start()
    local = tmp_path / ".env"
    local.write_text("# Keep app settings\nAPI_TOKEN=client-token\nOPENAI_API_KEY=old\n")
    client, _ = inert_manager(port=server.server_address[1])
    try:
        assert client.sync_shared_environment()
        assert dotenv_values(cache_paths.config / "shared.env") == {"OPENAI_API_KEY": "server-key"}
        assert dotenv_values(local) == {"API_TOKEN": "client-token", "OPENAI_API_KEY": "server-key"}
        source.write_text("LIONEL_API_KEY=replacement-server-key\n")
        assert client.sync_shared_environment()
        assert dotenv_values(cache_paths.config / "shared.env") == {"LIONEL_API_KEY": "replacement-server-key"}
        assert dotenv_values(local)["LIONEL_API_KEY"] == "replacement-server-key"
        assert dotenv_values(local)["API_TOKEN"] == "client-token"
        assert local.read_text().startswith("# Keep app settings\n")
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)
    assert not worker.is_alive()


@pytest.mark.parametrize(
    "response", [{}, {"ok": False}, {"ok": True, "values": {"API_TOKEN": "forbidden"}}, {"ok": True, "values": []}]
)
def test_missing_older_or_invalid_server_keeps_local_copy(cache_paths, monkeypatch, response):
    common = cache_paths.config / "shared.env"
    common.write_text("OPENAI_API_KEY=keep\n")
    client, _ = inert_manager()
    monkeypatch.setattr(client, "sidecar_request", Mock(return_value=response))
    assert not client.sync_shared_environment()
    assert common.read_text() == "OPENAI_API_KEY=keep\n"


def test_transfer_failure_is_bounded_and_never_logs_credentials(cache_paths, monkeypatch, caplog):
    client, _ = inert_manager()
    request = Mock(side_effect=OSError("sensitive-value-must-not-be-logged"))
    monkeypatch.setattr(client, "sidecar_request", request)
    with caplog.at_level("DEBUG", logger=module.log.name):
        assert not client.sync_shared_environment()
    assert request.call_args.kwargs["timeout"] <= 0.5
    assert "sensitive-value-must-not-be-logged" not in caplog.text


@pytest.mark.parametrize("during_request", [False, True])
def test_shutdown_skips_transfer_or_discards_inflight_response(cache_paths, monkeypatch, during_request):
    client, stopped = inert_manager()

    def response(*args, **kwargs):
        stopped.set()
        return {"ok": True, "values": {"OPENAI_API_KEY": "too-late"}}

    request = Mock(side_effect=response)
    monkeypatch.setattr(client, "sidecar_request", request)
    if not during_request:
        stopped.set()
    assert not client.sync_shared_environment()
    assert not (cache_paths.config / "shared.env").exists()
    assert request.call_count == int(during_request)


def test_ordinary_payload_excludes_shared_file_and_cache_clear_preserves_it(cache_paths, monkeypatch):
    common = cache_paths.config / "shared.env"
    common.write_text("OPENAI_API_KEY=private-value\n")
    (cache_paths.engine_info / "123.json").write_text("{}")
    payload = SidecarCacheTransport.build_payload(cache_paths, cache_paths, delete=True)
    assert "private-value" not in json.dumps(payload)
    assert all(item["path"] != "shared.env" for item in payload["files"])
    monkeypatch.setattr(module.prod_info, "ENGINE_INFO_CACHE_DIR", str(cache_paths.engine_info))
    monkeypatch.setattr(module.prod_info, "ENGINE_IMAGES_CACHE_DIR", str(cache_paths.engine_images))
    monkeypatch.setattr(module.prod_info, "_notify_cache_changed", lambda **kwargs: None)
    ProdInfo.clear_caches(preserve_custom=False)
    assert common.read_text() == "OPENAI_API_KEY=private-value\n"
    assert not (cache_paths.engine_info / "123.json").exists()


def test_empty_snapshot_removes_cached_keys_without_deleting_other_local_settings(cache_paths):
    common = cache_paths.config / "shared.env"
    common.write_text("OPENAI_API_KEY=old\n")
    assert store_shared_environment(common, {})
    assert dotenv_values(common) == {}


def test_sync_does_not_create_env_that_hides_parent_app_settings(cache_paths, monkeypatch, tmp_path):
    parent_env = tmp_path / ".env"
    parent_env.write_text("API_TOKEN=parent-app-token\n")
    child = tmp_path / "child"
    child.mkdir()
    monkeypatch.chdir(child)
    client, _ = inert_manager()
    monkeypatch.setattr(
        client, "sidecar_request", Mock(return_value={"ok": True, "values": {"OPENAI_API_KEY": "shared-key"}})
    )
    assert client.sync_shared_environment()
    assert not (child / ".env").exists()
    assert parent_env.read_text() == "API_TOKEN=parent-app-token\n"
