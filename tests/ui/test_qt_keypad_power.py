"""Keypad power actions target entered addresses without moving the current cab."""

import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from pytrain_ui.contracts import EngineViewState

from tests.ui.test_qt_deck import DECK_CHILD


@pytest.fixture
def power_cab(monkeypatch):
    core = pytest.importorskip("PySide6.QtCore")
    module = pytest.importorskip("pytrain_ui.qt.cab_controller")
    application = core.QCoreApplication.instance() or core.QCoreApplication([])
    states = {}
    for seed_scope, seed_address in ((CommandScope.ENGINE, 10), (CommandScope.ENGINE, 2), (CommandScope.TRAIN, 42)):
        states[seed_scope, seed_address] = SimpleNamespace(
            scope=seed_scope, tmcc_id=seed_address, is_legacy=True, is_deleted=False, is_diesel=True
        )
    adapters = []
    requests = []

    class AddressStateAdapter:
        def __init__(self, scope, address, *, watch=True):
            self.state = states[scope, address]
            self.watch = watch
            self.closed = False
            adapters.append(self)

        def current(self):
            return EngineViewState(scope=self.state.scope.name, tmcc_id=self.state.tmcc_id)

        @staticmethod
        def subscribe(_listener):
            return lambda: None

        def shutdown(self):
            self.closed = True

    store = Mock()
    store.get_all.return_value = []
    monkeypatch.setattr(ComponentStateStore, "get", lambda: store)
    monkeypatch.setattr(
        ComponentStateStore, "get_state", lambda scope, address, **_kwargs: states.get((scope, address))
    )
    monkeypatch.setattr("pytrain_ui.qt.cab_controller.PyTrainCabStateAdapter", AddressStateAdapter)
    cab = module.CabController(CommandScope.ENGINE, 10, request_sender=requests.append)
    try:
        yield cab, states, adapters, requests
    finally:
        cab.close()
        application.processEvents()


@pytest.mark.parametrize("scope,address", [(CommandScope.ENGINE, 2), (CommandScope.TRAIN, 42)])
@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("startup", [False, True])
@pytest.mark.parametrize("held", [False, True])
def test_keypad_power_preserves_selection_and_uses_standard_commands(power_cab, scope, address, legacy, startup, held):
    cab, states, adapters, requests = power_cab
    states[scope, address].is_legacy = legacy
    changed = Mock()
    cab.stateChanged.connect(changed)
    assert cab.powerForAddress(scope.name, address, startup, held) == ""
    assert (cab.scope, cab.tmccId) == ("ENGINE", 10)
    changed.assert_not_called()
    assert len(requests) == 1
    request = requests[0]
    commands = TMCC2EngineCommandEnum if legacy else TMCC1EngineCommandEnum
    name = ("START_UP_" if startup else "SHUTDOWN_") + ("DELAYED" if held and legacy else "IMMEDIATE")
    assert request.command == commands[name]
    assert (request.scope, request.address) == (scope, address)
    assert not adapters[-1].watch and adapters[-1].closed


@pytest.mark.parametrize("scope,address", [("SWITCH", 2), ("ENGINE", 0), ("ENGINE", 10000), ("ENGINE", 7)])
def test_keypad_power_rejects_invalid_or_unknown_targets(power_cab, scope, address):
    cab, _states, _adapters, requests = power_cab
    assert cab.powerForAddress(scope, address, True, False)
    assert requests == []
    assert (cab.scope, cab.tmccId) == ("ENGINE", 10)


# Native Qt identifiers in the embedded fixture keep their API spelling.
# noinspection SpellCheckingInspection
POWER_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum as Engine1
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum as Engine2
from pytrain_ui.qt.app import _run
mode = sys.argv[1]
train = store.get_state(CommandScope.TRAIN, 42)
train.initialize(CommandScope.TRAIN, 42)
train.comp_data.road_name = "New train"
train.comp_data.control_type = 2
train.comp_data.engine_type = 0


