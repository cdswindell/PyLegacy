"""Deferred file logging uses direct calls, without sleeps or worker threads."""

import importlib
import logging
import logging.handlers
import os
from unittest.mock import Mock

import pytest

from src.pytrain.utils import dual_logging
from src.pytrain.utils.logging_manager import LoggingManager


# Preserve pytest/application handlers and isolate LoggingManager's process ownership.
# noinspection PyProtectedMember
@pytest.fixture(autouse=True)
def isolated_logging(monkeypatch):
    root = logging.getLogger()
    previous_handlers = root.handlers[:]
    previous_level = root.level
    root.handlers = []
    monkeypatch.setattr(LoggingManager, "_pid", None)
    monkeypatch.setattr(LoggingManager, "_handlers", ())
    try:
        yield
    finally:
        for handler in root.handlers[:]:
            root.removeHandler(handler)
            handler.close()
        root.handlers = previous_handlers
        root.setLevel(previous_level)


def file_handler() -> logging.handlers.RotatingFileHandler:
    handlers = [
        handler for handler in logging.getLogger().handlers if isinstance(handler, logging.handlers.RotatingFileHandler)
    ]
    assert len(handlers) == 1
    return handlers[0]


@pytest.mark.parametrize("existing", [False, True])
def test_initialize_and_close_do_not_open_stat_or_rotate_log(tmp_path, monkeypatch, existing):
    path = tmp_path / "pytrain.log"
    if existing:
        path.write_text("previous run\n", encoding="utf-8")
    with monkeypatch.context() as patch:
        # os.path exposes this function from the platform path module; keep the existence check.
        # noinspection PyUnresolvedReferences
        patch.setattr(dual_logging.os.path, "isfile", Mock(side_effect=AssertionError("Premature logfile stat")))
        assert LoggingManager.initialize(logfile_file=str(path))
        assert LoggingManager.initialize(logfile_file=str(path))
        handler = file_handler()
        assert handler.stream is None
        handler.flush()
        handler.close()
    assert not path.with_suffix(".log.1").exists()
    assert path.exists() is existing
    if existing:
        assert path.read_text(encoding="utf-8") == "previous run\n"


def test_first_file_message_rotates_existing_log_once_and_keeps_four_backups(tmp_path):
    path = tmp_path / "pytrain.log"
    path.write_text("previous run\n", encoding="utf-8")
    for index in range(1, 5):
        (tmp_path / f"pytrain.log.{index}").write_text(f"backup {index}\n", encoding="utf-8")
    assert LoggingManager.initialize(logfile_file=str(path), logfile_template="%(message)s")
    assert path.read_text(encoding="utf-8") == "previous run\n"

    logging.info("first message")
    assert LoggingManager.initialize(logfile_file=str(path))
    logging.info("second message")

    assert path.read_text(encoding="utf-8") == "first message\nsecond message\n"
    assert (tmp_path / "pytrain.log.1").read_text(encoding="utf-8") == "previous run\n"
    for index in range(2, 5):
        assert (tmp_path / f"pytrain.log.{index}").read_text(encoding="utf-8") == f"backup {index - 1}\n"
    assert not (tmp_path / "pytrain.log.5").exists()


def test_console_only_messages_do_not_activate_file_logging(tmp_path, capsys):
    path = tmp_path / "pytrain.log"
    path.write_text("previous run\n", encoding="utf-8")
    assert LoggingManager.initialize(
        logfile_file=str(path), console_log_level="DEBUG", logfile_log_level="ERROR", logfile_template="%(message)s"
    )

    logging.debug("console debug")
    logging.warning("console warning")

    assert "console warning" in capsys.readouterr().out
    assert file_handler().stream is None
    assert path.read_text(encoding="utf-8") == "previous run\n"
    assert not (tmp_path / "pytrain.log.1").exists()

    logging.error("file error")

    assert path.read_text(encoding="utf-8") == "file error\n"
    assert (tmp_path / "pytrain.log.1").read_text(encoding="utf-8") == "previous run\n"


