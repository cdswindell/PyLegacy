"""Finite native Deck feedback through the controller's HID feature interface."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
import struct
import sys
import time

log = logging.getLogger(__name__)
VENDOR_ID = 0x28DE
PRODUCT_ID = 0x1205
REPORT_SIZE = 65
RAW_INFO_REQUEST = 0x80084803
FEATURE_REQUEST = 0xC0414806
PULSE_US = 2000
GAIN_DB = 6
CLICK_INTENSITY = 3
CLICK_GAIN_DB = 5
MAX_BURST_INTERVAL_US = 4000
MAX_BURST_COUNT = 5
MAX_BURST_US = 30000


def pulse_report(duration_us=PULSE_US, gain_db=GAIN_DB, *, interval_us=0, count=1) -> bytearray:
    """Build one finite impulse or diagnostic burst in Linux hid-steam's 0x8F format."""
    if (
        not 1 <= duration_us <= PULSE_US
        or not -24 <= gain_db <= GAIN_DB
        or not 0 <= interval_us <= MAX_BURST_INTERVAL_US
        or not 1 <= count <= MAX_BURST_COUNT
        or (duration_us + interval_us) * count > MAX_BURST_US
    ):
        raise ValueError("Native pulse duration, gain, or repetition is outside the supported range")
    report = bytearray(REPORT_SIZE)
    # Report ID 0, command 0x8F, eight payload bytes, both pads (2).
    # Firmware repeats the finite pattern; no controller settings are written.
    struct.pack_into("<BBBBHHHb", report, 0, 0, 0x8F, 8, 2, duration_us, interval_us, count, gain_db)
    return report


def effect_report(kind="click", intensity=CLICK_INTENSITY, selector=2, *, gain_db=0) -> bytearray:
    """Build a finite Deck tick/click with a signed, bounded amplitude gain."""
    commands = {"tick": 1, "click": 2}
    if (
        kind not in commands
        or intensity not in (1, 2, 3, 4)
        or selector not in (0, 1, 2)
        or not -24 <= gain_db <= CLICK_GAIN_DB
    ):
        raise ValueError("Unsupported native effect, intensity, selector, or gain")
    report = bytearray(REPORT_SIZE)
    # Deck captures and InputPlumber's 0xEA PadSide use a 13-byte payload and
    # sides 0=left, 1=right, 2=both. The legacy 0x8F side order is reversed.
    # Intensity selects a waveform; signed gain controls its amplitude. All tone,
    # duration, modulation, and script fields stay zero: only a finite built-in
    # tick/click can be requested. +5 matches Steam's keyboard custom gain limit.
    struct.pack_into("<BBBBBBb", report, 0, 0, 0xEA, 13, selector, commands[kind], intensity, gain_db)
    return report


def controller_paths(sys_root=Path("/sys/class/hidraw"), dev_root=Path("/dev")):
    """Select the real gamepad USB interface, excluding mouse/keyboard endpoints."""
    identity = f":{VENDOR_ID:08x}:{PRODUCT_ID:08x}"
    for entry in sorted(sys_root.glob("hidraw*")):
        device = entry / "device"
        try:
            records = (device / "uevent").read_text(encoding="ascii").lower().splitlines()
            if not any(line.startswith("hid_id=") and line.endswith(identity) for line in records):
                continue
            resolved = device.resolve()
            for ancestor in (resolved, *resolved.parents):
                interface = ancestor / "bInterfaceNumber"
                if interface.is_file():
                    if int(interface.read_text(encoding="ascii").strip(), 16) == 2:
                        yield dev_root / entry.name
                    break
        except (OSError, ValueError):
            continue


def feature_ioctl(fd, request, buffer):
    # Imported only when native output is used; other platforms can import this module.
    import fcntl

    return fcntl.ioctl(fd, request, buffer, True)


class DeckHaptics:
    """Own an output descriptor without grabbing input or reconfiguring the controller."""

    def __init__(self, *, paths=None, ioctl=None, clock=None):
        self._paths = paths or controller_paths
        self._ioctl = ioctl or feature_ioctl
        self._clock = clock or time.monotonic
        self._fd = None
        self._path = None
        self._failed = False
        self._next_scan = 0.0
        self._reported = False
        self._warnings = set()

    def _warn(self, key, message):
        if key not in self._warnings:
            self._warnings.add(key)
            log.debug("Native Deck haptics: %s", message)

    def _open(self):
        self._next_scan = self._clock() + 2
        for path in self._paths():
            try:
                self._fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
                self._path = path
                info = bytearray(8)
                self._ioctl(self._fd, RAW_INFO_REQUEST, info)
                _bus, vendor, product = struct.unpack("=IHH", info)
                if (vendor, product) != (VENDOR_ID, PRODUCT_ID):
                    raise OSError("The descriptor no longer belongs to the Deck controller")
                self._failed = False
                return True
            except OSError as exc:
                self._warn(str(path), f"{path}: {exc}")
                self._failed = True
                if not self.close():
                    return False
        self._warn("unavailable", "no writable gamepad HID interface; using SDL fallback")
        return False

    def probe(self) -> bool:
        """Validate a writable output endpoint without generating any feedback."""
        if self._failed:
            if self._clock() < self._next_scan or not self.close():
                return False
        if self._fd is None:
            if self._clock() < self._next_scan or not self._open():
                return False
        if not self._path.exists():
            self._failed = True
            self._next_scan = self._clock() + 2
            self.close()
            return False
        return True

    def _send(self, report) -> bool:
        if not self.probe():
            return False
        try:
            self._ioctl(self._fd, FEATURE_REQUEST, report)
        except OSError as exc:
            self._warn(str(self._path), f"{self._path}: {exc}; using SDL fallback")
            self._failed = True
            self._next_scan = self._clock() + 2
            self.close()
            return False
        return True

    def press(self, gain_db=CLICK_GAIN_DB, selector=2) -> bool:
        if not self._send(effect_report(gain_db=gain_db, selector=selector)):
            return False
        if not self._reported:
            log.debug("Native Deck click sent: path=%s intensity=%s gain_db=%s", self._path, CLICK_INTENSITY, gain_db)
            self._reported = True
        return True

    def pulse(self, duration_us=PULSE_US, gain_db=GAIN_DB) -> bool:
        """Retain the previous legacy impulse as an explicit diagnostic reference."""
        if not self._send(pulse_report(duration_us, gain_db)):
            return False
        return True

    def effect(self, kind="click", intensity=CLICK_INTENSITY, selector=2, *, gain_db=0) -> bool:
        """Play one diagnostic effect through the same validated output descriptor."""
        return self._send(effect_report(kind, intensity, selector, gain_db=gain_db))

    def burst(self, interval_us, count) -> bool:
        """Send one finite diagnostic pattern without changing the ordinary press."""
        return self._send(pulse_report(interval_us=interval_us, count=count))

    def close(self) -> bool:
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError as exc:
                self._failed = True
                log.debug("Native Deck haptic descriptor retained for cleanup retry: %s", exc)
                return False
            self._fd = None
            self._path = None
        self._failed = False
        return True


