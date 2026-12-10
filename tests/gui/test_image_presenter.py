from __future__ import annotations

from types import SimpleNamespace

import pytest

import src.pytrain.gui.controller.image_presenter as mod
from src.pytrain.protocol.constants import CommandScope
from src.pytrain.utils import path_utils


def _noop(*_args, **_kwargs) -> None:
    return None


class _NullContext:
    def __enter__(self):
        return self

    @staticmethod
    def __exit__(exc_type, exc, tb):
        return False


class _DummyImageBox:
    def __init__(self) -> None:
        self.visible = False
        self.show_calls = 0
        self.hide_calls = 0
        self.config_calls: list[dict] = []
        self.tk = SimpleNamespace(config=self._config)

    def _config(self, **kwargs) -> None:
        self.config_calls.append(kwargs)

    def show(self) -> None:
        self.visible = True
        self.show_calls += 1

    def hide(self) -> None:
        self.visible = False
        self.hide_calls += 1


class _DummyImage:
    def __init__(self) -> None:
        self.image = None
        self.config_calls: list[dict] = []
        self.tk = SimpleNamespace(config=self._config)

    def _config(self, **kwargs) -> None:
        self.config_calls.append(kwargs)


class _RecordingExecutor:
    def __init__(self) -> None:
        self.submitted: list[tuple] = []

    def submit(self, *args):
        self.submitted.append(args)
        return None


def _build_host(scope: CommandScope, ids: dict[CommandScope, int], image_cache: dict | None = None):
    scoped_ids = dict(ids)
    queued_messages: list[tuple] = []
    return SimpleNamespace(
        scope=scope,
        _scope_tmcc_ids=scoped_ids,
        scope_tmcc_id=lambda the_scope=None: scoped_ids.get(the_scope or scope, 0),
        _image_cache=dict(image_cache or {}),
        queued_messages=queued_messages,
        queue_message=lambda callback, *args: queued_messages.append((callback, args)),
        image_box=_DummyImageBox(),
        image=_DummyImage(),
        active_state=None,
        avail_image_height=96,
        avail_image_width=192,
        locked=lambda: _NullContext(),
        _state_store=SimpleNamespace(get_state=lambda *_args, **_kwargs: None),
        state_store=SimpleNamespace(get_state=lambda *_args, **_kwargs: None),
        get_prod_info=lambda *_args, **_kwargs: pytest.fail("Unexpected product lookup"),
        get_scaled_image=lambda *_args, **_kwargs: object(),
        get_image=lambda *_args, **_kwargs: object(),
        get_configured_accessory=lambda *_args, **_kwargs: None,
        is_accessory_view=lambda *_args, **_kwargs: False,
        get_accessory_view=lambda *_args, **_kwargs: None,
        _image_presenter=None,
    )


def test_clear_caches_clears_image_and_path_indexes(monkeypatch: pytest.MonkeyPatch) -> None:
    # Exercise real cache clearing without forcing unrelated tests to rescan every asset.
    monkeypatch.setattr(path_utils, "_INDEX_CACHE", {(path_utils.DEFAULT_PLACES, False): {"cached": []}})
    host = SimpleNamespace(
        _image_cache={"cached": object()},
        reset_prod_info_cache=lambda: None,
        locked=lambda: _NullContext(),
    )
    presenter = mod.ImagePresenter.__new__(mod.ImagePresenter)
    presenter._host = host
    presenter._checked_for_custom_images = {1}
    presenter._pending_custom_images = {2}

    presenter.clear_caches()

    assert host._image_cache == {}
    assert presenter._checked_for_custom_images == set()
    assert presenter._pending_custom_images == set()
    assert path_utils._INDEX_CACHE == {}


def test_update_ignores_stale_engine_callback_for_other_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    host = _build_host(
        scope=CommandScope.ACC,
        ids={CommandScope.ACC: 12, CommandScope.ENGINE: 7, CommandScope.TRAIN: 0},
        image_cache={(CommandScope.ENGINE, 7): object()},
    )
    # The headless host supplies the presenter API without constructing a live GUI.
    # noinspection PyTypeChecker
    presenter = mod.ImagePresenter(host)
    host._image_presenter = presenter

    calc_calls: list[int] = []
    monkeypatch.setattr(presenter, "calc_box_size", lambda: calc_calls.append(1) or (96, 192), raising=True)

    presenter.update(key=(CommandScope.ENGINE, 7))

    assert calc_calls == []
    assert host.image_box.show_calls == 0
    assert host.image_box.hide_calls == 0
    assert host.image.config_calls == []


