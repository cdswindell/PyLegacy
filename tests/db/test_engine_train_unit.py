"""Select consist position and orientation from the engine's record layout."""

import pytest

from pytrain.db.comp_data import EngineData
from pytrain.db.engine_state import EngineState
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.multibyte.multibyte_constants import UnitAssignment


# Install a decoded record and its discovered D4 identity without transport or worker threads.
# noinspection PyProtectedMember
def engine_with_unit(unit: int, d4: bool) -> EngineState:
    memory = bytearray(b"\xff" * 0xC0)
    other_unit = unit ^ 0x04 if 0 <= unit <= 7 else int(UnitAssignment.HEAD_REVERSE)
    memory[0x1D] = other_unit if d4 else unit
    memory[0xB6] = unit if d4 else other_unit
    memory[0xB8:0xBC] = b"3233"
    state = EngineState(CommandScope.ENGINE)
    state._comp_data = EngineData(bytes(memory), tmcc_id=3233 if d4 else 37, d4=d4)
    state._is_d4 = d4
    state._d4_rec_no = 7 if d4 else None
    return state


@pytest.mark.parametrize("d4", [False, True], ids=["2d", "d4"])
@pytest.mark.parametrize("unit", list(UnitAssignment), ids=lambda unit: unit.name.lower())
def test_unit_reads_correct_layout_with_opposite_direction_in_other_field(d4: bool, unit: UnitAssignment):
    state = engine_with_unit(int(unit), d4)

    actual = state.train_unit

    assert actual is not None
    assert actual.is_forward is unit.is_forward
    assert actual.is_reverse is unit.is_reverse
    assert actual.position == unit.position
    assert actual is unit


@pytest.mark.parametrize("d4", [False, True], ids=["2d", "d4"])
@pytest.mark.parametrize("missing", [None, 0xFF], ids=["unknown", "unassigned"])
def test_missing_unit_does_not_fall_back_to_other_layout(d4, missing):
    state = engine_with_unit(0xFF, d4)
    data = state.comp_data
    assert data is not None
    if d4:
        data.train_unit_4d = missing
    else:
        data.train_unit = missing

    assert state.train_unit is None


def test_unit_is_unknown_without_component_data():
    assert EngineState(CommandScope.ENGINE).train_unit is None
