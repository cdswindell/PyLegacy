"""Independent Lionel specification vectors; known defects await operator review.

Do not replace literal expected bytes with values computed from PyTrain enums.
All requests are constructed in memory; no transport is created or called.
"""

import pytest

from src.pytrain.pdi.amc2_req import Amc2Req
from src.pytrain.pdi.asc2_req import Asc2Req
from src.pytrain.pdi.bpc2_req import Bpc2Req
from src.pytrain.pdi.constants import Asc2Action, Bpc2Action, PdiCommand
from src.pytrain.pdi.irda_req import IrdaReq
from src.pytrain.pdi.lcs_req import Ser2Req
from src.pytrain.pdi.pdi_req import PdiReq
from src.pytrain.pdi.stm2_req import Stm2Req
from src.pytrain.pdi.wifi_req import WiFiReq


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (Bpc2Action.CONTROL2, "d1410611002682df"),
        (Bpc2Action.CONTROL4, "d1410613002680df"),
    ],
)
def test_bpc2_valid_mask_is_independent_of_output_values(action, expected):
    """BPC2 specification pp. 10/12: values zero must retain the selected valid bits."""
    request = Bpc2Req(6, PdiCommand.BPC2_SET, action, values=0, valids=0x26)
    assert request.as_bytes == bytes.fromhex(expected)


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (Asc2Action.CONTROL3, "d13d07120101a8df"),
        (Asc2Action.CONTROL4, "d13d07140101a6df"),
    ],
)
def test_asc2_one_hundredth_second_is_not_default_duration(action, expected):
    """ASC2 specification pp. 11/12: time one denotes 0.01 seconds, not default."""
    request = Asc2Req(7, PdiCommand.ASC2_SET, action, values=1, sub_id=1, time=0.01)
    assert request.as_bytes == bytes.fromhex(expected)


@pytest.mark.parametrize(
    ("action", "seconds", "expected"),
    [
        (Asc2Action.CONTROL3, 0, "d13d07120100a9df"),
        (Asc2Action.CONTROL3, 0.02, "d13d07120102a7df"),
        (Asc2Action.CONTROL3, 1.0, "d13d07120100a9df"),
        (Asc2Action.CONTROL4, 0, "d13d07140100a7df"),
        (Asc2Action.CONTROL4, 0.02, "d13d07140102a5df"),
        (Asc2Action.CONTROL4, 1.0, "d13d07140100a7df"),
    ],
)
def test_asc2_default_and_adjacent_timing_boundaries(action, seconds, expected):
    """Literal boundary fixtures isolate the one-hundredth defect from valid timings."""
    request = Asc2Req(7, PdiCommand.ASC2_SET, action, values=1, sub_id=1, time=seconds)
    assert request.as_bytes == bytes.fromhex(expected)


@pytest.mark.parametrize(
    ("packet", "expected"),
    [("d136011200b7df", "ENABLED"), ("d136011201b6df", "DISABLED")],
)
def test_wifi_response_broadcast_flag_uses_documented_polarity(packet, expected):
    """Wi-Fi specification p. 10: zero enables broadcasts; one disables them."""
    payload = WiFiReq(bytes.fromhex(packet)).payload
    assert isinstance(payload, str)
    assert payload == f"Broadcasts {expected}: {0 if expected == 'ENABLED' else 1}"


def test_adjacent_pdi_stuff_bytes_are_each_unescaped_once():
    """PDI reference p. 3: each DE escape applies to exactly the following byte."""
    # This pure framing helper is the unit under audit; no public API returns its logical body.
    # noinspection PyProtectedMember
    logical, checksum = PdiReq._calculate_checksum(bytes.fromhex("360112dededede"), False)
    assert logical == bytes.fromhex("360112dede")
    assert checksum == bytes.fromhex("3f")


@pytest.mark.parametrize(
    ("factory", "expected"),
    [
        (IrdaReq, "d1300103ccdf"),
        (WiFiReq, "d1340103c8df"),
        (Ser2Req, "d1380103c4df"),
        (Asc2Req, "d13c0103c0df"),
        (Bpc2Req, "d1400103bcdf"),
        (Amc2Req, "d1440103b8df"),
        (Stm2Req, "d14c0103b0df"),
    ],
)
def test_documented_module_config_get_frames(factory, expected):
    """Module action tables and PDI framing: GET, ID one, CONFIG action three."""
    assert factory(1).as_bytes == bytes.fromhex(expected)


@pytest.mark.parametrize(("field", "expected"), [("valid1", 0x0281), ("valid2", 0x0804), ("runtime", 0x1234)])
def test_sensortrack_data_prefix_retains_two_byte_fields(field, expected):
    """SensorTrack p. 10: decode prefix fields without assuming a later record shape."""
    request = IrdaReq(bytes.fromhex("d13202108102040800020000000000003412e5df"))
    if field == "runtime":
        # There is no public runtime accessor; inspect the storage decoded by this unit.
        # noinspection PyProtectedMember
        actual = request._runtime
    else:
        actual = getattr(request, field)
    assert actual == expected


@pytest.mark.parametrize(
    ("original", "encoded", "checksum"),
    [
        ("de de", "de de de de", "88"),
        ("d1 df", "de d1 de df", "94"),
        ("de de de", "de de de de de de", "cc"),
        ("de d1 de df", "de de de d1 de de de df", "1c"),
    ],
)
def test_pdi_reserved_bytes_round_trip(original, encoded, checksum):
    """PDI reference p. 3: literal reserved bytes survive adjacent escape pairs."""
    data = bytes.fromhex(original)
    # These pure framing helpers isolate stuffing from module-specific payload parsing.
    # noinspection PyProtectedMember
    wire, sent_checksum = PdiReq._calculate_checksum(data, add_stf=True)
    assert wire == bytes.fromhex(encoded)
    assert sent_checksum == bytes.fromhex(checksum)
    # noinspection PyProtectedMember
    decoded, received_checksum = PdiReq._calculate_checksum(wire, add_stf=False)
    assert decoded == data
    assert received_checksum == bytes.fromhex(checksum)