def test_update_uses_cached_engine_image_without_recalculating_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    img = object()
    host = _build_host(
        scope=CommandScope.ENGINE,
        ids={CommandScope.ENGINE: 5, CommandScope.TRAIN: 0},
        image_cache={(CommandScope.ENGINE, 5): img},
    )
    # The headless host supplies the presenter API without constructing a live GUI.
    # noinspection PyTypeChecker
    presenter = mod.ImagePresenter(host)
    host._image_presenter = presenter

    calc_calls: list[int] = []
    monkeypatch.setattr(presenter, "calc_box_size", lambda: calc_calls.append(1) or (96, 192), raising=True)

    presenter.update(tmcc_id=5)

    assert calc_calls == []
    assert host.image_box.config_calls[-1] == {"width": 192, "height": 96}
    assert host.image.config_calls[-1] == {"image": img}
    assert host.image_box.show_calls == 1


def test_update_accepts_relevant_engine_callback_for_active_train(monkeypatch: pytest.MonkeyPatch) -> None:
    img = object()
    host = _build_host(
        scope=CommandScope.TRAIN,
        ids={CommandScope.TRAIN: 40, CommandScope.ENGINE: 7},
        image_cache={(CommandScope.ENGINE, 7): img},
    )
    # The headless host supplies the presenter API without constructing a live GUI.
    # noinspection PyTypeChecker
    presenter = mod.ImagePresenter(host)
    host._image_presenter = presenter

    calc_calls: list[int] = []
    monkeypatch.setattr(presenter, "calc_box_size", lambda: calc_calls.append(1) or (96, 192), raising=True)

    # Replay the existing engine/train callback tuple, including its train address.
    # noinspection PyTypeChecker
    presenter.update(key=(CommandScope.ENGINE, 7, 40))

    assert calc_calls == []
    assert host._image_cache[(CommandScope.TRAIN, 40)] is img
    assert host.image.config_calls[-1] == {"image": img}
    assert host.image_box.show_calls == 1


def test_update_schedules_custom_image_lookup_without_product_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    host = _build_host(
        scope=CommandScope.ENGINE,
        ids={CommandScope.ENGINE: 12, CommandScope.TRAIN: 0},
    )
    # The headless host supplies the presenter API without constructing a live GUI.
    # noinspection PyTypeChecker
    presenter = mod.ImagePresenter(host)
    presenter._executor.shutdown(wait=False, cancel_futures=True)
    presenter._executor = _RecordingExecutor()
    host._image_presenter = presenter
    monkeypatch.setattr(presenter, "refresh_box_size", lambda: (96, 192), raising=True)
    product_calls: list[int] = []
    host.get_prod_info = lambda *_args, **_kwargs: product_calls.append(1) or None

    presenter.update(tmcc_id=12)

    assert product_calls == []
    assert 12 in presenter._pending_custom_images
    assert 12 not in presenter._checked_for_custom_images
    assert len(presenter._executor.submitted) == 1
    submitted = presenter._executor.submitted[0]
    assert submitted[:5] == (presenter._load_custom_image, 12, None)
    assert host.image_box.hide_calls == 0


def test_custom_image_miss_marks_checked_and_queues_update(monkeypatch: pytest.MonkeyPatch) -> None:
    host = _build_host(
        scope=CommandScope.ENGINE,
        ids={CommandScope.ENGINE: 12, CommandScope.TRAIN: 0},
    )
    # The headless host supplies the presenter API without constructing a live GUI.
    # noinspection PyTypeChecker
    presenter = mod.ImagePresenter(host)
    monkeypatch.setattr(presenter, "update", _noop)
    monkeypatch.setattr(presenter, "refresh_box_size", _noop)
    presenter._pending_custom_images.add(12)

    presenter._finish_custom_image_lookup(12, None, None)

    assert 12 not in presenter._pending_custom_images
    assert 12 in presenter._checked_for_custom_images
    assert host._image_cache == {}


def test_custom_image_hit_caches_photo_image_and_queues_train_update(monkeypatch: pytest.MonkeyPatch) -> None:
    host = _build_host(
        scope=CommandScope.TRAIN,
        ids={CommandScope.TRAIN: 40, CommandScope.ENGINE: 7},
    )
    # The headless host supplies the presenter API without constructing a live GUI.
    # noinspection PyTypeChecker
    presenter = mod.ImagePresenter(host)
    monkeypatch.setattr(presenter, "update", _noop)
    monkeypatch.setattr(presenter, "refresh_box_size", _noop)
    presenter._pending_custom_images.add(7)
    prepared = object()
    # Replace the imported native image factory with a recording headless double.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(mod, "PhotoImage", lambda image: ("photo", image), raising=True)

    # A sentinel image verifies cache ownership without creating a native Tk image.
    # noinspection PyTypeChecker
    presenter._finish_custom_image_lookup(7, 40, prepared)

    assert host._image_cache[(CommandScope.ENGINE, 7)] == prepared
    assert 7 in presenter._checked_for_custom_images
