"""Short accessory-engine captions fit narrow keys and preserve their commands."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Native QML and Qt API identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
CAPTION_CHILD = r"""
from pathlib import Path
from PySide6.QtCore import QObject, QPointF, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b'''
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    width: 290; height: 620; visible: true
    AccessoryCabKeys { id: keys; objectName: "keys"; anchors.fill: parent; tmccId: 39; compact: true }
}
''', QUrl.fromLocalFile(str(Path("src/pytrain_ui/qt/qml/CaptionProbe.qml").resolve())))
window = component.create()
assert window is not None, component.errors()
keys = window.findChild(QObject, "keys")
def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)
for width, height, compact in ((290, 620, True), (310, 1000, False), (360, 1000, False)):
    window.setWidth(width)
    window.setHeight(height)
    keys.setProperty("compact", compact)
    QTest.qWait(70)
    for command, expected in (("SHUTDOWN_IMMEDIATE", "Shutdown"), ("FRONT_COUPLER", "Front"),
                              ("REAR_COUPLER", "Rear")):
        key = next(item for item in descendants(keys) if item.objectName() == "accessoryCabKey_" + command)
        assert key.property("text") == expected
        captions = [item for item in descendants(key) if item.isVisible() and item.property("text") == expected]
        assert captions and all(not item.property("truncated") for item in captions), (width, command)
        rendered = [item for item in captions if item.metaObject().indexOfProperty("contentWidth") >= 0]
        assert all(item.property("contentWidth") <= item.width() + .5 for item in rendered), (
            width, command, "The complete caption must fit inside the key")
        assert key.width() >= 60 and key.height() >= 60
    repeat_key = next(item for item in descendants(keys) if item.objectName() == "accessoryCabKey_1")
    decorator = next(item for item in descendants(repeat_key)
                     if item.objectName() == "functionButtonGestureDecorator")
    position = decorator.mapToItem(repeat_key, QPointF(0, 0))
    assert abs(position.y() - 7) < .5 and abs(repeat_key.width() - position.x() - decorator.width() - 7) < .5
    glyph = next(item for item in decorator.childItems() if item.property("text") == "↻")
    assert glyph.property("font").pixelSize() == 16
window.close()
"""


@pytest.mark.qt_gui
def test_accessory_engine_shutdown_and_coupler_captions_fit_all_profile_widths():
    result = run_native_program(CAPTION_CHILD, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
