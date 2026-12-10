"""Native pointer feedback preserves shared button gestures and physical input."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.ui.test_qt_deck import DECK_CHILD


# Public QML and Qt API names retain their framework spelling inside the scenario.
# noinspection SpellCheckingInspection
HAPTIC_BUTTON_CHILD = r'''
from pathlib import Path
from PySide6.QtCore import QObject, QPoint, QSettings, QTemporaryDir, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QInputDevice
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtTest import QTest
from PySide6.QtQuickControls2 import QQuickStyle
from pytrain_ui.qt.haptics import HapticFeedback

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
class Output:
    available = True
    def __init__(self): self.calls = 0
    def press(self): self.calls += 1
    def close(self): pass
output = Output()
temporary = QTemporaryDir()
settings = QSettings(temporary.path() + "/haptics.ini", QSettings.Format.IniFormat)
feedback = HapticFeedback(settings, output_factory=lambda: output)
feedback.setEnabled(True)
engine = QQmlEngine()
engine.rootContext().setContextProperty('hapticFeedback', feedback)
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    width: 480; height: 500; visible: true
    property int commands: 0
    FunctionButton { objectName: "function"; width: 130; height: 70; onClicked: commands++ }
    CabButton { objectName: "cab"; x: 150; width: 130; height: 70; onClicked: commands++ }
    CabPageTab { objectName: "tab"; x: 300; width: 130; height: 70; onClicked: commands++ }
    FunctionButton { objectName: "repeat"; y: 90; width: 130; height: 70
        repeatWhileHeld: true; repeatInterval: 100; onClicked: commands++ }
    FunctionButton { objectName: "hold"; x: 150; y: 90; width: 130; height: 70
        deferForHold: true; holdThreshold: 150; onHeld: commands += 100 }
    RosterSetButton { objectName: "set"; x: 300; y: 90; width: 130; height: 70
        entryText: "1"; onClicked: commands++ }
    FunctionButton { objectName: "disabled"; y: 180; width: 130; height: 70; enabled: false }
    FunctionButton { objectName: "double"; x: 150; y: 180; width: 130; height: 70
        distinguishDoubleClick: true; onDoubleClicked: commands += 10 }
    Rectangle { objectName: "row"; x: 300; y: 180; width: 130; height: 70
        ControlTapHandler { hapticsEnabled: true; acceptsTap: position => position.x < 80
            onTappedTwice: commands += 10 }
        FunctionButton { objectName: "nested"; x: 85; width: 45; height: 70; onClicked: commands++ } }
    Flickable { y: 270; width: parent.width; height: 200; contentHeight: 700; clip: true
        FunctionButton { objectName: "scroll"; y: 30; width: 160; height: 70; onClicked: commands += 1000 } }
}
""", QUrl.fromLocalFile(str(Path('src/pytrain_ui/qt/qml/HapticProbe.qml').resolve())))
assert not component.isError(), component.errors()
window = component.create()
assert window is not None, component.errors()
QTest.qWait(100)
def point(name):
    control = window.findChild(QObject, name)
    return control, control.mapToScene(control.boundingRect().center()).toPoint()
def press(name, touch=False, immediate=True):
    control, center = point(name)
    before = output.calls
    if touch:
        QTest.touchEvent(window, device).press(0, center, window).commit()
    else:
        QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, center)
    QTest.qWait(40)
    assert output.calls == before + int(immediate), (name, touch, before, output.calls)
    return control, center
def release(center, touch=False, pulse=False):
    before = output.calls
    if touch:
        QTest.touchEvent(window, device).release(0, center, window).commit()
    else:
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, center)
    QTest.qWait(40)
    assert output.calls == before + int(pulse), "Feedback must follow the accepted activation policy"
device = QTest.createTouchDevice(QInputDevice.DeviceType.TouchScreen)
for touch in (False, True):
    for name in ('function','cab','tab','set'):
        commands = window.property('commands')
        immediate = name in ('function','cab')
        _, center = press(name, touch, immediate=immediate)
        release(center, touch, pulse=not immediate)
        assert window.property('commands') == commands + 1, (name, touch)
    commands = window.property('commands')
    _, center = press('repeat', touch)
    pulses = output.calls
    QTest.qWait(350)
    assert window.property('commands') >= commands + 3
    assert output.calls == pulses, "Held repeats must not buzz continuously"
    release(center, touch)
    commands = window.property('commands')
    _, center = press('hold', touch, immediate=False)
    pulses = output.calls
    QTest.qWait(220)
    assert output.calls == pulses + 1, "An accepted hold must acknowledge once"
    release(center, touch)
    assert window.property('commands') == commands + 100
    commands = window.property('commands')
    for _ in range(2):
        _, center = press('double', touch, immediate=False)
        release(center, touch, pulse=True)
    QTest.qWait(410)
    assert window.property('commands') == commands + 10