def assert_footer_inside(keypad):
    popup_parent = keypad.property("parent")
    content_bottom = keypad.property("y") + keypad.property("height") - keypad.property("bottomPadding")
    for name in ("tmccKeypadCloseButton", "tmccKeypadSetAddressButton"):
        footer = keypad.findChild(QObject, name)
        if not footer.isVisible():
            continue
        bottom = footer.mapToItem(popup_parent, QPointF(footer.width(), footer.height())).y()
        assert bottom <= content_bottom + 0.5, ("Footer must fit inside the keypad", name, bottom, content_bottom)


def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.isVisible())
            context = QQmlEngine.contextForObject(window)
            if mode == "deck":
                deck = context.contextProperty("deckController")
                deck._timer.stop()
                # Exercise each physical pane's first popup before any preview
                # profile change can refresh its overlay coordinate mapping.
                for first_pane in (deck.left, deck.right):
                    first_pane.evaluate('window.activeScope="ENGINE"; window.engineCatalogVisible=true; '
                                        'engineCatalog.openTmccKeypad()')
                    QTest.qWait(70)
                    first_keypad = first_pane.workspace.findChild(QObject, "engineTmccKeypad")
                    workspace_top = first_pane.workspace.mapToScene(QPointF(0, 0))
                    workspace_bottom = first_pane.workspace.mapToScene(
                        QPointF(first_pane.workspace.width(), first_pane.workspace.height()))
                    popup_top = first_keypad.property("parent").mapToScene(
                        QPointF(first_keypad.property("x"), first_keypad.property("y")))
                    popup_width = first_keypad.property("width")
                    assert 394 <= popup_width <= workspace_bottom.x() - workspace_top.x() - 20
                    assert popup_top.x() >= workspace_top.x(), (popup_top, workspace_top)
                    assert popup_top.y() >= workspace_top.y(), (popup_top, workspace_top)
                    assert popup_top.x() + popup_width <= workspace_bottom.x()
                    assert popup_top.y() + first_keypad.property("height") <= workspace_bottom.y()
                    first_close = first_keypad.findChild(QObject, "tmccKeypadCloseButton")
                    first_set = first_keypad.findChild(QObject, "tmccKeypadSetAddressButton")
                    assert first_set.isVisible()
                    assert first_close.width() == first_set.width() >= 145
                    assert_footer_inside(first_keypad)
                    first_keypad.setProperty("errorText", "No engine found. Choose an engine or train from the roster.")
                    QTest.qWait(40)
                    assert_footer_inside(first_keypad)
                    first_keypad.setProperty("errorText", "")
                    first_pane.evaluate('engineCatalog.controllerClosePopup()')
                    QTest.qWait(40)
                pane = deck.right
            else:
                from pytrain_ui.qt.deck import QtDeckPane
                pane = QtDeckPane({"cabController": context.contextProperty("cabController")})
                pane.workspace = window.property("workspace")
            pane.workspace.setProperty("deckPane", False)
            touch = QTest.createTouchDevice()
            sent = []
            with patch.object(CommandReq, "send", lambda request, **_kwargs: sent.append(request)):
                for profile in ("pi", "pycab", "deck"):
                    pane.workspace.setProperty("previewProfile", profile)
                    for legacy in (False, True):
                        commands = Engine2 if legacy else Engine1
                        for scope, address, previous_scope, previous_id in (
                            ("ENGINE", 2, "TRAIN", 41), ("TRAIN", 42, "ENGINE", 1)
                        ):
                            target = store.get_state(CommandScope[scope], address)
                            target.comp_data.control_type = 2 if legacy else 1
                            for startup in (True, False):
                                assert pane.cab.selectAddress(previous_scope, previous_id)
                                pane.evaluate('window.activeScope="' + scope + '"; '
                                              'window.engineCatalogVisible=true; engineCatalog.openTmccKeypad()')
                                QTest.qWait(70)
                                keypad = pane.workspace.findChild(QObject, "engineTmccKeypad")
                                keypad.setProperty("entryText", str(address))
                                QTest.qWait(20)
                                assert keypad.property("showPowerActions")
                                assert keypad.property("height") <= window.height() - 20, (
                                    profile, keypad.property("availableBounds"), keypad.property("height"),
                                    window.height()
                                )
                                close_key = keypad.findChild(QObject, "tmccKeypadCloseButton")
                                set_key = keypad.findChild(QObject, "tmccKeypadSetAddressButton")
                                if set_key.isVisible():
                                    assert set_key.property("text") == "Set"
                                    assert close_key.width() == set_key.width()
                                    assert close_key.width() >= 145
                                    popup_parent = keypad.property("parent")
                                    popup_right = keypad.property("x") + keypad.property("width")
                                    for footer_key in (close_key, set_key):
                                        footer_left = footer_key.mapToItem(popup_parent, QPointF(0, 0)).x()
                                        assert footer_left >= keypad.property("x")
                                        assert footer_left + footer_key.width() <= popup_right
                                assert_footer_inside(keypad)
                                if profile == "deck":
                                    panel = keypad.property("boundsItem")
                                    panel_top = panel.mapToScene(QPointF(0, 0))
                                    panel_bottom = panel.mapToScene(QPointF(panel.width(), panel.height()))
                                    popup_top = keypad.property("parent").mapToScene(
                                        QPointF(keypad.property("x"), keypad.property("y")))
                                    assert popup_top.x() >= panel_top.x(), (popup_top, panel_top)
                                    assert popup_top.y() >= panel_top.y(), (popup_top, panel_top)
                                    assert popup_top.x() + keypad.property("width") <= panel_bottom.x()
                                    assert popup_top.y() + keypad.property("height") <= panel_bottom.y()
                                key = keypad.findChild(QObject, "tmccKeypadStartupButton" if startup
                                                       else "tmccKeypadShutdownButton")
                                assert key.isVisible() and key.isEnabled() and key.property("beveled")
                                assert key.findChild(QObject, "buttonBevel").property("beveled")
                                assert key.property("trialIcon") == ("power-on" if startup else "power-off")
                                caption = key.findChild(QObject, "functionButtonLabel")
                                assert caption.isVisible() and caption.property("perspectiveTilt") == 30
                                position = key.mapToScene(key.boundingRect().center()).toPoint()
                                held = (int(legacy) + int(scope == "TRAIN") + int(not startup)) % 2 == 0
                                use_touch = (profile == "deck") or legacy
                                sent.clear()
                                if use_touch:
                                    QTest.touchEvent(window, touch).press(0, position, window).commit()
                                else:
                                    QTest.mousePress(window, Qt.LeftButton, pos=position)
                                QTest.qWait(1100 if held else 70)
                                assert (pane.cab.scope, pane.cab.tmccId) == (previous_scope, previous_id)
                                assert keypad.property("visible"), "Held navigation must wait for release"
                                if held:
                                    wait_until(lambda: len(sent) == 1)
                                else:
                                    assert sent == []
                                if use_touch:
                                    QTest.touchEvent(window, touch).release(0, position, window).commit()
                                else:
                                    QTest.mouseRelease(window, Qt.LeftButton, pos=position)
                                wait_until(lambda: len(sent) == 1 and not keypad.property("visible"))
                                expected = ("START_UP_" if startup else "SHUTDOWN_") + (
                                    "DELAYED" if held and legacy else "IMMEDIATE"
                                )
                                assert sent[0].command == commands[expected], (profile, scope, held, sent)
                                assert (sent[0].scope.name, sent[0].address) == (scope, address)
                                assert (pane.cab.scope, pane.cab.tmccId) == (
                                    (scope, address) if startup else (previous_scope, previous_id)
                                )
                                assert pane.evaluate("window.activeScope") == (scope if startup else previous_scope)
                                assert not pane.evaluate("window.engineCatalogVisible")
                                view = pane.workspace.findChild(QObject, "operatingCabView")
                                assert not view.property("effectsVisible") and not view.property("stateInfoVisible")
                                QTest.qWait(40)
                                assert len(sent) == 1, "Release must not send a second power command"
            assert window.grabWindow().save("/private/tmp/keypad-power-" + mode + ".png")
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
    .replace(
        "result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)",
        'result = _run(CommandScope.ENGINE, 1, [], deck=(mode == "deck"), full_screen=False)',
    )
    .replace("    stop.assert_called_once_with()", '    if mode == "deck":\n        stop.assert_called_once_with()')
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["single", "deck"])
def test_keypad_power_commands_and_navigation_across_profiles(mode):
    result = subprocess.run(
        [sys.executable, "-c", POWER_CHILD, mode],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=65,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr
