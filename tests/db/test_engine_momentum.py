"""Base 3 momentum writes preserve the adjustable Medium preset."""

import pytest

from src.pytrain.db.comp_data import CompData, EngineData, TrainData
from src.pytrain.db.engine_state import EngineState, TrainState
from src.pytrain.pdi.base_req import BaseReq
from src.pytrain.pdi.constants import D4Action, PdiCommand
from src.pytrain.pdi.d4_req import D4Req
from src.pytrain.pdi.pdi_req import PdiReq
from src.pytrain.protocol.constants import CommandScope


@pytest.mark.parametrize("scope,data_type", [(CommandScope.ENGINE, EngineData), (CommandScope.TRAIN, TrainData)])
@pytest.mark.parametrize("level,raw", list(enumerate((0, 18, 36, 54, 73, 91, 109, 127))))
@pytest.mark.parametrize("address", [31, 431])
def test_momentum_editor_encodes_one_write_for_both_record_formats(scope, data_type, level: int, raw: int, address):
    data = data_type(bytes(PdiReq.scope_record_length(scope)), tmcc_id=address)
    data.momentum = 0
    data.momentum_setting = 0x63

    request = data.set_momentum(level, record_no=17)

    assert request.start == (0x18 if level in {0, 7} else 0x17)
    assert request.data_length == (1 if level in {0, 7} else 2)
    assert request.data_bytes == bytes([raw]) * request.data_length
    assert request.scope == scope
    if address == 31:
        assert isinstance(request, BaseReq) and request.tmcc_id == address
        assert request.pdi_command == PdiCommand.BASE_MEMORY
    else:
        assert isinstance(request, D4Req) and request.record_no == 17
        assert request.action == D4Action.UPDATE
        assert request.pdi_command == (PdiCommand.D4_ENGINE if scope == CommandScope.ENGINE else PdiCommand.D4_TRAIN)
    assert data.momentum == 0 and data.momentum_setting == 0x63
    data.momentum_tmcc = level
    data.momentum_setting_tmcc = level
    assert data.momentum == data.momentum_setting == raw
    assert data.momentum_tmcc == data.momentum_setting_tmcc == level


@pytest.mark.parametrize("data_type", [EngineData, TrainData])
@pytest.mark.parametrize("raw", [0, 5, 63, 99, 127])
def test_medium_application_copies_exact_saved_byte(data_type, raw):
    data = data_type(None, tmcc_id=31)
    data.momentum = 0
    data.momentum_setting = raw
    request = data.set_momentum()
    assert isinstance(request, BaseReq)
    assert request.start == 0x18 and request.data_length == 1
    assert request.data_bytes == bytes([raw])
    assert data.momentum == 0 and data.momentum_setting == raw


@pytest.mark.parametrize("value", [-1, 8, 2.5, "3", True])
def test_invalid_momentum_does_not_change_the_record(value):
    data = EngineData(None, tmcc_id=31)
    data.momentum = 0
    data.momentum_setting = 0x63
    with pytest.raises(ValueError, match="integer from 0 to 7"):
        # Invalid runtime input deliberately exercises the public type/range guard.
        # noinspection PyTypeChecker
        data.set_momentum(value)
    assert data.momentum == 0 and data.momentum_setting == 0x63


@pytest.mark.parametrize("raw", [None, 255])
def test_medium_application_requires_a_reported_preset(raw):
    data = EngineData(None, tmcc_id=31)
    data.momentum_setting = raw
    with pytest.raises(ValueError, match="has not been reported"):
        data.set_momentum()


@pytest.mark.parametrize("state_type", [EngineState, TrainState])
@pytest.mark.parametrize("address", [31, 431])
def test_engine_state_delegates_with_its_own_record_number(monkeypatch, state_type, address):
    state = state_type()
    state.initialize(state.scope, address)
    # A discovered D4 record owns this internal identifier; no hardware query is needed here.
    monkeypatch.setitem(vars(state), "_d4_rec_no", 17)
    request = state.set_momentum(4)
    assert request.start == 0x17 and request.data_bytes == b"\x49\x49"
    assert request.scope == state.scope
    if address > 99:
        assert isinstance(request, D4Req) and request.record_no == 17
    else:
        assert isinstance(request, BaseReq) and request.tmcc_id == address


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
def test_explicit_raw_transform_bypasses_command_level_conversion(scope):
    request = CompData.generate_update_req(
        "momentum_setting", 0x63, scope=scope, address=31, transform=lambda value: value
    )
    assert isinstance(request, BaseReq)
    assert request.start == 0x17 and request.data_bytes == b"\x63"