before = output.calls
commands = window.property('commands')
with feedback.suppressed():
    _, center = press('hold', immediate=False)
QTest.qWait(220)
release(center)
assert window.property('commands') == commands + 100
assert output.calls == before, "A controller-generated hold must remain silent after its press event returns"
before = output.calls
_, disabled = point('disabled')
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, disabled)
control, center = point('function')
QTest.mouseClick(window, Qt.RightButton, Qt.NoModifier, center)
control.forceActiveFocus()
QTest.keyClick(window, Qt.Key_Space)
QTest.qWait(50)
assert output.calls == before, "Disabled, secondary-button, and keyboard input must be silent"
control.clicked.emit()
QTest.qWait(50)
assert output.calls == before, "Controller/programmatic activation must be silent"
commands = window.property('commands')
_, center = press('scroll', immediate=False)
pulses = output.calls
for distance in (20,40,70,100):
    QTest.mouseMove(window, center - QPoint(0,distance), 20)
release(center - QPoint(0,100))
assert window.property('commands') == commands, "Adding haptics must preserve scroll cancellation"
assert output.calls == pulses
before = output.calls
_, row_center = point('row')
row_center -= QPoint(40, 0)
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, row_center)
QTest.qWait(40)
assert output.calls == before, "Rows acknowledge accepted taps, not scroll starts"
QTest.mouseMove(window, row_center - QPoint(0,80), 40)
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, row_center - QPoint(0,80))
QTest.qWait(50)
assert output.calls == before, "Canceled roster drags must stay silent"
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, row_center)
QTest.qWait(50)
assert output.calls == before + 1, "Accepted roster taps must pulse immediately"
_, center = press('nested')
release(center)
assert output.calls == before + 2, "Nested buttons must not also pulse through the row"
pulses = output.calls
feedback.setEnabled(False)
_, center = point('function')
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center)
assert output.calls == pulses
feedback.close()
window.close()
'''


@pytest.mark.qt_gui
def test_pointer_haptics_preserve_commands_holds_repeats_and_scroll_cancellation():
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
    result = subprocess.run(
        [sys.executable, "-c", HAPTIC_BUTTON_CHILD],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError" not in result.stderr
    assert "Binding loop" not in result.stderr


# These real roster components retain their Qt API and command names.
# noinspection SpellCheckingInspection
ROSTER_HAPTIC_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
import os
from PySide6.QtCore import QSettings, QTemporaryDir
from pytrain_ui.qt import haptics as haptics_module
original_feedback = haptics_module.HapticFeedback
class Output:
    available = True
    def __init__(self): self.calls = 0; self.callback = None
    def set_availability_callback(self, callback): self.callback = callback
    def set_available(self, available):
        self.available = available
        if self.callback: self.callback()
    def press(self): self.calls += 1
    def close(self): pass
output = Output()
temporary = QTemporaryDir()
settings = QSettings(temporary.path() + '/haptics.ini', QSettings.Format.IniFormat)
def create_feedback(*args, **kwargs):
    kwargs.update(headless=False, output_factory=lambda: output)
    return original_feedback(settings, *args, **kwargs)
haptics_module.HapticFeedback = create_feedback

def descendants(item):
    yield item
    for child in item.childItems(): yield from descendants(child)

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty('deckController')
            deck._timer.stop()
            pane = deck.right
            def visible_named(name):
                return next(item for item in descendants(pane.workspace)
                            if item.isVisible() and item.objectName() == name)
            touch = os.environ['HAPTIC_CASE'] == 'roster-touch'
            device = QTest.createTouchDevice()
            def tap(item):
                position = item.mapToScene(QPointF(24, item.height()/2)).toPoint()
                if touch:
                    QTest.touchEvent(window,device).press(0,position,window).commit()
                    QTest.touchEvent(window,device).release(0,position,window).commit()
                else:
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, position)
                QTest.qWait(65)
            def scope(name):
                pane.evaluate('window.changeScope("' + name + '",false); window.engineCatalogVisible=true')
                QTest.qWait(150)
            if os.environ['HAPTIC_CASE'].startswith('roster-'):
                for profile, width, height in (('pi',720,1280),('pycab',800,1280),('deck',639,800)):
                    pane.workspace.setProperty('deckPane',False)
                    pane.workspace.setProperty('previewWidth',width)
                    pane.workspace.setProperty('previewHeight',height)
                    pane.workspace.setProperty('previewProfile',profile)
                    scope('ENGINE')
                    row = visible_named('engineRosterRow')
                    before = output.calls
                    tap(row)
                    assert output.calls == before + 1, ('Engine selection',profile,output.calls,before)
                    assert not pane.workspace.property('engineCatalogVisible')
                    scope('TRAIN')
                    before = output.calls
                    tap(visible_named('engineRosterRow'))
                    assert output.calls == before + 1, ('Train selection',profile)
                    for name, method in (('ROUTE','fireRoute'),('SWITCH','toggleSwitch')):
                        scope(name)
                        row = visible_named('operationsRosterRow')
                        if name == 'ROUTE':
                            assert any(item.isVisible() and item.property('text') == 'Align'
                                       for item in descendants(row)), profile
                        controller = pane.controllers['routeOpsController' if name=='ROUTE' else 'switchOpsController']
                        before = output.calls
                        with patch.object(controller,method) as action:
                            tap(row)
                            tap(row)
                            action.assert_called_once_with(12)
                        assert output.calls == before + 2, (name,profile,output.calls,before)
                    scope('ACCESSORY')
                    row = next(item for item in descendants(pane.workspace)
                               if item.isVisible() and item.objectName().startswith('accessoryRosterRow-'))
                    before = output.calls
                    tap(row)
                    assert output.calls == before + 1, ('Accessory roster',profile,output.calls,before)
            elif os.environ['HAPTIC_CASE'] == 'availability':
                feedback = QQmlEngine.contextForObject(window).contextProperty('hapticFeedback')
                for profile, width, height in (('pi',720,1280),('pycab',800,1280),('deck',639,800)):
                    pane.workspace.setProperty('deckPane',False)
                    pane.workspace.setProperty('previewWidth',width)
                    pane.workspace.setProperty('previewHeight',height)
                    pane.workspace.setProperty('previewProfile',profile)
                    pane.evaluate('window.manageVisible=true')
                    feedback.setEnabled(True)
                    output.set_available(True)
                    QTest.qWait(80)
                    heading = visible_named('managePyTrainFeedbackSection')
                    toggle = visible_named('buttonHapticsSetting')
                    scroll = visible_named('managePyTrainScroll')
                    flickable = scroll.property('contentItem')

                    def tap_setting():
                        center = toggle.mapToItem(flickable,QPointF(0,toggle.height()/2)).y()
                        target = float(flickable.property('contentY')) + center - flickable.height()/2
                        maximum = max(0,float(flickable.property('contentHeight'))-flickable.height())
                        flickable.setProperty('contentY',max(0,min(maximum,target)))
                        QTest.qWait(30)
                        tap(toggle)

                    assert feedback.available and toggle.property('selected'), profile
                    tap_setting()
                    assert not feedback.enabled and not toggle.property('selected'), profile
                    assert toggle.isVisible() and toggle.isEnabled(), profile
                    assert not settings.value('cab/button_haptics',type=bool), profile
                    output.set_available(False)
                    QTest.qWait(20)
                    assert not heading.isVisible() and not toggle.isVisible(), profile
                    assert not feedback.enabled, profile
                    output.set_available(True)
                    QTest.qWait(20)
                    assert heading.isVisible() and toggle.isVisible() and toggle.isEnabled(), profile
                    assert not toggle.property('selected'), profile
                    tap_setting()
                    assert feedback.enabled and toggle.property('selected'), profile
                    assert settings.value('cab/button_haptics',type=bool), profile
                    output.set_available(False)
                    QTest.qWait(20)
                    assert not heading.isVisible() and not toggle.isVisible(), profile
                    assert feedback.enabled, profile
                    output.set_available(True)
                    QTest.qWait(20)
                    assert heading.isVisible() and toggle.isVisible() and toggle.property('selected'), profile
                    pane.evaluate('window.manageVisible=false')
            elif os.environ['HAPTIC_CASE'] == 'menu-options':
                def button(index, down):
                    for action in deck._provider._button_actions(index,down):
                        deck._router.handle(action)
                    QTest.qWait(65)
                for side in ('left','right'):
                    deck.focusPane(side)
                    pane = deck.left if side == 'left' else deck.right
                    for name in ('ROUTE','ACCESSORY','SWITCH'):
                        scope(name)
                        filter_property, previous = {
                            'ROUTE': ('routeStateFilter', 'Aligned'),
                            'SWITCH': ('switchStateFilter', 'THRU'),
                            'ACCESSORY': ('typeFilter', 'TMCC'),
                        }[name]
                        expression = 'window.controllerRoster.' + filter_property
                        pane.evaluate(expression + '="' + previous + '"')
                        before = output.calls
                        with patch.object(pane.cab,'sendControllerCommand') as command:
                            button(7,True)
                            button(7,False)
                            assert pane.evaluate('window.controllerRoster.optionsOpen'), (side,name)
                            pane.evaluate(expression + '="ALL"')
                            button(7,True)
                            button(7,False)
                            assert not pane.evaluate('window.controllerRoster.optionsOpen'), (side,name)
                            assert pane.evaluate(expression) == previous, (side,name)
                            # Missing or unavailable prior tabs return to All.
                            for unavailable in ('', 'REMOVED'):
                                pane.evaluate(expression + '="' + unavailable + '"')
                                button(7,True)
                                button(7,False)
                                assert pane.evaluate('window.controllerRoster.optionsOpen')
                                button(7,True)
                                button(7,False)
                                assert not pane.evaluate('window.controllerRoster.optionsOpen')
                                assert pane.evaluate(expression) == 'ALL', (side,name,unavailable)
                            button(7,True)
                            button(7,False)
                            button(2,True)
                            button(2,False)
                            assert not pane.evaluate('window.controllerRoster.optionsOpen')
                            assert output.calls == before, "Physical Menu must not generate pointer feedback"
                            command.assert_not_called()
                scope('ACCESSORY')
                pane.evaluate(
                    'window.activeAccessoryKey=window.controllerRows[0].key; '
                    'window.accessoryOperatingVisible=true'
                )
                QTest.qWait(100)
                assert pane.workspace.property('accessoryOperatingVisible')
                button(7,True)
                button(7,False)
                assert pane.evaluate('window.controllerRoster.optionsOpen')
                assert not pane.workspace.property('accessoryOperatingVisible')
                button(2,True)
                button(2,False)
                scope('ROUTE')
                pane.evaluate('routeOpsView.openAddRoute()')
                button(7,True)
                button(7,False)
                assert not pane.evaluate('window.controllerRoster.optionsOpen')
                pane.evaluate('routeOpsView.discardRouteBuilder()')
                scope('ENGINE')
                assert pane.cab.selectAddress('ENGINE',1)
                pane.controllers['selectedEngineController'].selectEngine(1)
                assert pane.workspace.property('engineCatalogVisible')
                button(7,True)
                button(7,False)
                assert not pane.workspace.property('engineCatalogVisible')
            else:
                scope('ROUTE')
                tools = visible_named('deckRouteRosterSearchSortKey')
                add = visible_named('rosterAddButton')
                assert tools.isEnabled() and add.isEnabled()
                for open_builder in ('openAddRoute()', 'editRoute(12)'):
                    pane.evaluate('routeOpsView.' + open_builder)
                    QTest.qWait(80)
                    assert not add.isEnabled() and not tools.isEnabled(), open_builder
                    pane.evaluate('routeOpsView.openSearchSort()')
                    assert not pane.evaluate('routeOpsView.searchSortOpen')
                    pane.evaluate('routeOpsView.discardRouteBuilder()')
                    QTest.qWait(80)
                    assert tools.isEnabled() and add.isEnabled()
                pane.evaluate('routeOpsView.openSearchSort()')
                assert pane.evaluate('routeOpsView.searchSortOpen')
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("case", ["roster-mouse", "roster-touch", "route-edit", "menu-options", "availability"])
def test_roster_feedback_and_route_editor_button_availability(case):
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", HAPTIC_CASE=case)
    result = subprocess.run(
        [sys.executable, "-c", ROSTER_HAPTIC_CHILD],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError" not in result.stderr
    assert "Binding loop" not in result.stderr
