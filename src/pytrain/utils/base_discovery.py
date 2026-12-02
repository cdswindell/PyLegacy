"""Base3 UDP discovery using the Cab3 Wi-Fi discovery exchange."""

import ipaddress
import logging
import socket
import time

import psutil

from ..pdi.constants import PDI_EOP, PDI_SOP
from ..pdi.pdi_req import PdiReq

log = logging.getLogger(__name__)
DISCOVERY_PORT = 50002
DISCOVERY_TIMEOUT = 0.3
DISCOVERY_ATTEMPTS = 2


def discovery_request(address: str) -> bytes:
    """Encode a CAB3 discovery request as ASCII hexadecimal, including PDI stuffing."""
    body = bytes.fromhex("348118") + b"CAB3" + ipaddress.IPv4Address(address).packed
    # Use the common PDI codec so reserved address and checksum bytes are escaped correctly.
    # noinspection PyProtectedMember
    body, checksum = PdiReq._calculate_checksum(body)
    return (bytes([PDI_SOP]) + body + checksum + bytes([PDI_EOP])).hex().upper().encode("ascii")


def discovery_response(data: bytes, source: tuple[str, int]) -> str | None:
    """Accept only a checksummed Wi-Fi discovery response identifying a Base3."""
    try:
        packet = bytes.fromhex(data.decode("ascii"))
        if len(packet) < 21 or packet[0] != PDI_SOP or packet[-1] != PDI_EOP:
            return None
        # Decode with the same checksum and byte-stuffing rules as other PDI packets.
        # noinspection PyProtectedMember
        body, checksum = PdiReq._calculate_checksum(packet[1:-2], False)
        if packet[-2:] != checksum + bytes([PDI_EOP]):
            return None
        if len(body) < 18 or body[:7] != bytes.fromhex("368118") + b"BAS3" or body[11] != 0:
            return None
        address = ipaddress.IPv4Address(body[12:16])
        if address.is_unspecified or address.is_loopback or address.is_multicast or address.is_link_local:
            return None
        if source != (str(address), DISCOVERY_PORT):
            return None
        return str(address)
    except (UnicodeError, ValueError):
        return None


def discover_base(local_addresses: list[str] | None = None) -> str | None:
    """Try each local IPv4 interface before allowing the caller's legacy TCP scan."""
    try:
        interfaces = psutil.net_if_addrs()
    except OSError:
        log.debug("Unable to enumerate interfaces for UDP discovery", exc_info=True)
        return None
    networks = {}
    for addresses in interfaces.values():
        for interface in addresses:
            if interface.family != socket.AF_INET or not interface.netmask:
                continue
            if local_addresses is not None and interface.address not in local_addresses:
                continue
            try:
                address = ipaddress.IPv4Address(interface.address)
                if address.is_unspecified or address.is_loopback or address.is_link_local or address.is_multicast:
                    continue
                network = ipaddress.IPv4Network(f"{interface.address}/{interface.netmask}", strict=False)
                if network.prefixlen < 31:
                    networks[interface.address] = str(network.broadcast_address)
            except ValueError:
                continue
    for local_address, broadcast in networks.items():
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.bind((local_address, DISCOVERY_PORT))
                request = discovery_request(local_address)
                for _ in range(DISCOVERY_ATTEMPTS):
                    sock.sendto(request, (broadcast, DISCOVERY_PORT))
                    deadline = time.monotonic() + DISCOVERY_TIMEOUT
                    while (remaining := deadline - time.monotonic()) > 0:
                        sock.settimeout(remaining)
                        try:
                            data, source = sock.recvfrom(4096)
                        except socket.timeout:
                            break
                        address = discovery_response(data, source)
                        if address is not None:
                            log.info("Discovered Lionel Base3 at %s", address)
                            return address
        except OSError:
            log.debug("UDP Base3 discovery unavailable on %s", local_address, exc_info=True)
    return None