def test_existing_file_is_checked_at_first_message_instead_of_initialization(tmp_path):
    path = tmp_path / "pytrain.log"
    assert LoggingManager.initialize(logfile_file=str(path), logfile_template="%(message)s")
    assert not path.exists()
    path.write_text("created after initialization\n", encoding="utf-8")

    logging.info("first message")

    assert path.read_text(encoding="utf-8") == "first message\n"
    assert (tmp_path / "pytrain.log.1").read_text(encoding="utf-8") == "created after initialization\n"


def test_deferred_open_error_preserves_console_and_can_recover(tmp_path, monkeypatch, capsys):
    path = tmp_path / "missing" / "pytrain.log"
    assert LoggingManager.initialize(logfile_file=str(path), logfile_template="%(message)s")
    errors = Mock()
    # The error-reporting method is inherited from logging.Handler; keep the existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(file_handler(), "handleError", errors)

    logging.error("console survives")

    errors.assert_called_once()
    assert errors.call_args.args[0].getMessage() == "console survives"
    assert "console survives" in capsys.readouterr().out
    assert not path.exists()

    path.parent.mkdir()
    logging.info("recovered")
    assert path.read_text(encoding="utf-8") == "recovered\n"


def test_deferred_rollover_error_uses_handler_error_reporting_and_can_retry(tmp_path, monkeypatch, capsys):
    path = tmp_path / "pytrain.log"
    path.write_text("previous run\n", encoding="utf-8")
    assert LoggingManager.initialize(logfile_file=str(path), logfile_template="%(message)s")
    handler = file_handler()
    rollover = handler.doRollover
    errors = Mock()
    # The error-reporting method is inherited from logging.Handler; keep the existence check.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(handler, "handleError", errors)
    with monkeypatch.context() as patch:
        patch.setattr(handler, "doRollover", Mock(side_effect=OSError("rotation failed")))
        logging.error("console survives")
    errors.assert_called_once()
    assert "console survives" in capsys.readouterr().out
    assert path.read_text(encoding="utf-8") == "previous run\n"
    assert handler.doRollover == rollover

    logging.info("retry succeeded")

    assert path.read_text(encoding="utf-8") == "retry succeeded\n"
    assert (tmp_path / "pytrain.log.1").read_text(encoding="utf-8") == "previous run\n"


def test_fork_owner_filter_prevents_first_open_by_inherited_handler(tmp_path, monkeypatch):
    path = tmp_path / "pytrain.log"
    assert LoggingManager.initialize(logfile_file=str(path), logfile_template="%(message)s")
    owner_pid = os.getpid()
    with monkeypatch.context() as patch:
        # This string names the standard-library process-ID function.
        # noinspection SpellCheckingInspection
        patch.setattr(os, "getpid", lambda: owner_pid + 1)
        logging.warning("child message")
    assert not path.exists()
    assert file_handler().stream is None

    logging.info("owner message")

    assert path.read_text(encoding="utf-8") == "owner message\n"


@pytest.mark.parametrize("entrypoint", ["pytrain", "routes", "pycab"])
@pytest.mark.parametrize("existing", [False, True])
def test_cli_help_leaves_log_files_untouched(tmp_path, monkeypatch, capsys, entrypoint, existing):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "pytrain.log"
    if existing:
        path.write_text("previous run\n", encoding="utf-8")
    module = importlib.import_module(f"src.pytrain.cli.{entrypoint}")

    with pytest.raises(SystemExit) as exc:
        if entrypoint == "pytrain":
            # Invoke initialization directly so no singleton/application instance is retained.
            module.PyTrain.__init__(object.__new__(module.PyTrain), ["--help"])
        else:
            module.main(["--help"])

    assert exc.value.code == 0
    assert "usage:" in capsys.readouterr().out.lower()
    assert path.exists() is existing
    assert not (tmp_path / "pytrain.log.1").exists()
    if existing:
        assert path.read_text(encoding="utf-8") == "previous run\n"
