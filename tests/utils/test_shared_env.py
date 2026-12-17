"""Shared credentials merge before loading without changing app settings."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

from pytrain_env import main, merge_shared_environment, prepare_environment, seed_shared_environment, shared_env_path


@pytest.fixture
def shared_files(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CONFIG_CACHE_DIR", raising=False)
    monkeypatch.setenv("PYTRAIN_CACHE_DIR", str(tmp_path / "shared-cache"))
    for key in ("LIONEL_API_KEY", "PROD_INFO_URL", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    local = tmp_path / ".env"
    shared = shared_env_path(local)
    shared.parent.mkdir(parents=True)
    return local, shared


def test_merge_preserves_app_settings_and_process_override(shared_files, monkeypatch):
    local, shared = shared_files
    unrelated = '# App configuration\nAPI_TOKEN="local-only" # keep comment\nSECRET_KEY=app-secret\n'
    local.write_text(unrelated + "LIONEL_API_KEY=old\nOPENAI_API_KEY=old-openai\n")
    shared.write_text("LIONEL_API_KEY=new\nOPENAI_API_KEY=new-openai\nAPI_TOKEN=must-not-copy\n")
    monkeypatch.delenv("API_TOKEN", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "launch-override")
    prepare_environment(local)
    assert local.read_text().startswith(unrelated)
    assert dotenv_values(local)["OPENAI_API_KEY"] == "new-openai"
    assert os.environ["OPENAI_API_KEY"] == "launch-override"
    assert os.environ["LIONEL_API_KEY"] == "new"
    assert dotenv_values(local)["API_TOKEN"] == "local-only"
    before = local.stat().st_mtime_ns
    assert not merge_shared_environment(local)
    assert local.stat().st_mtime_ns == before
    assert local.stat().st_mode & 0o777 == 0o600


def test_missing_shared_file_does_not_create_or_change_local(shared_files):
    local, shared = shared_files
    assert not shared.exists()
    assert not merge_shared_environment(local)
    assert not local.exists()
    local.write_text("OPENAI_API_KEY=local\n")
    assert not merge_shared_environment(local)
    assert local.read_text() == "OPENAI_API_KEY=local\n"


def test_literal_values_duplicates_and_missing_keys(shared_files):
    local, shared = shared_files
    local.write_text("LIONEL_API_KEY=old\nLIONEL_API_KEY=duplicate\nPROD_INFO_URL=keep\n")
    value = "${HOME}$(never-run) back\\slash 'quote'\nsecond line"
    source = local.with_name("source.env")
    from dotenv import set_key

    set_key(source, "LIONEL_API_KEY", value)
    shared.write_bytes(source.read_bytes())
    assert merge_shared_environment(local)
    assert dotenv_values(local, interpolate=False)["LIONEL_API_KEY"] == value
    assert dotenv_values(local)["PROD_INFO_URL"] == "keep"
    assert local.read_text().count("LIONEL_API_KEY=") == 1


def test_explicit_blank_clears_only_that_key(shared_files):
    local, shared = shared_files
    local.write_text("OPENAI_API_KEY=old\nLIONEL_API_KEY=keep\n")
    shared.write_text("OPENAI_API_KEY=\nLIONEL_API_KEY\n")
    merge_shared_environment(local)
    values = dotenv_values(local)
    assert values["OPENAI_API_KEY"] == ""
    assert values["LIONEL_API_KEY"] == "keep"


def test_seed_allowlist_preserves_existing_and_replace_is_explicit(shared_files, capsys):
    local, shared = shared_files
    local.write_text("LIONEL_API_KEY=first\nAPI_TOKEN=private\n")
    assert main(["seed", "--from", str(local)]) == 0
    assert "first" not in capsys.readouterr().out
    local.write_text("LIONEL_API_KEY=second\nOPENAI_API_KEY=added\nSECRET_KEY=private\n")
    assert seed_shared_environment(local) == shared
    assert dotenv_values(shared) == {"LIONEL_API_KEY": "first", "OPENAI_API_KEY": "added"}
    seed_shared_environment(local, replace=True)
    assert dotenv_values(shared) == {"LIONEL_API_KEY": "second", "OPENAI_API_KEY": "added"}
    assert shared.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("broken", ["shared", "local"])
def test_invalid_syntax_leaves_local_unchanged(shared_files, broken):
    local, shared = shared_files
    local.write_text("API_TOKEN=keep\n")
    shared.write_text("OPENAI_API_KEY=new\n")
    (shared if broken == "shared" else local).write_text('OPENAI_API_KEY="unterminated\n')
    before = local.read_bytes()
    with pytest.raises(ValueError, match="Invalid dotenv syntax"):
        merge_shared_environment(local)
    assert local.read_bytes() == before


def test_cache_location_bootstraps_from_local_without_loading(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CONFIG_CACHE_DIR", raising=False)
    monkeypatch.delenv("PYTRAIN_CACHE_DIR", raising=False)
    local = tmp_path / ".env"
    assert shared_env_path(local) == tmp_path / "cache/config/shared.env"
    local.write_text(f"PYTRAIN_CACHE_DIR={tmp_path / 'common'}\nOPENAI_API_KEY=local\n")
    assert shared_env_path(local) == tmp_path / "common/config/shared.env"
    assert "PYTRAIN_CACHE_DIR" not in os.environ
    monkeypatch.setenv("PYTRAIN_CACHE_DIR", str(tmp_path / "override"))
    assert shared_env_path(local) == tmp_path / "override/config/shared.env"
    local.write_text(f"CONFIG_CACHE_DIR={tmp_path / 'config'}\n")
    assert shared_env_path(local) == tmp_path / "config/shared.env"


def test_importing_helper_does_not_import_native_runtime():
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", "import sys; import pytrain_env; assert 'pytrain' not in sys.modules"],
        env=dict(os.environ, PYTHONPATH=str(root / "src")),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_pytrain_import_prepares_working_directory_before_credentials_are_captured(shared_files):
    local, shared = shared_files
    local.write_text("LIONEL_API_KEY=old\n")
    shared.write_text("LIONEL_API_KEY=shared-lionel\nPROD_INFO_URL=https://example.test/{}\n")
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", "from pytrain.db import prod_info; assert prod_info.API_KEY == 'shared-lionel'"],
        env=dict(os.environ, PYTHONPATH=str(root / "src")),
        cwd=local.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert dotenv_values(local)["LIONEL_API_KEY"] == "shared-lionel"


def test_preparation_retains_app_interpolation_but_keeps_shared_credentials_literal(shared_files, monkeypatch):
    local, shared = shared_files
    monkeypatch.delenv("APP_BASE", raising=False)
    monkeypatch.delenv("APP_URL", raising=False)
    local.write_text("APP_BASE=example.test\nAPP_URL=https://${APP_BASE}/api\n")
    shared.write_text("OPENAI_API_KEY='literal-${APP_BASE}'\n")
    prepare_environment(local)
    assert os.environ["APP_URL"] == "https://example.test/api"
    assert os.environ["OPENAI_API_KEY"] == "literal-${APP_BASE}"
