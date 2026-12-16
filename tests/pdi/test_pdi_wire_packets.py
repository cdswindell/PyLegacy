"""Independent complete PDI frames and receive-stream regression cases.

Fixtures are synthetic specification-derived packets, not hardware captures.
Expected wire bytes are literal and never built with production framing helpers.
"""

from collections import deque
from queue import Queue
from threading import Condition, Thread

import pytest

from src.pytrain.pdi.asc2_req import Asc2Req
from src.pytrain.pdi.bpc2_req import Bpc2Req
from src.pytrain.pdi.constants import Asc2Action, Bpc2Action, PdiCommand, Stm2Action, WiFiAction
from src.pytrain.pdi.pdi_listener import PdiDispatcher, PdiListener
from src.pytrain.pdi.pdi_req import PdiReq
from src.pytrain.pdi.stm2_req import Stm2Req
from src.pytrain.pdi.wifi_req import WiFiReq
from src.pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SwitchCommandEnum
from tests.test_base import wait_until

# ASC2 CONTROL2: SET=3D, ID=07, action=11, output values, valid mask.
# Checksums include all inserted DE bytes. If the initial checksum is reserved,
# insert DE and recalculate: D1 -> F3, DE -> 00, DF -> 01.
ASC2_WIRE_CASES: list[tuple[int, int, str]] = [
    (0x00, 0x00, "d1 3d 07 11 00 00 ab df"),
    (0xDE, 0xDE, "d1 3d 07 11 de de de de 33 df"),
    (0xD1, 0xDF, "d1 3d 07 11 de d1 de df 3f df"),
    (0xDE, 0xD1, "d1 3d 07 11 de de de d1 40 df"),
    (0xDF, 0xDE, "d1 3d 07 11 de df de de 32 df"),
    (0x00, 0xDA, "d1 3d 07 11 00 da de f3 df"),
    (0x00, 0xCD, "d1 3d 07 11 00 cd de 00 df"),
    (0x00, 0xCC, "d1 3d 07 11 00 cc de 01 df"),
    (0x1E, 0xDE, "d1 3d 07 11 1e de de de f3 df"),
    (0x11, 0xDE, "d1 3d 07 11 11 de de de 00 df"),
    (0x10, 0xDE, "d1 3d 07 11 10 de de de 01 df"),
]


@pytest.mark.parametrize("values,valid_bits,packet_hex", ASC2_WIRE_CASES)
def test_asc2_complete_packet_encoding_and_field_decoding(values, valid_bits, packet_hex):
    """Exercise the public factory, field decoding, and original-packet preservation."""
    packet = bytes.fromhex(packet_hex)
    outgoing = Asc2Req(7, PdiCommand.ASC2_SET, Asc2Action.CONTROL2, values=values, valids=valid_bits)
    assert outgoing.as_bytes == packet
    incoming = PdiReq.from_bytes(packet)
    assert isinstance(incoming, Asc2Req)
    assert incoming.pdi_command == PdiCommand.ASC2_SET
    assert incoming.tmcc_id == 7
    assert incoming.action == Asc2Action.CONTROL2
    assert incoming.values == values
    assert incoming.valids == valid_bits
    assert incoming.as_bytes == packet


@pytest.mark.parametrize("state,packet_hex", [(0, "d1 4e 09 10 00 99 df"), (1, "d1 4e 09 10 01 98 df")])
def test_stm2_complete_response_decodes_switch_state(state, packet_hex):
    """STM2 CONTROL1 responses identify the device and its switch position."""
    packet = bytes.fromhex(packet_hex)
    request = PdiReq.from_bytes(packet)
    assert isinstance(request, Stm2Req)
    assert request.pdi_command == PdiCommand.STM2_RX
    assert request.action == Stm2Action.CONTROL1
    assert request.tmcc_id == 9
    assert request.state == (TMCC1SwitchCommandEnum.OUT if state else TMCC1SwitchCommandEnum.THRU)
    assert request.as_bytes == packet


def test_bpc2_complete_packet_preserves_selected_off_outputs():
    """BPC2 CONTROL4 keeps an all-off output byte independent of selected ports."""
    packet = bytes.fromhex("d1 41 06 13 00 26 80 df")
    outgoing = Bpc2Req(6, PdiCommand.BPC2_SET, Bpc2Action.CONTROL4, values=0, valids=0x26)
    assert outgoing.as_bytes == packet
    request = PdiReq.from_bytes(packet)
    assert isinstance(request, Bpc2Req)
    assert request.tmcc_id == 6
    assert request.action == Bpc2Action.CONTROL4
    assert request.values == 0
    assert request.valids == 0x26
    assert request.as_bytes == packet


