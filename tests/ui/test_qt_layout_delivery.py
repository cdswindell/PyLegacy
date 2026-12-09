"""Real layout controls remain interactive during blocked power/launch delivery."""

import os
import subprocess
import sys

import pytest

from tests.ui.test_qt_layout_native import LAYOUT_CHILD

# Embedded Qt identifiers and protocol names retain their public API spelling.
# noinspection SpellCheckingInspection
DELIVERY_CHILD = (
    LAYOUT_CHILD[: LAYOUT_CHILD.index("def app_factory(argv):")]
    + r"""
from threading import Event, get_ident
from time import monotonic, sleep
applications = []
def app_factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    entered, release, finished, halted = Event(), Event(), Event(), Event()
    def wait_for(predicate):
        deadline = monotonic()+3
        while not predicate() and monotonic()<deadline:
            app.processEvents()
            sleep(.002)
        assert predicate()
    def descendants(item):
        yield item
        for child in item.childItems():
            yield from descendants(child)
    def named(name, parent):
        return next(item for item in descendants(parent) if item.objectName()==name and item.isVisible())
    def click(item, window):
        QTest.mouseClick(window,Qt.LeftButton,pos=item.mapToScene(item.boundingRect().center()).toPoint())
    def checks():
        window = next(w for w in app.allWindows() if w.isVisible())
        try:
            panes = [named("layoutPane"+str(i),window.contentItem()) for i in (0,1)]
            controller = panes[0].property("controller")
            controller.selectPanel("launch")
            pump_events(60)
            wait_for(lambda: named("layoutLaunchPower",panes[0]).isVisible())
            def blocked(request, **_kwargs):
                assert get_ident()!=gui_thread
                if request.is_halt or request.is_system_halt:
                    halted.set()
                    return
                entered.set()
                assert release.wait(8)
                finished.set()
            gui_thread = get_ident()
            with patch.object(CommandReq,"send",blocked):
                if sys.argv[-1]=="launch":
                    click(named("layoutLaunchPower",panes[0]),window)
                    assert controller.launch.model["powered"]
                else:
                    controller.selectPanel("power")
                    controller.activate(controller.rows[0]["key"])
                wait_for(entered.is_set)
                click(named("layoutAllStop",panes[1]),window)
                wait_for(halted.is_set)
                assert not finished.is_set()
                controller.selectPanel("routes")
                assert controller.panel=="routes" and not window.grabWindow().isNull()
                window.close()
                assert not finished.is_set(), "Closing must not join blocked transport"
                release.set()
                wait_for(finished.is_set)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            window.close()
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + LAYOUT_CHILD[LAYOUT_CHILD.index("panes = [tuple(PANELS)]") :].replace(
        "full_screen=len(sys.argv) > 2", "full_screen=False"
    )
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("entry", ["launch", "power"])
def test_layout_controls_repaint_and_close_while_delivery_is_blocked(entry):
    result = subprocess.run(
        [sys.executable, "-c", DELIVERY_CHILD, "2", entry],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
