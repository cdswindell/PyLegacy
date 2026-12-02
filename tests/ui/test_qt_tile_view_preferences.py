"""Local tile column preferences survive restarts without affecting control scale."""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QSettings

from pytrain_ui.qt.tile_view_preferences import TileViewPreferences


@pytest.fixture
def settings(tmp_path):
    application = QCoreApplication.instance() or QCoreApplication([])
    yield QSettings(str(tmp_path / "tile-view.ini"), QSettings.Format.IniFormat)
    application.processEvents()


def test_default_tile_view_uses_one_readable_column(settings):
    preferences = TileViewPreferences(settings)
    assert preferences.preferredColumns == 1


def test_column_choice_is_persisted_for_the_next_launch(settings):
    preferences = TileViewPreferences(settings)
    changes = []
    preferences.changed.connect(lambda: changes.append(preferences.preferredColumns))
    preferences.setPreferredColumns(4)
    preferences.setPreferredColumns(4)
    restored = TileViewPreferences(QSettings(settings.fileName(), QSettings.Format.IniFormat))
    assert restored.preferredColumns == 4
    assert changes == [4]
    assert settings.value("controls/tile_columns", type=int) == 4


@pytest.mark.parametrize("value", [0, 5, -1, "invalid", "", None])
def test_invalid_saved_column_choices_use_the_readable_default(settings, value):
    settings.setValue("controls/tile_columns", value)
    assert TileViewPreferences(settings).preferredColumns == 1


@pytest.mark.parametrize("value", [0, 5, -1])
def test_invalid_runtime_column_choices_preserve_the_current_preference(settings, value):
    preferences = TileViewPreferences(settings)
    preferences.setPreferredColumns(2)
    with pytest.raises(ValueError, match="between 1 and 4"):
        preferences.setPreferredColumns(value)
    assert preferences.preferredColumns == 2
    assert settings.value("controls/tile_columns", type=int) == 2


@pytest.mark.parametrize("columns", [None, 1, 2, 3, 4])
def test_startup_columns_reach_the_layout_host(monkeypatch, columns):
    from unittest.mock import Mock

    from pytrain_ui.qt import app
    from pytrain_ui.qt.pycab import QtCabCli

    arguments = ["--layout"] + (["--columns", str(columns)] if columns is not None else [])
    options = QtCabCli.command_parser().parse_args(arguments)
    run = Mock(return_value=0)
    monkeypatch.setattr(app, "_run", run)
    assert app.run_layout(columns=options.columns) == 0
    assert run.call_args.kwargs["layout_columns"] == columns


@pytest.mark.parametrize("columns", [0, 5])
def test_invalid_startup_columns_are_rejected_before_creating_qt(monkeypatch, columns):
    from unittest.mock import Mock

    from pytrain_ui.qt import app
    from pytrain_ui.qt.pycab import QtCabCli

    run = Mock()
    monkeypatch.setattr(app, "_run", run)
    with pytest.raises(SystemExit):
        QtCabCli.command_parser().parse_args(["--layout", "--columns", str(columns)])
    with pytest.raises(ValueError, match="between 1 and 4"):
        app.run_layout(columns=columns)
    run.assert_not_called()
