"""Shared dotenv preparation, without importing PyTrain's runtime.

The separate package lets optional MCP/voice configuration run before native
PyTrain imports. Only the three explicitly registered keys are shared.
"""

from __future__ import annotations

import argparse
import fcntl
import io
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from dotenv import dotenv_values, load_dotenv
from dotenv.parser import parse_stream

SHARED_KEYS = ("LIONEL_API_KEY", "PROD_INFO_URL", "OPENAI_API_KEY")


def shared_env_path(env_path: str | Path) -> Path:
    """Resolve the cache from process settings, then the app's local settings.

    Local settings are inspected only to bootstrap the cache location; they are
    not loaded into the process before the shared values have been merged.
    """
    local = Path(env_path).expanduser().resolve()
    settings = dotenv_values(local, interpolate=False) if local.is_file() else {}

    def setting(name: str) -> str | None:
        return os.environ.get(name) or settings.get(name)

    config = setting("CONFIG_CACHE_DIR")
    if config:
        return Path(config).expanduser().resolve() / "shared.env"
    root = Path(setting("PYTRAIN_CACHE_DIR") or "cache").expanduser()
    return root.resolve() / "config" / "shared.env"


def _read(path: Path) -> str:
    if not path.exists():
        return ""
    with path.open(encoding="utf-8", newline="") as stream:
        return stream.read()


def _values(text: str) -> dict[str, str]:
    if any(binding.error for binding in parse_stream(io.StringIO(text))):
        raise ValueError("Invalid dotenv syntax; environment file was not changed")
    return {
        key: value
        for key, value in dotenv_values(stream=io.StringIO(text), interpolate=False).items()
        if key in SHARED_KEYS and value is not None
    }


@contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def _merge(path: Path, values: dict[str, str], *, preserve_existing: bool = False, snapshot: bool = False) -> bool:
    if not values and not snapshot:
        return False
    with _locked(path):
        previous = _read(path)
        # Validate before replacing anything, including malformed unrelated lines.
        existing = _values(previous)
        if preserve_existing:
            values = {key: value for key, value in values.items() if key not in existing}
        pending = dict(values)
        pieces = []
        for binding in parse_stream(io.StringIO("" if snapshot else previous)):
            if binding.key in values:
                if binding.key in pending:
                    value = pending.pop(binding.key)
                    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
                    pieces.append(f"{binding.key}='{escaped}'\n")
                # Remove duplicate managed declarations so an old value cannot win.
            else:
                pieces.append(binding.original.string)
        text = "".join(pieces)
        if pending and text and not text.endswith("\n"):
            text += "\n"
        for key, value in pending.items():
            escaped = value.replace("\\", "\\\\").replace("'", "\\'")
            text += f"{key}='{escaped}'\n"
        if text == previous:
            return False
        fd, temporary = tempfile.mkstemp(prefix=".shared-env-", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return True


def merge_shared_environment(env_path: str | Path) -> bool:
    """Merge cache values into one explicit local file, without loading it.

    Missing shared keys preserve local values. Empty shared strings explicitly
    clear a local value. No local values are automatically published upstream.
    """
    local = Path(env_path).expanduser().resolve()
    shared = shared_env_path(local)
    if local == shared:
        return False
    return _merge(local, _values(_read(shared)))


def prepare_environment(env_path: str | Path) -> None:
    """Merge first, then load while preserving explicit process overrides."""
    local = Path(env_path).expanduser().resolve()
    merge_shared_environment(local)
    existing = set(os.environ)
    loaded = load_dotenv(local, override=False)
    if loaded:
        # Keep managed credentials literal while retaining app-specific dotenv
        # interpolation and the existing PYTHON_DOTENV_DISABLED behavior.
        for key, value in _values(_read(local)).items():
            if key not in existing:
                os.environ[key] = value


def update_environment(env_path: str | Path, values: dict[str, str]) -> bool:
    """Atomically update app settings together with the latest shared values."""
    local = Path(env_path).expanduser().resolve()
    shared = shared_env_path(local)
    return _merge(local, {**values, **_values(_read(shared))})


def seed_shared_environment(env_path: str | Path, *, replace: bool = False) -> Path:
    """Explicitly import registered keys, preserving shared values by default."""
    source = Path(env_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError("The source environment file does not exist")
    shared = shared_env_path(source)
    values = _values(_read(source))
    _merge(shared, values, preserve_existing=not replace)
    return shared


MAX_SHARED_ENV_SIZE = 64 * 1024


def read_shared_environment(path: str | Path) -> dict[str, str] | None:
    """Read only registered values; absence is distinct from an empty snapshot."""
    source = Path(path)
    if not source.is_file():
        return None
    with source.open(encoding="utf-8", newline="") as stream:
        text = stream.read(MAX_SHARED_ENV_SIZE + 1)
    if len(text.encode("utf-8")) > MAX_SHARED_ENV_SIZE:
        raise ValueError("Shared environment exceeds transfer limit")
    return _values(text)


def store_shared_environment(path: str | Path, values: dict[str, str]) -> bool:
    """Apply a complete server snapshot without preserving obsolete shared keys."""
    if not isinstance(values, dict) or any(
        key not in SHARED_KEYS or not isinstance(value, str) for key, value in values.items()
    ):
        raise ValueError("Invalid shared environment snapshot")
    if sum(len(value.encode("utf-8")) for value in values.values()) > MAX_SHARED_ENV_SIZE:
        raise ValueError("Shared environment exceeds transfer limit")
    return _merge(Path(path), values, snapshot=True)


def main(argv: list[str] | None = None) -> int:
    """Seed shared configuration without printing credentials."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    seed = commands.add_parser("seed", help="Copy only shared keys from a local .env")
    seed.add_argument("--from", dest="source", required=True, type=Path)
    seed.add_argument("--replace", action="store_true", help="Replace existing shared values")
    args = parser.parse_args(argv)
    try:
        path = seed_shared_environment(args.source, replace=args.replace)
    except (OSError, ValueError):
        parser.exit(1, "Could not seed shared environment; check file access and dotenv syntax.\n")
    print(f"Shared environment: {path}")
    return 0