@pytest.mark.parametrize(
    "packet_hex,expected",
    [("d1 36 01 12 00 b7 df", "Broadcasts ENABLED: 0"), ("d1 36 01 12 01 b6 df", "Broadcasts DISABLED: 1")],
)
def test_wifi_complete_response_decodes_broadcast_flag(packet_hex, expected):
    """Wi-Fi responses use zero for enabled and one for disabled broadcasts."""
    packet = bytes.fromhex(packet_hex)
    request = PdiReq.from_bytes(packet)
    assert isinstance(request, WiFiReq)
    assert request.pdi_command == PdiCommand.WIFI_RX
    assert request.tmcc_id == 1
    assert request.action == WiFiAction.RESPBCASTS
    assert request.payload == expected
    assert request.as_bytes == packet


@pytest.mark.parametrize("packet_hex", [case[2] for case in ASC2_WIRE_CASES])
def test_complete_packet_rejects_corrupted_checksum(packet_hex):
    """A valid structure with a changed checksum must never decode successfully."""
    packet = bytearray.fromhex(packet_hex)
    packet[-2] ^= 0x80
    with pytest.raises(ValueError, match="BAD CHECKSUM"):
        PdiReq.from_bytes(bytes(packet))


class _ObservedInput(deque):
    """Count transport bytes consumed by the production receive loop."""

    def __init__(self):
        super().__init__()
        self.consumed = 0
        self.examined_count = 0

    def popleft(self):
        value = super().popleft()
        self.consumed += 1
        return value


class _ObservedCondition(Condition):
    """Mark processed fragments when the real worker waits for additional bytes."""

    def __init__(self, input_bytes: _ObservedInput):
        super().__init__()
        self.input_bytes = input_bytes

    def wait(self, timeout=None):
        self.input_bytes.examined_count = self.input_bytes.consumed
        return super().wait(timeout)


class _PacketSink:
    def __init__(self):
        self.packets = Queue()

    def offer(self, request):
        self.packets.put(request)

    def shutdown(self):
        pass


@pytest.fixture
def receive_stream(monkeypatch):
    """Run the production listener thread with a queue sink and no hardware reader."""
    assert not PdiListener.is_built()
    sink = _PacketSink()
    input_bytes = _ObservedInput()
    monkeypatch.setattr(PdiDispatcher, "build", lambda queue_size: sink)

    # Install an observable input queue before the real listener worker starts.
    def start(worker: PdiListener):
        # The queue is private; observation supplies a deterministic fragment barrier.
        # noinspection PyProtectedMember
        worker._deque = input_bytes
        # Observe the private condition without replacing the production receive logic.
        # noinspection PyProtectedMember
        worker._cv = _ObservedCondition(input_bytes)
        Thread.start(worker)

    # PyCharm does not resolve inherited Thread.start in this monkeypatch target.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(PdiListener, "start", start)
    listener = PdiListener.build(base3=None, build_base3_reader=False)
    try:
        yield listener, input_bytes, sink
    finally:
        listener.shutdown()
        listener.join(timeout=2)
        assert not listener.is_alive()
        assert not PdiListener.is_built()


STREAM_PACKETS = [bytes.fromhex(ASC2_WIRE_CASES[i][2]) for i in (1, 2, 5, 8)]
SENTINEL = bytes.fromhex("d1 36 01 12 01 b6 df")
GOOD = bytes.fromhex("d1 36 01 12 00 b7 df")


@pytest.mark.parametrize(
    "packet,split", [(packet, split) for packet in STREAM_PACKETS for split in range(1, len(packet))]
)
def test_listener_decodes_complete_packet_at_every_fragment_boundary(receive_stream, packet, split):
    """Splits include escape/data pairs, escaped checksums, and framing bytes."""
    listener, input_bytes, sink = receive_stream
    listener.offer(packet[:split])
    assert wait_until(lambda: input_bytes.examined_count == split, timeout=1), "First fragment was not processed"
    assert sink.packets.empty(), "Incomplete fragment was dispatched prematurely"
    listener.offer(packet[split:] + SENTINEL)
    request = sink.packets.get(timeout=1)
    assert request.as_bytes == packet
    assert isinstance(request, Asc2Req)
    assert request.tmcc_id == 7
    assert sink.packets.get(timeout=1).as_bytes == SENTINEL
    assert sink.packets.empty()


