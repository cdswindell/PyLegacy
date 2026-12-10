"""LCS settings and address maps remain usable while live component capture waits."""

from threading import Event, Thread, get_ident
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Bpc2Action, PdiCommand
from pytrain.pdi.pdi_device import PdiDevice
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import lcs_snapshot as module
from pytrain_ui.qt.asset_cache import AssetCache
from pytrain_ui.qt.lcs_controller import LcsConfigController
from tests.ui.test_qt_info_snapshot import wait_for
from tests.ui.test_qt_record_transactions import records as records


@pytest.fixture
def configurator(records, monkeypatch):
    app, states = records
    packet = Bpc2Req(8, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2, restore=False)
    packets = [Bpc2Req(packet.as_bytes)]
    monkeypatch.setattr(ComponentStateStore, "is_built", lambda: True)
    monkeypatch.setattr(PdiStateStore, "is_built", lambda: True)
    monkeypatch.setattr(
        PdiStateStore, "get", lambda: SimpleNamespace(keys=lambda: [PdiDevice.BPC2], get_all=lambda _key: packets)
    )
    sender = Mock()
    controller = LcsConfigController(command_sender=sender, background_refresh=True)
    controller.selectConfiguredModule("bpc2", 8, "ACC")
    yield app, states, controller, sender, packets
    controller.close()
    app.processEvents()


@pytest.mark.parametrize("close_pending", [False, True])
def test_lcs_queries_edits_configure_and_close_do_not_wait_on_live_component(configurator, monkeypatch, close_pending):
    app, states, controller, sender, _packets = configurator
    state = states[CommandScope.ACC][8]
    held, release, entered, finished = Event(), Event(), Event(), Event()
    capture = module.detached_state
    threads = []
    owner = get_ident()
    changed = Mock()

    def read(value, copies=None):
        if value is state:
            entered.set()
            threads.append(get_ident())
        result = capture(value, copies)
        if value is state:
            finished.set()
        return result

    def hold():
        with state.synchronizer:
            held.set()
            assert release.wait(3)

    monkeypatch.setitem(vars(module), "detached_state", read)
    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        for _ in range(1000):
            controller.refreshModules()
        wait_for(app, entered.is_set)
        # No configurator property should consult the live stores after capture.
        original = ComponentStateStore.get

        def checked_store():
            assert get_ident() != owner
            return original()

        monkeypatch.setattr(ComponentStateStore, "get", checked_store)
        assert controller.property("modules")[0]["module"] == "BPC2"
        assert controller.property("assignments") and controller.property("conflicts") == []
        assert controller.property("currentConfiguration")
        controller.setOptionChecked("restore", True)
        assert next(option for option in controller.property("options") if option["key"] == "restore")["checked"]
        if close_pending:
            controller.close()
            controller.changed.connect(changed)
        else:
            # Configure uses the displayed draft without waiting for discovery.
            assert controller.configure() == ""
            sender.submit.assert_called_once()
        assert not finished.is_set()
        release.set()
        wait_for(app, finished.is_set)
        app.processEvents()
        if close_pending:
            changed.assert_not_called()
        else:
            assert next(option for option in controller.property("options") if option["key"] == "restore")["checked"]
        assert threads and all(thread != owner for thread in threads)
        assert len(threads) <= 2
    finally:
        release.set()
        holder.join(1)


def test_reported_refresh_does_not_replace_a_touched_option(configurator):
    app, _states, controller, _sender, packets = configurator
    controller.setOptionChecked("restore", True)
    packet = Bpc2Req(8, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2, restore=False)
    packets[0] = Bpc2Req(packet.as_bytes)
    completed = Event()
    # Observe the reader boundary even when identical reported data emits no change.
    # noinspection PyProtectedMember
    controller._address_loader.ready.connect(lambda _snapshot: completed.set())
    controller.refreshModules()
    wait_for(app, completed.is_set)
    assert controller.property("modeKey") == "acc_8"
    assert next(option for option in controller.property("options") if option["key"] == "restore")["checked"]


