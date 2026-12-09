"""Asset discovery and metadata/stat work never run from live Qt getters."""

from pathlib import Path
from threading import Event, get_ident
from time import monotonic, sleep
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain_ui.qt import artwork as module
from pytrain_ui.qt.artwork import ArtworkLoader
from pytrain_ui.qt.asset_cache import AssetCache


def wait_for(app, predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        app.processEvents()
        sleep(0.002)
    assert predicate()


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


def test_asset_requests_share_work_and_coalesce_ready_notifications(application):
    jobs, results = [], []
    cache = AssetCache(submit=lambda work, completed: jobs.append((work, completed)))
    cache.ready.connect(results.append)
    first, second = Mock(return_value="one"), Mock(return_value="two")
    try:
        for _ in range(1000):
            assert cache.request("first", first, "loading") == "loading"
        assert len(jobs) == 1
        assert cache.request("second", second) is None
        for queued_read, done in jobs:
            done(queued_read(), None)
        assert cache.request("first", first) == "one"
        assert cache.request("second", second) == "two"
        wait_for(application, lambda: len(results) == 1)
        assert set(results[0]) == {"first", "second"}
        first.assert_called_once()
        second.assert_called_once()
    finally:
        cache.close()


def test_invalidated_asset_results_and_failures_cannot_replace_new_revision(application):
    jobs, results = [], []
    cache = AssetCache(submit=lambda work, completed: jobs.append((work, completed)))
    cache.ready.connect(results.append)
    try:
        cache.request("asset", lambda: "old")
        cache.invalidate()
        cache.request("asset", lambda: "new")
        old_work, old_done = jobs[0]
        new_work, new_done = jobs[1]
        old_done(old_work(), None)
        assert not results
        new_done(new_work(), None)
        wait_for(application, lambda: bool(results))
        assert cache.request("asset", lambda: pytest.fail("Repeated lookup")) == "new"
        cache.invalidate()
        cache.request("asset", lambda: None, "placeholder")
        jobs[-1][1](None, OSError("unavailable"))
        assert cache.request("asset", lambda: pytest.fail("Error must remain cached until refresh")) == "placeholder"
    finally:
        cache.close()


def test_blocked_file_lookup_leaves_qt_free_and_close_does_not_join(application, tmp_path):
    entered, release, done = Event(), Event(), Event()
    calls = []
    cache = AssetCache()

    def resolve(filename):
        calls.append((filename, get_ident()))
        entered.set()
        assert release.wait(2)
        done.set()
        return tmp_path / filename

    try:
        assert cache.image("button.png", resolver=resolve) == ""
        assert entered.wait(1)
        for _ in range(100):
            assert cache.image("button.png", resolver=resolve) == ""
        application.processEvents()
        cache.close()
        assert not done.is_set()
        release.set()
        wait_for(application, done.is_set)
        assert calls == [("button.png", calls[0][1])] and calls[0][1] != get_ident()
    finally:
        release.set()
        cache.close()


@pytest.mark.parametrize("boundary", ["resolve", "stat"])
def test_artwork_request_and_cached_result_never_probe_files_on_qt(application, monkeypatch, tmp_path, boundary):
    source = str(tmp_path / "artwork.png")
    owner = get_ident()
    entered, release, prepared = Event(), Event(), Event()
    calls, completed = [], []
    original = getattr(Path, boundary)

    def probe(path, *args, **kwargs):
        assert get_ident() != owner, "Filesystem probe ran on Qt"
        calls.append(str(path))
        entered.set()
        assert release.wait(2)
        return original(path, *args, **kwargs)

    def prepare(path):
        # Exercise the actual resolver/stat boundary from image preparation.
        candidate = Path(path)
        if boundary == "resolve":
            candidate.resolve()
        else:
            candidate.stat()
        prepared.set()
        return "prepared.png"

    Path(source).touch()
    monkeypatch.setattr(Path, boundary, probe)
    monkeypatch.setattr(module, "cached_artwork", prepare)
    loader = ArtworkLoader()
    loader.artworkReady.connect(completed.append)
    try:
        assert loader.request(source) == source
        assert entered.wait(1)
        assert loader.request(source) == source and len(calls) == 1
        application.processEvents()
        release.set()
        wait_for(application, lambda: bool(completed))
        assert prepared.is_set() and completed == [source]
        assert loader.request(source) == "prepared.png"
        assert len(calls) == 1, "Cached getters must not stat the prepared image"
    finally:
        release.set()
        loader.close()


# Real Deck navigation/repainting during blocked source discovery, JSON, and stat.
# noinspection SpellCheckingInspection
ASSET_CHILD = r"""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from PySide6.QtQml import QQmlEngine
from PySide6.QtGui import QImage
from pytrain.protocol.constants import EngineType
from pytrain_ui.qt import cab_controller as cab_module
from pytrain_ui.qt import artwork as artwork_module
applications=[]
def wait_until(predicate):
    deadline=monotonic()+3
    while not predicate() and monotonic()<deadline:
        QGuiApplication.processEvents()
        sleep(.002)
    assert predicate()
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    entered,release,finished=Event(),Event(),Event()
    def checks():
        window=next(w for w in app.allWindows() if w.isVisible())
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            cab=deck.left.controllers["cabController"]
            owner=get_ident()
            with TemporaryDirectory() as folder:
                image=Path(folder)/"product.png"
                picture=QImage(30,30,QImage.Format_RGB32)
                picture.fill(Qt.white)
                assert picture.save(str(image))
                metadata=Path(folder)/"product.json"
                metadata.write_text('{"imageUrl":"https://example.invalid/product.png"}')
                original_find=cab_module.find_file
                original_load=cab_module.json.load
                original_stat=Path.stat
                def block():
                    assert get_ident()!=owner
                    entered.set()
                    assert release.wait(8)
                    finished.set()
                def find(filename,**kwargs):
                    if filename=="1.jpg":
                        if sys.argv[-1]=="discovery": block()
                        return None
                    if filename=="test-product.json": return str(metadata)
                    if filename=="product.png": return str(image)
                    return original_find(filename,**kwargs)
                def load(reader,*args,**kwargs):
                    if sys.argv[-1]=="json" and reader.name==str(metadata): block()
                    return original_load(reader,*args,**kwargs)
                def stat(path,*args,**kwargs):
                    if sys.argv[-1]=="stat" and path.name=="product.png": block()
                    return original_stat(path,*args,**kwargs)
                identity=SimpleNamespace(scope=CommandScope.ENGINE,tmcc_id=1,bt_id="test-product",engine_type_enum=EngineType.DIESEL)
                with patch.object(cab,"_artwork_state",return_value=identity), \
                     patch.object(cab_module,"find_file",find), \
                     patch.object(cab_module.json,"load",load), \
                     patch.object(Path,"stat",stat):
                    cab.refreshArtwork()
                    def probe():
                        assert isinstance(cab.artworkSource,str)
                        return entered.is_set()
                    wait_until(probe)
                    other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                    QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                    assert deck.right.workspace.property("activeScope")=="ROUTE"
                    assert not finished.is_set() and not window.grabWindow().isNull()
                    window.close()
                    assert not finished.is_set(), "Closing must not wait for blocked asset work"
                    release.set()
                    wait_until(finished.is_set)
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


@pytest.mark.qt_gui
@pytest.mark.parametrize("boundary", ["discovery", "json", "stat"])
def test_real_deck_remains_interactive_during_blocked_artwork_work(boundary):
    import os
    import subprocess
    import sys

    from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD

    child = (
        BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
        + ASSET_CHILD
        + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
    )
    result = subprocess.run(
        [sys.executable, "-c", child, boundary],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
