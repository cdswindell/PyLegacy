"""Physical dialog actions use the visible button and the topmost editor."""

import json

import pytest

from pytrain.gui.controller.steam_deck_input import DEFAULT_PROFILE
from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


# Embedded Qt and production object identifiers retain their exact spelling.
# noinspection SpellCheckingInspection
DIALOG_CHILD = (
    DECK_SETUP
    + r"""
from PySide6.QtQml import QQmlEngine

def factory(argv):
    app=QGuiApplication(argv)
    def checks():
        try:
            window=next(w for w in app.allWindows() if w.isVisible())
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            save_button=int(sys.argv[2])
            def press(button):
                deck._router.handle(DeckAction("ui_control","focused",1,"pressed",button))
                deck._router.handle(DeckAction("ui_control","focused",0,"released",button))
            for side,pane in (("left",deck.left),("right",deck.right)):
                deck.focusPane(side)
                pane.evaluate('window.changeScope("SWITCH",false); switchOpsView.editSwitch(12)')
                view=pane.evaluate("switchOpsView")
                editor=view.findChild(QObject,"switchEditor")
                field=view.findChild(QObject,"roadNameField")
                wait_until(lambda: editor.property("visible") and field.property("text"))
                parent_save=view.findChild(QObject,"switchEditorSave")
                save_hits=[]
                parent_save.clicked.connect(lambda: save_hits.append(True))
                original=field.property("text")
                keyboard=field.findChild(QObject,"searchKeyboard")
                keyboard.openFor(field)
                entry=keyboard.findChild(QObject,"searchKeyboardEntry")
                wait_until(lambda: entry.property("activeFocus"))
                assert entry.property("cursorPosition")==len(original)
                assert not entry.property("selectedText")
                assert entry.property("cursorVisible")
                keyboard.typeKey("Z")
                assert field.property("text")==original+"Z", "Road Name typing must append to the existing text"
                wait_until(lambda: keyboard.property("visible"))
                assert field.property("text")!=original
                press(2)
                assert not keyboard.property("visible") and editor.property("visible")
                assert field.property("text")==original, "X must run the keyboard's real Cancel restoration"
                assert not save_hits
                keyboard.openFor(field)
                keyboard.typeKey("Q")
                wait_until(lambda: keyboard.property("visible"))
                if save_button!=0:
                    press(0)
                    assert keyboard.property("visible"), "Custom Save bindings must replace the default A"
                press(save_button)
                assert not keyboard.property("visible") and editor.property("visible"), (
                    "Saving the topmost keyboard must not save its parent editor")
                assert not save_hits
                press(save_button)
                wait_until(lambda: not editor.property("visible"))
                assert len(save_hits)==1, "The configured key must activate the actual Save button once"
                pane.evaluate('switchOpsView.editSwitch(12)')
                wait_until(lambda: editor.property("visible"))
                field.setProperty("text","Cancel this draft")
                press(1)
                assert not editor.property("visible"), "B must return from a single-page editor"
                pane.evaluate('window.changeScope("ACCESSORY",false); accessoryLcsConfig.open()')
                panel=pane.evaluate("accessoryLcsConfig")
                wait_until(lambda: panel.property("visible"))
                press(0)
                assert panel.property("page")==0, "A must respect the disabled Next button"
                controller=panel.property("controller")
                controller.selectDevice("amc2")
                press(0)
                assert panel.property("page")==1
                press(1)
                assert panel.property("page")==0, "B follows the configuration Back action"
                press(0)
                assert panel.property("page")==1
                before=controller.options
                press(0)
                assert panel.property("page")==2 and controller.options==before, (
                    "A advances without changing the highlighted configuration option")
                press(0)
                assert panel.property("page")==3
                press(1)
                assert panel.property("page")==2
                press(2)
                assert not panel.property("visible")
                panel.open()
                panel.setProperty("showingModules",True)
                press(0)
                assert not panel.property("visible"), "A follows the same footer button when it says Close"
                parent_save.clicked.disconnect()
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250,checks)
    return app
"""
    + DECK_RUN.replace("full_screen=False", "full_screen=False, controller_profile=sys.argv[1]")
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("custom_save", [False, True])
def test_dialog_actions_save_topmost_editor_cancel_drafts_and_follow_lcs_footer(tmp_path, custom_save):
    profile = json.loads(DEFAULT_PROFILE.read_text())
    button = 3 if custom_save else 0
    profile["ui"]["popup"]["save"] = [f"button:{button}"]
    path = tmp_path / "dialog-controls.json"
    path.write_text(json.dumps(profile))
    result = run_native_program(DIALOG_CHILD, arguments=(str(path), str(button)), timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
