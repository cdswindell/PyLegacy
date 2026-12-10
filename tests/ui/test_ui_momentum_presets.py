"""Momentum presets belong to Base 3, independently of the current level."""

from dataclasses import replace
from threading import Event, get_ident
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from pytrain.db.comp_data import EngineData
from pytrain.db.component_state import ComponentStateDict
from pytrain.db.state_changes import StateChange
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import LEGACY_CONTROL_TYPE, TMCC_CONTROL_TYPE, CommandScope
from pytrain_ui.adapters.commands import PyTrainCabCommandAdapter
from pytrain_ui.adapters.state import PyTrainCabStateAdapter
from pytrain_ui.qt.cab_commands import CabIntent, CommandCanceled
from tests.ui.test_qt_cab_selection import selected_cab as selected_cab
from tests.ui.test_qt_cab_snapshot import captured_cab as captured_cab
from tests.ui.test_qt_info_snapshot import wait_for
from tests.ui.test_qt_record_transactions import records as records


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("level", range(8))
def test_editor_preserves_saved_medium_for_low_high_and_applies_one_memory_write(records, scope, legacy, level: int):
    _app, states = records
    states.setdefault(scope, ComponentStateDict(scope))
    state = states[scope][31]
    state.initialize(scope, 31)
    state.comp_data.control_type = LEGACY_CONTROL_TYPE if legacy else TMCC_CONTROL_TYPE
    state.comp_data.momentum_tmcc = 0
    state.comp_data.momentum_setting_tmcc = 4
    sent = []
    adapter = PyTrainCabCommandAdapter(Mock(spec=PyTrainCabStateAdapter, state=state), request_sender=sent.append)

    adapter.set_momentum_preset(level)

    if legacy:
        raw = bytes([(0, 18, 36, 54, 73, 91, 109, 127)[level]])
        assert len(sent) == 2
        assert isinstance(sent[0], BaseReq)
        assert sent[0].tmcc_id == 31 and sent[0].scope == scope
        assert sent[0].start == (0x18 if level in {0, 4, 7} else 0x17)
        assert sent[0].data_bytes == (raw if level in {0, 4, 7} else raw * 2)
        assert sent[0].data_length == len(sent[0].data_bytes)
        assert sent[1].tmcc_id == 31 and sent[1].scope == scope
        assert sent[1].start == 0 and not sent[1].data_bytes
    else:
        assert len(sent) == 1 and isinstance(sent[0], CommandReq)
        assert sent[0].scope == scope and sent[0].address == 31
    # Only confirmed Base feedback changes the authoritative record.
    assert state.comp_data.momentum_tmcc == 0 and state.comp_data.momentum_setting_tmcc == 4


def test_momentum_editor_reads_confirmed_setting_instead_of_current_momentum(selected_cab):
    cab, adapters, _commands, app = selected_cab
    for current, preset, expected in ((0, 6, 6), (7, 2, 2), (3, None, 3), (5, 0, 3), (2, 7, 3)):
        adapters[-1].listener(replace(adapters[-1].snapshot, momentum=current, momentum_setting=preset))
        app.processEvents()
        assert cab.mediumMomentum() == expected
        assert cab.momentum == current


def test_momentum_preset_capture_and_packet_preparation_stay_off_gui(captured_cab, monkeypatch):
    app, states, cab, _sender = captured_cab
    state = states[CommandScope.ENGINE][8]
    state.comp_data.control_type = LEGACY_CONTROL_TYPE
    state.comp_data.momentum_tmcc = 0
    state.comp_data.momentum_setting_tmcc = 5
    cab.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    wait_for(app, lambda: cab.mediumMomentum() == 5)
    sent, threads = [], []
    done = Event()
    generate = EngineData.set_momentum

    def prepare(*args, **kwargs):
        threads.append(get_ident())
        return generate(*args, **kwargs)

    def deliver(request, **_kwargs):
        sent.append(request)
        threads.append(get_ident())
        if len(sent) == 2:
            done.set()

    monkeypatch.setattr(EngineData, "set_momentum", prepare)
    monkeypatch.setattr(CommandReq, "send", deliver)
    monkeypatch.setattr(PdiReq, "send", deliver)
    cab.setMomentumPreset(2)
    wait_for(app, done.is_set)
    assert sent[0].start == 0x17 and sent[0].data_bytes == b"\x24\x24"
    assert len(sent) == 2
    assert threads and all(thread != get_ident() for thread in threads)
    assert cab.mediumMomentum() == 5  # Await the Base response rather than persisting an optimistic preset.
    state.comp_data.momentum_tmcc = 2
    state.comp_data.momentum_setting_tmcc = 2
    cab.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    wait_for(app, lambda: cab.mediumMomentum() == 2)
    assert cab.momentum == 2


@pytest.mark.parametrize("cancel_after", [0, 1])
def test_halt_fence_prevents_late_preset_write_or_refresh(records, monkeypatch, cancel_after):
    _app, states = records
    state = states[CommandScope.ENGINE][8]
    state.comp_data.control_type = LEGACY_CONTROL_TYPE
    sent = []

    def deliver(request, **_kwargs):
        sent.append(request)

    monkeypatch.setattr(CommandReq, "send", deliver)
    monkeypatch.setattr(PdiReq, "send", deliver)
    intent = CabIntent(CommandScope.ENGINE, 8, state, "set_momentum_preset", (6,))
    with pytest.raises(CommandCanceled):
        intent.send_if_current(lambda: len(sent) < cancel_after)
    assert len(sent) == cancel_after
    if cancel_after:
        assert sent[0].start == 0x17 and sent[0].data_bytes == b"\x6d\x6d"


def test_applying_medium_copies_exact_base_byte_without_requantizing(records):
    _app, states = records
    state = states[CommandScope.ENGINE][8]
    state.comp_data.control_type = LEGACY_CONTROL_TYPE
    state.comp_data.momentum = 0
    state.comp_data.momentum_setting = 0x63
    sent = []
    adapter = PyTrainCabCommandAdapter(Mock(spec=PyTrainCabStateAdapter, state=state), request_sender=sent.append)
    adapter.set_momentum_preset(5)
    assert len(sent) == 2
    assert sent[0].start == 0x18 and sent[0].data_bytes == b"\x63"
    assert state.comp_data.momentum_setting == 0x63
