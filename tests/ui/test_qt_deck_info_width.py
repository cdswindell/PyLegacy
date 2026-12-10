"""Deck locomotive and train Info fields span the pane despite vertical fitting."""

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


# Native Qt and QML identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
INFO_WIDTH_CHILD = (
    DECK_SETUP
    + r"""
from PySide6.QtQml import QQmlEngine

def visible_named(item, name):
    if item.objectName() == name and item.isVisible():
        return item
    for child in item.childItems():
        found = visible_named(child, name)
        if found is not None:
            return found
    return None

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            for pane in (deck.left, deck.right):
                for scope, address in (("ENGINE", 1), ("TRAIN", 41)):
                    for from_roster in (False, True):
                        pane.evaluate('window.changeScope(' + repr(scope) + ', false)')
                        assert pane.cab.selectAddress(scope, address)
                        pane.evaluate('window.engineCatalogVisible = ' + str(from_roster).lower())
                        QTest.qWait(50)
                        if not from_roster:
                            tabs = visible_named(pane.workspace, "cabPageTabs")
                            artwork = visible_named(pane.workspace, "locomotiveArtwork")
                            original_tabs = tabs.mapToScene(QPointF(0, 0))
                            original_artwork = artwork.mapToScene(QPointF(0, 0))
                        pane.evaluate('window.openStateInfo(' + repr(scope) + ', ' + str(address) + ', '
                                      + str(from_roster).lower() + ')')
                        controller = pane.controllers["stateInfoController"]
                        wait_until(lambda: controller.model.get("tmccId") == address
                                   and controller.model.get("identity"))
                        QTest.qWait(120)
                        if not from_roster:
                            current_tabs = tabs.mapToScene(QPointF(0, 0))
                            current_artwork = artwork.mapToScene(QPointF(0, 0))
                            assert abs(current_tabs.y() - original_tabs.y()) < 1, "Info must not shift the tab strip"
                            assert abs(current_artwork.y() - original_artwork.y()) < 1, "Info must not shift the image"
                        details = visible_named(pane.workspace, "stateInfoDetails")
                        name = visible_named(pane.workspace, "stateInfoIdentity-name")
                        assert details is not None and name is not None
                        left = name.mapToItem(details, QPointF(0, 0)).x()
                        right = name.mapToItem(details, QPointF(name.width(), 0)).x()
                        assert abs(left) < 1 and abs(right - details.width()) < 1, (
                            scope, from_roster, left, right, details.width())
                        footer = visible_named(pane.workspace, "stateInfoFooter")
                        bottom = name.mapToScene(QPointF(0, name.height())).y()
                        assert bottom <= footer.mapToScene(QPointF(0, 0)).y()
                        pane.evaluate("window.closeStateInfo()")
                        QTest.qWait(30)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    QTimer.singleShot(250, checks)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_engine_and_train_info_fields_fill_each_deck_pane_from_tabs_and_rosters():
    result = run_native_program(INFO_WIDTH_CHILD, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "undefined behavior"):
        assert diagnostic not in result.stderr, result.stderr
