"""Exercise the captured Cab3 exchange without sending network traffic."""

import socket
from types import SimpleNamespace

import pytest

from pytrain.utils import base_discovery

REQUEST = b"D134811843414233C0A801656CDF"
RESPONSE = (
    b"D1368118424153333530454600C0A8017C0110535052554345574F4F44204C494E4553000000000000000000000000000000FF4E4FDF"
)
SOURCE = ("192.168.1.124", 50002)


def test_request_matches_captured_cab3_packet():
    assert base_discovery.discovery_request("192.168.1.101") == REQUEST


def test_response_decodes_captured_base3_packet():
    assert base_discovery.discovery_response(RESPONSE, SOURCE) == "192.168.1.124"


@pytest.mark.parametrize(
    "data, source",
    [
        (b"", SOURCE),
        (b"not hex", SOURCE),
        (b"\xff", SOURCE),
        (b"D136DF", SOURCE),
        (RESPONSE[:-4] + b"00DF", SOURCE),
        (REQUEST, SOURCE),
        (RESPONSE, ("192.168.1.125", 50002)),
        (RESPONSE, ("192.168.1.124", 50001)),
    ],
)
def test_response_rejects_malformed_or_unrelated_packets(data, source):
    assert base_discovery.discovery_response(data, source) is None


@pytest.mark.parametrize("address", ["192.168.1.209", "192.168.1.222", "192.168.1.223"])
def test_request_escapes_reserved_ip_bytes(address):
    packet = bytes.fromhex(base_discovery.discovery_request(address).decode("ascii"))
    octet = int(address.split(".")[-1])
    assert bytes([0xDE, octet]) in packet
    assert sum(packet[1:-1]) % 256 == 0


class DiscoverySocket:
    def __init__(self, replies=(), failure=None):
        self.replies = iter(replies)
        self.failure = failure
        self.options = []
        self.bound = None
        self.sent = []
        self.timeouts = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True
        return False

    # Match the socket API method name exactly in this test double.
    # noinspection SpellCheckingInspection
    def setsockopt(self, *option):
        self.options.append(option)

    def bind(self, address):
        self.bound = address
        if self.failure:
            raise self.failure

    def sendto(self, data, destination):
        self.sent.append((data, destination))

    # Match the socket API method name exactly in this test double.
    # noinspection SpellCheckingInspection
    def settimeout(self, timeout):
        self.timeouts.append(timeout)

    # Match the socket API method name exactly in this test double.
    # noinspection SpellCheckingInspection
    def recvfrom(self, size):
        assert size == 4096
        try:
            return next(self.replies)
        except StopIteration:
            raise socket.timeout from None


@pytest.fixture
def install_network(monkeypatch):
    def install(sockets, local_addresses=None, netmask="255.255.255.0"):
        addresses = local_addresses or ["192.168.1.101"]
        interfaces = {
            str(index): [SimpleNamespace(family=socket.AF_INET, address=address, netmask=netmask)]
            for index, address in enumerate(addresses)
        }
        monkeypatch.setattr(base_discovery.psutil, "net_if_addrs", lambda: interfaces)
        pending = iter(sockets)

        def create_socket(family, kind):
            assert (family, kind) == (socket.AF_INET, socket.SOCK_DGRAM)
            return next(pending)

        monkeypatch.setattr(base_discovery.socket, "socket", create_socket)

    return install


def test_udp_discovery_binds_before_broadcast_and_accepts_reply(install_network):
    sock = DiscoverySocket([(b"unrelated", SOURCE), (RESPONSE, SOURCE)])
    install_network([sock])
    assert base_discovery.discover_base(["192.168.1.101"]) == SOURCE[0]
    assert sock.options == [(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)]
    assert sock.bound == ("192.168.1.101", 50002)
    assert sock.sent == [(REQUEST, ("192.168.1.255", 50002))]
    assert all(0 < timeout <= base_discovery.DISCOVERY_TIMEOUT for timeout in sock.timeouts)
    assert sock.closed


def test_udp_discovery_uses_actual_subnet_mask(install_network):
    sock = DiscoverySocket([(RESPONSE, SOURCE)])
    install_network([sock], netmask="255.255.240.0")
    assert base_discovery.discover_base(["192.168.1.101"]) == SOURCE[0]
    assert sock.sent == [(REQUEST, ("192.168.15.255", 50002))]


def test_udp_discovery_retries_then_returns_none(install_network):
    sock = DiscoverySocket()
    install_network([sock])
    assert base_discovery.discover_base(["192.168.1.101"]) is None
    assert sock.sent == [(REQUEST, ("192.168.1.255", 50002))] * 2
    assert sock.closed


@pytest.mark.parametrize("failure", [OSError("Port in use"), None])
def test_udp_discovery_continues_on_next_interface(install_network, failure):
    first = DiscoverySocket(failure=failure)
    second = DiscoverySocket([(RESPONSE, SOURCE)])
    addresses = ["10.0.0.10", "192.168.1.101"]
    install_network([first, second], addresses)
    assert base_discovery.discover_base(addresses) == SOURCE[0]
    assert first.closed and second.closed
    assert second.bound == ("192.168.1.101", 50002)


def test_udp_discovery_bind_failure_allows_fallback(install_network):
    sock = DiscoverySocket(failure=OSError("Port in use"))
    install_network([sock])
    assert base_discovery.discover_base(["192.168.1.101"]) is None
    assert not sock.sent
    assert sock.closed


@pytest.mark.parametrize("exception", [KeyboardInterrupt, SystemExit])
def test_udp_discovery_propagates_cancellation(install_network, exception):
    sock = DiscoverySocket(failure=exception())
    install_network([sock])
    with pytest.raises(exception):
        base_discovery.discover_base(["192.168.1.101"])
    assert sock.closed


def test_udp_discovery_ignores_interfaces_without_broadcast(install_network):
    install_network([], netmask="255.255.255.255")
    assert base_discovery.discover_base(["192.168.1.101"]) is None


def test_udp_discovery_enumeration_failure_allows_fallback(monkeypatch):
    def unavailable():
        raise OSError("Cannot enumerate interfaces")

    monkeypatch.setattr(base_discovery.psutil, "net_if_addrs", unavailable)
    assert base_discovery.discover_base(["192.168.1.101"]) is None


@pytest.mark.parametrize("offset, replacement", [(2, 0x80), (3, 0x19), (7, ord("X")), (12, 1)])
def test_response_rejects_wrong_discovery_fields_with_valid_checksum(offset, replacement):
    packet = bytearray.fromhex(RESPONSE.decode("ascii"))
    packet[offset] = replacement
    packet[-2] = -sum(packet[1:-2]) & 0xFF
    data = packet.hex().upper().encode("ascii")
    assert base_discovery.discovery_response(data, SOURCE) is None


def test_udp_discovery_enumerates_interfaces_without_hostname_lookup(install_network):
    first = DiscoverySocket(failure=OSError("Port in use"))
    second = DiscoverySocket([(RESPONSE, SOURCE)])
    install_network([first, second], ["10.0.0.10", "192.168.1.101"])
    assert base_discovery.discover_base() == SOURCE[0]
    assert second.sent == [(REQUEST, ("192.168.1.255", 50002))]


@pytest.mark.parametrize("address", ["127.0.0.1", "169.254.1.2", "0.0.0.0", "224.0.0.1"])
def test_udp_discovery_skips_unusable_local_addresses(install_network, address):
    install_network([], [address])
    assert base_discovery.discover_base() is None