def test_cached_config_packet_is_detached_from_later_live_packet_mutation(configurator):
    app, _states, controller, _sender, packets = configurator
    completed = Event()
    # Observe both initial seeding and the later metadata capture explicitly.
    # noinspection PyProtectedMember
    loader = controller._address_loader
    assert loader is not None
    loader.ready.connect(lambda _snapshot: completed.set())
    controller.refreshModules()
    wait_for(app, completed.is_set)
    completed.clear()
    before = controller.property("currentConfiguration")
    # Mutate the live packet; the shown capture owns its previous mode value.
    vars(packets[0])["_mode"] = 3
    vars(packets[0])["_restore"] = True
    assert controller.property("currentConfiguration") == before
    controller.refreshModules()
    wait_for(app, completed.is_set)
    assert controller.property("currentConfiguration") != before
    # Fresh reported metadata does not silently change the displayed draft mode.
    assert controller.property("modeKey") == "acc_8"


def test_close_does_not_wait_for_readback_subscription_cleanup(configurator, monkeypatch):
    app, _states, controller, sender, _packets = configurator
    entered, release, finished = Event(), Event(), Event()
    owner = get_ident()
    threads = []

    def unsubscribe(*_args, **_kwargs):
        threads.append(get_ident())
        entered.set()
        try:
            assert release.wait(2)
        finally:
            finished.set()

    dispatcher = Mock()
    dispatcher.unsubscribe.side_effect = unsubscribe
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: True)
    monkeypatch.setattr(PdiDispatcher, "get", lambda: dispatcher)
    assert controller.configure() == ""
    try:
        controller.close()
        sender.close.assert_called_once()
        wait_for(app, entered.is_set)
        assert not finished.is_set()
        assert threads and all(thread != owner for thread in threads)
    finally:
        release.set()
        wait_for(app, finished.is_set)


def test_close_continues_remaining_resources_after_ordinary_cleanup_failure(configurator, monkeypatch):
    _app, _states, controller, sender, _packets = configurator
    # Inject an ordinary resource failure at the owned cleanup boundary.
    # noinspection PyProtectedMember
    assets = cast(AssetCache, controller._assets)
    original = assets.close
    failed = Mock(side_effect=RuntimeError("asset cleanup failed"))
    # noinspection PyProtectedMember
    monkeypatch.setattr(assets, "close", failed)
    controller.close()
    failed.assert_called_once()
    sender.close.assert_called_once()
    # Restore the resource and exercise the explicit retry without gating exit.
    # noinspection PyProtectedMember
    monkeypatch.setattr(assets, "close", original)
    controller.close()
    assert sender.close.call_count == 2


@pytest.mark.parametrize("address, port", [(8, 1), (10, 3)])
def test_lcs_roster_port_resolves_primary_module_from_snapshot(configurator, monkeypatch, address, port):
    app, _states, controller, sender, _packets = configurator
    wait_for(app, lambda: bool(controller.modules))
    owner = get_ident()
    original = ComponentStateStore.get

    def checked_store():
        assert get_ident() != owner, "Roster module lookup must use its captured map on the GUI thread"
        return original()

    monkeypatch.setattr(ComponentStateStore, "get", checked_store)
    target = controller.modulesForAddress(address, "ACC")
    assert target == [
        {"deviceKey": "bpc2", "module": "BPC2", "tmccId": 8, "scope": "ACC", "port": port, "selectedId": address}
    ]
    assert controller.modulesForAddress(address, "SWITCH") == []
    assert controller.modulesForAddress(address, "invalid") == []
    sender.assert_not_called()


@pytest.mark.parametrize("edit_before_discovery", [False, True])
def test_late_initial_configuration_populates_only_untouched_options(configurator, edit_before_discovery):
    app, _states, controller, _sender, packets = configurator
    packets.clear()
    controller.selectConfiguredModule("bpc2", 60, "ACC")
    wait_for(app, lambda: not controller.modules)
    loaded = Mock()
    controller.initialConfigurationLoaded.connect(loaded)
    if edit_before_discovery:
        controller.setOptionChecked("restore", False)
    packet = Bpc2Req(60, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2, restore=True)
    packets.append(Bpc2Req(packet.as_bytes))
    controller.refreshModules()
    wait_for(app, lambda: "Restore last relay settings on power-up: On" in controller.currentConfiguration)
    assert controller.modeKey == "acc_8"
    restore = next(option for option in controller.options if option["key"] == "restore")
    assert restore["checked"] is not edit_before_discovery
    assert loaded.call_count == (0 if edit_before_discovery else 1)
    controller.refreshModules()
    app.processEvents()
    assert loaded.call_count == (0 if edit_before_discovery else 1), "Initial values must be accepted only once"
