"""Keep roster widths stable when visibility changes and reserve space only for overflow."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


# Qt's public QML type and property names retain their API spelling.
# noinspection SpellCheckingInspection
SCROLL_BAR_CHILD = r'''
import sys
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

if sys.argv[2] == "true":
    QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
source = """
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    width: 300
    height: 240
    visible: true
    property int rowCount: 4
    ListView {
        id: roster
        objectName: "roster"
        anchors.fill: parent
        model: rowCount
        ScrollBar.vertical: ListScrollBar { id: bar; objectName: "bar"; hideWhenNotNeeded: HIDE_UNNEEDED }
        delegate: Rectangle {
            objectName: "row"
            width: roster.width - bar.gutterWidth
            height: 40
        }
    }
}
"""
component.setData(source.replace("HIDE_UNNEEDED", sys.argv[2]).encode(),
                  QUrl.fromLocalFile(sys.argv[1] + "/ScrollBarRegression.qml"))
window = component.create()
assert window is not None, [error.toString() for error in component.errors()]
roster = window.findChild(QQuickItem, "roster")
bar = window.findChild(QQuickItem, "bar")
for count in (4, 12, 6, 7, 0, 12):
    window.setProperty("rowCount", count)
    QTest.qWait(80)
    expected = 16 if count > 6 else 0
    assert bar.property("gutterWidth") == expected, (count, bar.property("size"))
    assert bar.isVisible() == (count > 6)
    rows = [item for item in roster.property("contentItem").childItems() if item.objectName() == "row"]
    assert all(row.width() == roster.width() - expected for row in rows)
    roster.setVisible(False)
    QTest.qWait(30)
    assert not bar.isVisible()
    assert bar.property("gutterWidth") == expected, "Hiding a roster must not resize its delegates"
    assert all(row.width() == roster.width() - expected for row in rows)
    roster.setVisible(True)
    QTest.qWait(30)
    assert bar.property("gutterWidth") == expected
print("SCROLL_BAR_OK")
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize("hide_unneeded", [False, True])
def test_scrollbar_gutter_tracks_overflow_without_visibility_feedback(hide_unneeded):
    pytest.importorskip("PySide6")
    qml = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = subprocess.run(
        [sys.executable, "-c", SCROLL_BAR_CHILD, str(qml), str(hide_unneeded).lower()],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SCROLL_BAR_OK" in result.stdout
    assert "Binding loop" not in result.stderr, result.stderr
    assert "Error:" not in result.stderr, result.stderr
