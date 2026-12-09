"""Cab roster row sizes persist locally and reach both cab launch paths."""

from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QSettings

from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import app
from pytrain_ui.qt.row_height_preferences import RowHeightPreferences


@pytest.fixture
def settings(tmp_path):
    application = QCoreApplication.instance() or QCoreApplication([])
    yield QSettings(str(tmp_path / "row-height.ini"), QSettings.Format.IniFormat)
    application.processEvents()


def test_default_row_size_preserves_the_existing_height(settings):
    preferences = RowHeightPreferences(settings)
    assert preferences.preferredSize == "small"
    assert preferences.rowHeight == 76


@pytest.mark.parametrize(("size", "height"), [("small", 76), ("large", 132)])
def test_row_size_choice_is_persisted_and_notifies_once(settings, size, height):
    settings.setValue("cab/row_height", "large" if size == "small" else "small")
    preferences = RowHeightPreferences(settings)
    changes = []
    preferences.changed.connect(lambda: changes.append((preferences.preferredSize, preferences.rowHeight)))
    preferences.setPreferredSize(size)
    preferences.setPreferredSize(size)
    restored = RowHeightPreferences(QSettings(settings.fileName(), QSettings.Format.IniFormat))
    assert restored.preferredSize == size
    assert restored.rowHeight == height
    assert settings.value("cab/row_height") == size
    assert changes == [(size, height)]


@pytest.mark.parametrize("value", ["unknown", "medium", "", None, 104, ["small"]])
def test_invalid_saved_row_sizes_use_the_existing_height(settings, value):
    settings.setValue("cab/row_height", value)
    preferences = RowHeightPreferences(settings)
    assert preferences.preferredSize == "small"
    assert preferences.rowHeight == 76


@pytest.mark.parametrize("value", ["unknown", "medium", "", None, 104, ["small"]])
def test_invalid_runtime_row_sizes_preserve_the_saved_choice(settings, value):
    preferences = RowHeightPreferences(settings)
    preferences.setPreferredSize("large")
    changes = Mock()
    preferences.changed.connect(changes)
    with pytest.raises(ValueError, match="small or large"):
        # Deliberately exercise rejection of values outside the annotated string type.
        # noinspection PyTypeChecker
        preferences.setPreferredSize(value)
    assert preferences.preferredSize == "large"
    assert preferences.rowHeight == 132
    assert settings.value("cab/row_height") == "large"
    changes.assert_not_called()


@pytest.mark.parametrize("deck", [False, True])
@pytest.mark.parametrize("row_height", [None, "small", "large"])
def test_startup_row_height_reaches_regular_and_automatic_deck_hosts(monkeypatch, deck, row_height):
    run = Mock(return_value=23)
    monkeypatch.setattr(app, "_run", run)
    monkeypatch.setattr("pytrain.utils.host_info.is_steam_deck", lambda: deck)
    assert app.run_cab(CommandScope.TRAIN, 7, [], row_height=row_height) == 23
    assert run.call_args.args == (CommandScope.TRAIN, 7, [])
    expected: dict[str, object] = {"row_height": row_height} if row_height is not None else {}
    if deck:
        expected.update(deck=True, width=1280, height=800, controller_profile=None, full_screen=True)
    assert run.call_args.kwargs == expected


@pytest.mark.parametrize("row_height", ["unknown", "medium", "", 104, ["small"]])
def test_invalid_startup_row_sizes_are_rejected_before_creating_qt(monkeypatch, row_height):
    application = Mock(side_effect=AssertionError("Invalid row sizes must not create a Qt application"))
    monkeypatch.setattr("PySide6.QtGui.QGuiApplication", application)
    with pytest.raises(ValueError, match="small or large"):
        # Invalid runtime inputs must be rejected before Qt starts.
        # noinspection PyTypeChecker
        app.run_cab(CommandScope.ENGINE, 1, [], row_height=row_height)
    application.assert_not_called()


def test_saved_medium_choice_migrates_to_small(settings):
    settings.setValue("cab/row_height", "medium")
    preferences = RowHeightPreferences(settings)
    assert preferences.preferredSize == "small"
    assert preferences.rowHeight == 76
    assert settings.value("cab/row_height") == "small"
