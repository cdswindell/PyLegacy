"""Native Deck output validates endpoints and stays finite through device failures."""

import errno
import os
import struct
from unittest.mock import Mock

import pytest

from pytrain_ui.qt import deck_haptics


def test_native_pulse_is_one_finite_impulse_on_both_pads_without_settings_commands():
    report = deck_haptics.pulse_report()
    assert len(report) == 65
    assert report[:11] == bytes.fromhex("00 8f 08 02 d0 07 00 00 01 00 06")
    assert not any(report[11:])
    assert deck_haptics.pulse_report(1200, -24)[4:11] == bytes.fromhex("b0 04 00 00 01 00 e8")


@pytest.mark.parametrize(("duration", "gain"), [(0, 0), (2001, 0), (1200, -25), (1200, 7)])
def test_native_pulse_rejects_requests_outside_the_app_pulse_budget(duration, gain):
    with pytest.raises(ValueError, match="outside the supported range"):
        deck_haptics.pulse_report(duration, gain)


def test_discovery_selects_only_the_deck_gamepad_usb_interface(tmp_path):
    sys_root = tmp_path / "sys"
    dev_root = tmp_path / "dev"
    sys_root.mkdir()
    for index, interface, identity in (
        (0, "00", "0003:000028DE:00001205"),
        (1, "01", "0003:000028DE:00001205"),
        (2, "02", "0003:000028DE:00001205"),
        (3, "02", "0003:00001234:00001205"),
        (4, "invalid", "0003:000028DE:00001205"),
        (5, None, "0003:000028DE:00001205"),
    ):
        parent = tmp_path / f"usb-interface-{index}"
        device = parent / "hid-device"
        device.mkdir(parents=True)
        (device / "uevent").write_text(f"HID_ID={identity}\n", encoding="ascii")
        if interface is not None:
            (parent / "bInterfaceNumber").write_text(interface, encoding="ascii")
        entry = sys_root / f"hidraw{index}"
        entry.mkdir()
        (entry / "device").symlink_to(device, target_is_directory=True)
    assert list(deck_haptics.controller_paths(sys_root, dev_root)) == [dev_root / "hidraw2"]


@pytest.fixture
def native_device(tmp_path):
    path = tmp_path / "controller"
    path.touch()
    requests = []
    descriptors = []

    def ioctl(fd, request, buffer):
        requests.append(request)
        descriptors.append(fd)
        if request == deck_haptics.RAW_INFO_REQUEST:
            buffer[:] = struct.pack("=IHH", 3, deck_haptics.VENDOR_ID, deck_haptics.PRODUCT_ID)
        return len(buffer)

    return path, Mock(side_effect=ioctl), requests, descriptors


def assert_closed(fd):
    with pytest.raises(OSError) as failure:
        os.fstat(fd)
    assert failure.value.errno == errno.EBADF


def test_native_output_reuses_the_validated_descriptor_and_closes_it(native_device):
    path, ioctl, requests, descriptors = native_device
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    try:
        assert output.press()
        assert output.press()
        assert requests == [deck_haptics.RAW_INFO_REQUEST, deck_haptics.FEATURE_REQUEST, deck_haptics.FEATURE_REQUEST]
        assert len(set(descriptors)) == 1
        for call in ioctl.call_args_list[1:]:
            assert bytes(call.args[2]) == deck_haptics.pulse_report()
    finally:
        assert output.close()
    assert_closed(descriptors[0])
    assert output.close()


def test_changed_device_identity_is_rejected_before_any_output(native_device):
    path, _ioctl, requests, descriptors = native_device

    def wrong_device(fd, request, buffer):
        requests.append(request)
        descriptors.append(fd)
        buffer[:] = struct.pack("=IHH", 3, 0x1234, 0x5678)

    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=wrong_device)
    assert not output.press()
    assert requests == [deck_haptics.RAW_INFO_REQUEST]
    assert_closed(descriptors[0])
    assert output.close()


def test_unavailable_endpoint_defers_rescanning_without_changing_permissions(tmp_path):
    now = [10.0]
    paths = Mock(return_value=[tmp_path / "missing-controller"])
    ioctl = Mock()
    output = deck_haptics.DeckHaptics(paths=paths, ioctl=ioctl, clock=lambda: now[0])
    assert not output.press()
    assert not output.press()
    paths.assert_called_once_with()
    ioctl.assert_not_called()
    now[0] += 2
    assert not output.press()
    assert paths.call_count == 2
    assert output.close()


def test_disconnect_closes_the_descriptor_and_revalidates_after_retry(native_device):
    path, ioctl, requests, descriptors = native_device
    now = [10.0]
    successful_ioctl = ioctl.side_effect

    def disconnected(fd, request, buffer):
        if request == deck_haptics.FEATURE_REQUEST:
            raise OSError(errno.ENODEV, "Controller disconnected")
        return successful_ioctl(fd, request, buffer)

    ioctl.side_effect = disconnected
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl, clock=lambda: now[0])
    assert not output.press()
    assert_closed(descriptors[0])
    calls = ioctl.call_count
    assert not output.press()
    assert ioctl.call_count == calls
    now[0] += 2
    ioctl.side_effect = successful_ioctl
    try:
        assert output.press()
        assert requests == [deck_haptics.RAW_INFO_REQUEST, deck_haptics.RAW_INFO_REQUEST, deck_haptics.FEATURE_REQUEST]
    finally:
        assert output.close()
    assert_closed(descriptors[-1])


def test_failed_close_retains_the_descriptor_for_explicit_retry(monkeypatch, native_device):
    path, ioctl, _requests, descriptors = native_device
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    assert output.press()
    original_close = os.close
    close = Mock(side_effect=[OSError("Busy descriptor"), None])
    try:
        with monkeypatch.context() as patch:
            patch.setattr(deck_haptics.os, "close", close)
            assert not output.close()
        assert output.close()
        close.assert_called_once_with(descriptors[0])
        assert_closed(descriptors[0])
    finally:
        # Release the real descriptor if an earlier assertion interrupted cleanup.
        try:
            original_close(descriptors[0])
        except OSError as exc:
            assert exc.errno == errno.EBADF