def test_listener_decodes_one_byte_chunks_and_preserves_packet_order(receive_stream):
    """Successive one-byte offers preserve all packets and their ordering."""
    listener, input_bytes, sink = receive_stream
    packets = STREAM_PACKETS + [GOOD, SENTINEL]
    offered = 0
    for packet in packets:
        for value in packet[:-1]:
            listener.offer(bytes([value]))
            offered += 1
            assert wait_until(lambda expected=offered: input_bytes.examined_count == expected, timeout=1)
            assert sink.packets.empty()
        listener.offer(packet[-1:])
        offered += 1
        assert sink.packets.get(timeout=1).as_bytes == packet
    assert sink.packets.empty()


def test_listener_decodes_concatenated_packets_in_order(receive_stream):
    """One transport read can contain multiple complete packets of different types."""
    listener, _, sink = receive_stream
    packets = STREAM_PACKETS + [GOOD, SENTINEL]
    listener.offer(b"".join(packets))
    assert [sink.packets.get(timeout=1).as_bytes for _ in packets] == packets
    assert sink.packets.empty()


@pytest.mark.parametrize(
    "prefix",
    [
        b"\x00\xff\x12",
        bytes.fromhex("d1 36 01 12 00 b6 df"),  # Incorrect checksum.
        bytes.fromhex("d1 f0 10 df"),  # Unsupported command, correct checksum.
        bytes.fromhex("d1 3d 07 11 de de de de 32 df"),  # Corrupt escaped payload checksum.
    ],
)
def test_listener_recovers_from_noise_or_rejected_frame(receive_stream, prefix):
    """Rejected input cannot prevent the next complete valid frames from arriving."""
    listener, _, sink = receive_stream
    listener.offer(prefix + GOOD + SENTINEL)
    assert sink.packets.get(timeout=1).as_bytes == GOOD
    assert sink.packets.get(timeout=1).as_bytes == SENTINEL
    assert sink.packets.empty()


@pytest.mark.parametrize("prefix", [bytes.fromhex("d1 3d 07 11"), bytes.fromhex("d1 3d 07 11 de de")])
def test_listener_recovers_next_valid_frame_after_unfinished_packet(receive_stream, prefix):
    """A fresh unescaped start should permit recovery after truncated input."""
    listener, _, sink = receive_stream
    listener.offer(prefix + GOOD + SENTINEL)
    recovered = []
    while True:
        packet = sink.packets.get(timeout=1).as_bytes
        recovered.append(packet)
        if packet == SENTINEL:
            break
    assert recovered == [GOOD, SENTINEL]
    assert sink.packets.empty()


def test_listener_recovers_after_dangling_escape_consumes_following_start(receive_stream):
    """A dangling escape makes the next start literal; recover at the following frame."""
    listener, _, sink = receive_stream
    listener.offer(bytes.fromhex("d1 3d 07 11 de") + GOOD + SENTINEL)
    assert sink.packets.get(timeout=1).as_bytes == SENTINEL
    assert sink.packets.empty()


@pytest.mark.parametrize("packet_hex", ["00 36 01 12 00 b7 df", "d1 36 01 12 00 b7 00"])
def test_complete_packet_rejects_missing_frame_delimiter(packet_hex):
    """Public packet decoding rejects a missing start or end delimiter."""
    with pytest.raises(ValueError, match="Invalid PDI Request"):
        PdiReq.from_bytes(bytes.fromhex(packet_hex))


@pytest.mark.parametrize("prefix", [bytes.fromhex("d1 3d 07 11"), bytes.fromhex("d1 3d 07 11 de de")])
@pytest.mark.parametrize("split", range(1, 11))
def test_listener_recovers_unescaped_start_across_fragment_boundaries(receive_stream, prefix, split):
    """Recovery respects literal escaped DE before a fresh start, even across reads."""
    listener, input_bytes, sink = receive_stream
    stream = prefix + GOOD + SENTINEL
    listener.offer(stream[:split])
    assert wait_until(lambda: input_bytes.examined_count == split, timeout=1)
    assert sink.packets.empty()
    listener.offer(stream[split:])
    assert sink.packets.get(timeout=1).as_bytes == GOOD
    assert sink.packets.get(timeout=1).as_bytes == SENTINEL
    assert sink.packets.empty()
