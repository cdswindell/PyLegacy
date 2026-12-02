#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
import ipaddress
import logging
import os
import shutil
import socket
import subprocess
import sysconfig
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from multiprocessing import Pool, cpu_count
from pathlib import Path
from typing import List

from ..protocol.constants import DEFAULT_BASE_PORT
from .base_discovery import discover_base

log = logging.getLogger(__name__)


TEST_NET_IP = ("192.0.2.1", 80)  # RFC 5737 TEST-NET-1 (non-routable on the public Internet)


def _find_hostname_script() -> Path | None:
    script_path = shutil.which("hostname.sh")
    if script_path:
        script = Path(script_path)
        if script.is_file():
            return script

    scripts_dir = sysconfig.get_path("scripts")
    if scripts_dir:
        script = Path(scripts_dir) / "hostname.sh"
        if script.is_file():
            return script

    script = Path(__file__).resolve().parents[1] / "installation" / "hostname.sh"
    if script.is_file():
        return script
    return None


def wait_for_ipv4(timeout_s: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() <= deadline:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(TEST_NET_IP)
                ip = s.getsockname()[0]
            finally:
                s.close()

            # Exclude loopback, link-local, and "0.0.0.0"
            ip_obj = ipaddress.ip_address(ip)
            if not (ip_obj.is_loopback or ip_obj.is_link_local or ip == "0.0.0.0"):
                return True
        except OSError:
            pass

        if timeout_s > 1:
            log.debug("Waiting for IPv4 Network...")
        time.sleep(0.5)

    return False


def wait_for_network(timeout_s: float = 60.0) -> bool:
    """Polls IPv4 readiness within timeout; returns success or false"""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() <= deadline:
        if wait_for_ipv4(timeout_s=1.0):
            return True
        log.debug("Waiting for network...")
        time.sleep(0.5)
    return False


def get_ip_from_command():
    try:
        # The specific interface might vary (e.g., en0, en1, etc.)
        # en0 is often the default Ethernet or Wi-Fi interface
        command = "ipconfig getifaddr en0"
        result = subprocess.check_output(command, shell=True, stderr=subprocess.STDOUT)
        # Decode the bytes to a string and strip whitespace
        ip_address = result.decode("utf-8").strip()
        return ip_address
    except subprocess.CalledProcessError as e:
        raise e


def get_local_ipv4() -> str | None:
    """Find the IPv4 source address selected by the routing table."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(TEST_NET_IP)
            address = sock.getsockname()[0]
        ip = ipaddress.ip_address(address)
        if isinstance(ip, ipaddress.IPv4Address) and not (ip.is_loopback or ip.is_link_local or ip.is_unspecified):
            return address
    except (OSError, ValueError):
        pass
    return None


def get_ip_address(max_attempts: int = 32) -> List[str]:
    from .. import is_linux

    wait_for_network()

    # Prefer the native Linux command, then the Steam Deck helper script,
    # then a command-free socket fallback (e.g. BusyBox/Buildroot).
    if is_linux():
        try:
            result = subprocess.run(["hostname", "-I"], capture_output=True, text=True)
        except OSError:
            result = None
        if result is not None and result.returncode == 0:
            output = result.stdout.split()
            if output:
                return [output[0]]

        script_path = _find_hostname_script()
        if script_path is not None:
            try:
                result = subprocess.run(["/bin/bash", str(script_path), "-I"], capture_output=True, text=True)
            except OSError:
                result = None
            if result is not None and result.returncode == 0:
                output = result.stdout.split()
                if output:
                    return [output[0]]

        local_ip = get_local_ipv4()
        if local_ip is not None:
            return [local_ip]

    # Otherwise, use socket technique
    hostname = socket.gethostname()
    hostname = hostname if hostname.endswith(".local") else hostname + ".local"

    # Step 3: Get a list of IP addresses associated with the hostname
    ip_addresses = []
    attempts = 0
    while len(ip_addresses) == 0 and attempts <= max_attempts:
        try:
            ip_addresses = socket.gethostbyname_ex(hostname)[2]
        except socket.gaierror as ge:
            attempts += 1
            if attempts > max_attempts:
                raise ge
        except socket.herror as he:
            attempts += 1
            if attempts > max_attempts:
                raise he
        # try another approach
        if len(ip_addresses) == 0:
            try:
                ip_addresses = [get_ip_from_command()]
            except subprocess.CalledProcessError:
                pass

    filtered_ips = {ip for ip in ip_addresses if not ip.startswith("127.")}
    return list(filtered_ips)


def is_base_address(address, base3_port: int = DEFAULT_BASE_PORT) -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.15)
            s.connect((address, base3_port))
            return address
    except socket.error:
        return None


def find_base_address_multiprocessing() -> str | None:
    """Original process-based Base discovery, retained for comparison."""
    num_cpus = cpu_count() - 1
    possible_ips = list()
    local_ips = get_ip_address()
    for ip in local_ips:
        parts = ip.split(".")
        me = int(parts[-1])
        network = ".".join(parts[:-1]) + "."
        for i in range(1, 255):
            if i == me:
                continue
            possible_ips.append(network + str(i))
    with Pool(num_cpus) as p:
        for result in p.imap_unordered(is_base_address, possible_ips):
            if result is not None:
                p.terminate()
                return result
    return None


def find_base_address(max_workers: int | None = None) -> str | None:
    """Discover a Lionel Base using UDP, then bounded concurrent TCP probes.

    Threading avoids multiprocessing semaphore resources. On an early match,
    outstanding probes are cancelled where possible; in-flight socket probes
    finish within their existing 150 ms timeout.
    """
    if max_workers is None:
        configured_workers = os.getenv("PYTRAIN_DISCOVERY_WORKERS", "32")
        try:
            max_workers = int(configured_workers)
        except ValueError as exc:
            raise ValueError("PYTRAIN_DISCOVERY_WORKERS must be a positive integer") from exc
    if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
        raise ValueError("Discovery max_workers must be a positive integer")

    address = discover_base()
    if address is not None:
        return address

    local_ips = get_ip_address()
    possible_ips = []
    for ip in local_ips:
        parts = ip.split(".")
        me = int(parts[-1])
        network = ".".join(parts[:-1]) + "."
        possible_ips.extend(network + str(i) for i in range(1, 255) if i != me)

    if not possible_ips:
        return None

    executor = ThreadPoolExecutor(max_workers=min(max_workers, len(possible_ips)))
    futures = []
    try:
        futures = [executor.submit(is_base_address, ip) for ip in possible_ips]
        for future in as_completed(futures):
            result = future.result()
            if result is not None:
                return result
        return None
    finally:
        for future in futures:
            future.cancel()
        executor.shutdown(wait=False, cancel_futures=True)
