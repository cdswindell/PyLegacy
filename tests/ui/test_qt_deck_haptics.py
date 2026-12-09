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


def test_native_capability_probe_validates_identity_without_an_output_report(native_device):
    path, ioctl, requests, descriptors = native_device
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    try:
        assert output.probe()
        assert output.probe()
        assert requests == [deck_haptics.RAW_INFO_REQUEST]
        path.unlink()
        assert not output.probe()
        assert_closed(descriptors[0])
    finally:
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


@pytest.mark.parametrize(
    ("kind", "command", "intensity", "selector"),
    [
        ("tick", 1, 3, 2),
        ("click", 2, 3, 2),
        ("click", 2, 4, 2),
        ("tick", 1, 3, 3),
        ("click", 2, 3, 3),
        ("click", 2, 4, 3),
    ],
)
def test_firmware_effect_reports_use_explicit_intensity_and_no_continuous_parameters(
    kind, command, intensity, selector
):
    report = deck_haptics.effect_report(kind, intensity, selector)
    assert len(report) == 65
    assert report[:7] == bytes((0, 0xEA, 13, selector, command, intensity, 0))
    assert not any(report[7:]), "Tone, duration, modulation, and script fields must stay zero"


@pytest.mark.parametrize(
    ("kind", "intensity", "selector"),
    [
        ("tone", 3, 2),
        ("script", 3, 2),
        ("click", 0, 2),
        ("click", 5, 2),
        ("click", 3, 0),
    ],
)
def test_firmware_comparison_rejects_continuous_effects_and_unknown_levels(kind, intensity, selector):
    with pytest.raises(ValueError, match="Unsupported native comparison"):
        deck_haptics.effect_report(kind, intensity, selector)


def test_comparison_effect_reuses_identity_validation_without_changing_the_app_pulse(native_device):
    path, ioctl, requests, descriptors = native_device
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    try:
        assert output.effect("click", 3, 2)
        assert output.press()
        assert requests == [deck_haptics.RAW_INFO_REQUEST, deck_haptics.FEATURE_REQUEST, deck_haptics.FEATURE_REQUEST]
        assert bytes(ioctl.call_args_list[1].args[2]) == deck_haptics.effect_report("click", 3, 2)
        assert bytes(ioctl.call_args_list[2].args[2]) == deck_haptics.pulse_report()
    finally:
        assert output.close()
    assert_closed(descriptors[0])


def test_firmware_effect_failure_closes_the_descriptor_and_returns_without_repeating(native_device):
    path, ioctl, _requests, descriptors = native_device
    validated = ioctl.side_effect

    def unavailable(fd, request, buffer):
        if request == deck_haptics.FEATURE_REQUEST:
            raise OSError(errno.ENODEV, "Controller disconnected")
        return validated(fd, request, buffer)

    ioctl.side_effect = unavailable
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    assert not output.effect("click", 4, 2)
    assert_closed(descriptors[0])
    calls = ioctl.call_count
    assert not output.effect("click", 4, 2)
    assert ioctl.call_count == calls
    assert output.close()


def test_effect_comparison_labels_each_finite_sample_and_preserves_the_current_baseline(capsys):
    output = Mock(press=Mock(return_value=True), effect=Mock(return_value=True))
    sleep = Mock()
    deck_haptics.compare_effects(output, sleep=sleep)
    output.press.assert_called_once_with()
    assert [call.args for call in output.effect.call_args_list] == [
        ("tick", 3, 2),
        ("click", 3, 2),
        ("click", 4, 2),
        ("tick", 3, 3),
        ("click", 3, 3),
        ("click", 4, 3),
    ]
    assert [call.args for call in sleep.call_args_list] == [(2,), (1,)] * 7
    text = capsys.readouterr().out
    for letter in ("A", "B", "C", "D", "E", "F", "G"):
        assert f"{letter}:" in text
    assert "keyboard" in text
    assert "fingers off both trackpads" in text
    assert "does not confirm the physical effect" in text


@pytest.mark.parametrize(
    ("interval_us", "count", "expected"),
    [
        (2000, 3, "00 8f 08 02 d0 07 d0 07 03 00 06"),
        (2000, 5, "00 8f 08 02 d0 07 d0 07 05 00 06"),
        (4000, 5, "00 8f 08 02 d0 07 a0 0f 05 00 06"),
    ],
)
def test_burst_reports_encode_finite_firmware_repeats_with_the_original_peak_gain(interval_us, count, expected):
    report = deck_haptics.pulse_report(interval_us=interval_us, count=count)
    assert len(report) == 65
    assert report[:11] == bytes.fromhex(expected)
    assert not any(report[11:])
    # The format string names the protocol's binary fields rather than words.
    # noinspection SpellCheckingInspection
    _report_id, _command, _length, _pad, duration, interval, repeats, gain = struct.unpack_from("<BBBBHHHb", report)
    assert (duration + interval) * repeats <= 30000, "Include the final rest in the conservative time budget"
    assert gain == 6


@pytest.mark.parametrize(
    ("interval_us", "count"),
    [(-1, 1), (4001, 1), (65535, 1), (0, 0), (0, -1), (0, 6), (0, 65535)],
)
def test_burst_reports_reject_unbounded_or_oversized_repetition(interval_us, count):
    with pytest.raises(ValueError, match="outside the supported range"):
        deck_haptics.pulse_report(interval_us=interval_us, count=count)


def test_burst_is_one_validated_output_report_and_does_not_change_the_next_ordinary_press(native_device):
    path, ioctl, requests, descriptors = native_device
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    try:
        assert output.burst(4000, 5)
        assert requests == [deck_haptics.RAW_INFO_REQUEST, deck_haptics.FEATURE_REQUEST]
        assert bytes(ioctl.call_args_list[1].args[2]) == deck_haptics.pulse_report(interval_us=4000, count=5)
        assert output.press()
        assert bytes(ioctl.call_args_list[2].args[2]) == bytes.fromhex("00 8f 08 02 d0 07 00 00 01 00 06") + bytes(54)
    finally:
        assert output.close()
    assert_closed(descriptors[0])


def test_burst_comparison_announces_four_finite_samples_without_extra_baseline_or_effects(capsys):
    output = Mock(press=Mock(return_value=True), burst=Mock(return_value=True))
    sleep = Mock()
    deck_haptics.compare_bursts(output, sleep=sleep)
    output.press.assert_called_once_with()
    assert [call.args for call in output.burst.call_args_list] == [(2000, 3), (2000, 5), (4000, 5)]
    output.effect.assert_not_called()
    assert [call.args for call in sleep.call_args_list] == [(2,), (1,)] * 4
    text = capsys.readouterr().out
    for letter in ("A", "B", "C", "D"):
        assert f"{letter}:" in text
    assert "at most 30 ms" in text
    assert "fingers off both trackpads" in text
    assert "app default stays A" in text
    assert "does not confirm the physical effect" in text


def test_burst_cli_selects_only_the_burst_comparison_and_closes_its_output(monkeypatch):
    output = Mock()
    compare = Mock()
    monkeypatch.setattr(deck_haptics.sys, "platform", "linux")
    monkeypatch.setattr(deck_haptics, "DeckHaptics", Mock(return_value=output))
    monkeypatch.setattr(deck_haptics, "compare_bursts", compare)
    deck_haptics.main(["--compare-bursts"])
    compare.assert_called_once_with(output)
    output.close.assert_called_once_with()
    output.press.assert_not_called()
    output.effect.assert_not_called()
