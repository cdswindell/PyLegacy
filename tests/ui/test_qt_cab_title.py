"""Keep road numbers with the last name word when a title wraps."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


# Embedded Qt identifiers retain their public API spelling.
# noinspection SpellCheckingInspection
TITLE_CHILD = r'''
import math
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QFontMetricsF, QGuiApplication, QTextLayout, QTextOption
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    width: 500; height: 180; visible: true
    CabMenuTitle {
        objectName: "title"
        anchors.left: parent.left; anchors.right: parent.right
        title: "Middle Fork Railroad Heisler  #7"
        identity: "ENGINE 7"
    }
}
""", QUrl.fromLocalFile(str(Path(sys.argv[1]) / "title_wrap_validation.qml")))
assert component.status() == QQmlComponent.Ready, [error.toString() for error in component.errors()]
window = component.create()
assert isinstance(window, QQuickWindow)
title = window.findChild(QQuickItem, "title")
title.setProperty("compact", sys.argv[2] == "compact")
label = title.findChild(QQuickItem, "cabMenuTitleLabel")
QTest.qWait(30)
metrics = QFontMetricsF(label.property("font"))


def wrapped_lines():
    text = label.property("text")
    layout = QTextLayout(text, label.property("font"))
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WordWrap)
    layout.setTextOption(option)
    layout.beginLayout()
    lines = []
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(label.width())
        lines.append(text[line.textStart():line.textStart() + line.textLength()].strip())
    layout.endLayout()
    assert label.property("lineCount") == len(lines)
    assert not label.property("truncated")
    return [line.replace("\u00a0", " ") for line in lines]


for menu_enabled in (True, False):
    title.setProperty("menuEnabled", menu_enabled)
    window.setWidth(math.ceil(metrics.horizontalAdvance("Middle Fork Railroad")) + 2)
    QTest.qWait(30)
    assert wrapped_lines() == ["Middle Fork Railroad", "Heisler #7" + ("  ▾" if menu_enabled else "")]
    assert title.property("title") == "Middle Fork Railroad Heisler  #7"
    window.setWidth(math.ceil(metrics.horizontalAdvance("Middle Fork Railroad Heisler  #7  ▾")) + 4)
    QTest.qWait(30)
    assert len(wrapped_lines()) == 1

title.setProperty("menuEnabled", True)
title.setProperty("title", "Heisler #7603")
window.setWidth(math.ceil(max(metrics.horizontalAdvance("Heisler"), metrics.horizontalAdvance("#7603  ▾"))) + 2)
QTest.qWait(30)
assert wrapped_lines() == ["Heisler", "#7603  ▾"], "Separate the number only when the pair cannot fit"

title.setProperty("title", "Middle Fork Railroad")
QTest.qWait(30)
assert label.property("text") == "Middle Fork Railroad  ▾", "Titles without road numbers must stay unchanged"
window.close()
print("CAB_TITLE_OK")
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize("size", ["compact", "regular"])
def test_cab_title_keeps_road_number_with_last_name_word_when_it_fits(size):
    qml_directory = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = subprocess.run(
        [sys.executable, "-c", TITLE_CHILD, str(qml_directory), size],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop" not in result.stderr, result.stderr
    assert "CAB_TITLE_OK" in result.stdout