def compare_effects(output, *, sleep=time.sleep):
    """Retain the legacy baseline and valid zero-gain waveform comparisons."""
    print("Compare A through D with the keyboard click; keep fingers off both trackpads.", flush=True)
    profiles = (
        ("A: legacy pulse (2 ms, +6 dB)", None, None, None),
        ("B: tick, intensity 3, raw selector 2", "tick", 3, 2),
        ("C: click, intensity 3, raw selector 2", "click", 3, 2),
        ("D: click, intensity 4, raw selector 2", "click", 4, 2),
    )
    for label, kind, intensity, selector in profiles:
        print(label + " in two seconds.", flush=True)
        sleep(2)
        sent = output.pulse() if kind is None else output.effect(kind, intensity, selector)
        print("Report sent:", sent, flush=True)
        sleep(1)
    print("Done. Report the strongest letter and how it compares with the keyboard.", flush=True)
    print("A successful write alone does not confirm the physical effect.", flush=True)


def compare_clicks(output, *, sleep=time.sleep):
    """Isolate the new Click gain from both the legacy pulse and zero-gain Click."""
    print("Compare A, B, and C; hold the Deck normally with fingers off both trackpads.", flush=True)
    profiles = (
        ("A: previous legacy pulse (2 ms, +6 dB)", output.pulse),
        ("B: Click waveform 3, gain 0 dB", lambda: output.effect("click", CLICK_INTENSITY, 2)),
        ("C: new app Click waveform 3, gain +5 dB", output.press),
    )
    for label, play in profiles:
        print(label + " in two seconds.", flush=True)
        sleep(2)
        print("Report sent:", play(), flush=True)
        sleep(1)
    print("Done. Report whether C is clearly noticeable and how it compares with the keyboard.", flush=True)
    print("A successful write alone does not confirm the physical effect.", flush=True)


def compare_bursts(output, *, sleep=time.sleep):
    """Compare the legacy impulse with short firmware repeats at the same peak gain."""
    print("Compare A through D; hold the Deck normally with fingers off both trackpads.", flush=True)
    profiles = (
        ("A: legacy pulse (2 ms, +6 dB)", 0, 1),
        ("B: three 2 ms pulses, 2 ms gaps (at most 12 ms)", 2000, 3),
        ("C: five 2 ms pulses, 2 ms gaps (at most 20 ms)", 2000, 5),
        ("D: five 2 ms pulses, 4 ms gaps (at most 30 ms)", 4000, 5),
    )
    for label, interval_us, count in profiles:
        print(label + " in two seconds.", flush=True)
        sleep(2)
        sent = output.pulse() if count == 1 else output.burst(interval_us, count)
        print("Report sent:", sent, flush=True)
        sleep(1)
    print(
        "Done. Report the strongest letter. These are legacy +6 dB patterns; the app uses the +5 dB Click.", flush=True
    )
    print("A successful write alone does not confirm the physical effect.", flush=True)


def main(args=None):
    parser = argparse.ArgumentParser(description="Output-only native Steam Deck haptic comparison")
    comparison = parser.add_mutually_exclusive_group()
    comparison.add_argument(
        "--compare-effects", action="store_true", help="compare the current pulse with firmware clicks"
    )
    comparison.add_argument("--compare-bursts", action="store_true", help="compare finite pulse patterns up to 30 ms")
    comparison.add_argument("--compare-clicks", action="store_true", help="compare legacy, zero-gain, and +5 dB Clicks")
    options = parser.parse_args(args)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.platform != "linux":
        print("The native Deck probe requires Steam Deck Linux.", flush=True)
        return
    output = DeckHaptics()
    try:
        if options.compare_effects:
            compare_effects(output)
        elif options.compare_bursts:
            compare_bursts(output)
        elif options.compare_clicks:
            compare_clicks(output)
        else:
            for label, duration, gain in (("Native tap", 1200, 0), ("Stronger native tap", PULSE_US, GAIN_DB)):
                print(label + " in two seconds; keep your fingers off the trackpads.", flush=True)
                time.sleep(2)
                print("Report sent:", output.pulse(duration, gain), flush=True)
                time.sleep(1)
            print("Done. Compare the two native taps with the earlier rumble.", flush=True)
    finally:
        output.close()


if __name__ == "__main__":
    main()
