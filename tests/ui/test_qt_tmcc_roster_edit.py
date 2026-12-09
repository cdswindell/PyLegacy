"""TMCC roster Edit opens and retains the accessory's embedded Info tab."""

import os
import subprocess
import sys

import pytest

from tests.ui.test_qt_state_info import INFO_TABS_CHILD


# Reuse the real hardware-isolated scene; Qt API identifiers retain their spelling.
# noinspection SpellCheckingInspection
TMCC_EDIT_CHILD = (
    INFO_TABS_CHILD[: INFO_TABS_CHILD.index("def app_factory(argv):")]
    + r"""
from PySide6.QtCore import QCoreApplication, QEvent

def app_factory(argv):
    global info
    app = QGuiApplication(argv)
    def checks():
        global info
        window = None
        try:
            window = next(w for w in app.allWindows() if w.property("activeScope") is not None)
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            info = context.contextProperty("stateInfoController")
            def evaluate(source):
                expression = QQmlExpression(context,workspace,source)
                value = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return value[0] if isinstance(value,tuple) else value
            def descendants(item):
                for child in item.childItems():
                    yield child
                    yield from descendants(child)
            def visible(name):
                return next(item for item in descendants(workspace)
                            if item.objectName()==name and item.isVisible())
            def wait_for(predicate):
                deadline = monotonic()+2
                while not predicate() and monotonic()<deadline:
                    pump_events(10)
                assert predicate()
            def click(item):
                QTest.mouseClick(window,Qt.LeftButton,pos=item.mapToScene(item.boundingRect().center()).toPoint())
                pump_events(40)
            preferences = context.engine().rootContext().contextProperty("rowHeightPreferences")
            for profile,width,height in (("pi",720,1280),("pycab",800,1280),("deck",639,800)):
                window.resize(width,height+44)
                workspace.setProperty("previewProfile",profile)
                workspace.setProperty("previewWidth",width)
                workspace.setProperty("previewHeight",height)
                for size in ("small","large"):
                    preferences.setPreferredSize(size)
                    evaluate('window.changeScope("ACCESSORY",false); window.accessoryOperatingVisible=false;'
                             'accessoryCatalog.typeFilter="TMCC"')
                    pump_events(100)
                    row = visible("accessoryRosterRow-acc:60")
                    edit = next(item for item in descendants(row) if item.objectName()=="tmccAccessoryEditButton")
                    assert edit.isVisible() and edit.width()>=(64 if size=="large" else 70), (profile,size)
                    assert edit.height()>=56, (profile,size)
                    click(edit)
                    wait_for(lambda: evaluate('window.stateInfoVisible && window.stateInfoFromTab'))
                    wait_info()
                    assert evaluate('window.activeScope')=="ACCESSORY"
                    assert evaluate('window.activeAccessoryKey')=="acc:60"
                    assert evaluate('window.accessoryOperatingVisible && !window.stateInfoFromRoster')
                    assert visible("accessoryDeviceInfoTab").property("checked"), profile
                    assert visible("accessoryDeviceStateInfo").isVisible()
                    assert not any(item.isVisible() and item.objectName()=="closeStateInfoButton"
                                   for item in descendants(workspace)), "Use the embedded Info tab"
                    name = visible("accessoryRoadName")
                    panel = visible("accessoryDeviceStateInfo")
                    wait_for(lambda: panel.property("accessoryDraftId")==60 and bool(name.property("text")))
                    changed = "Edited " + profile + " " + size
                    name.setProperty("text",changed)
                    save = visible("saveAccessoryIdentity")
                    wait_for(save.isEnabled)
                    click(save)
                    wait_for(lambda: not info.property("model").get("busy") and not save.isEnabled())
                    assert name.property("text")==changed
                    pump_events(150)
                    assert evaluate('window.stateInfoVisible && window.stateInfoFromTab')
                    assert evaluate('window.accessoryOperatingVisible && window.activeScope==="ACCESSORY"')
                    assert visible("accessoryDeviceInfoTab").property("checked"), "Save must retain Info"
                    click(visible("accessoryDeviceControlTab0"))
                    assert not evaluate('window.stateInfoVisible')
                    assert evaluate('window.accessoryOperatingVisible'), "Only explicit navigation leaves Info"
                    evaluate('window.accessoryOperatingVisible=false')
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            if window is not None:
                # Dispose of text/layout objects while the GUI application still exists.
                window.close()
                window.deleteLater()
                QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
            app.exit(1 if failures else 0)
    QTimer.singleShot(200,checks)
    return app
"""
    + INFO_TABS_CHILD[INFO_TABS_CHILD.index('with (\n    patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_tmcc_roster_edit_and_save_retain_accessory_info_on_every_platform():
    pytest.importorskip("PySide6")
    result = subprocess.run(
        [sys.executable, "-c", TMCC_EDIT_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
