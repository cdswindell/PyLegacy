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
            assert bytes(call.args[2]) == bytes.fromhex("00 ea 0d 02 02 03 05") + bytes(58)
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
    ("kind", "command", "intensity", "selector", "gain"),
    [
        ("tick", 1, 3, 2, 0),
        ("click", 2, 3, 2, 0),
        ("click", 2, 4, 2, 0),
        ("click", 2, 3, 2, 5),
        ("click", 2, 3, 0, -3),
        ("click", 2, 3, 1, -24),
    ],
)
def test_firmware_effect_reports_use_explicit_intensity_and_no_continuous_parameters(
    kind, command, intensity, selector, gain
):
    report = deck_haptics.effect_report(kind, intensity, selector, gain_db=gain)
    assert len(report) == 65
    assert report[:7] == bytes((0, 0xEA, 13, selector, command, intensity, gain & 0xFF))
    assert not any(report[7:]), "Tone, duration, modulation, and script fields must stay zero"


@pytest.mark.parametrize(
    ("kind", "intensity", "selector", "gain"),
    [
        ("tone", 3, 2, 0),
        ("script", 3, 2, 0),
        ("click", 0, 2, 0),
        ("click", 5, 2, 0),
        ("click", 3, 3, 0),
        ("click", 3, -1, 0),
        ("click", 3, 2, -25),
        ("click", 3, 2, 6),
    ],
)
def test_firmware_comparison_rejects_continuous_effects_unknown_sides_and_excess_gain(kind, intensity, selector, gain):
    with pytest.raises(ValueError, match="Unsupported native effect"):
        deck_haptics.effect_report(kind, intensity, selector, gain_db=gain)


def test_zero_gain_comparison_reuses_identity_validation_without_changing_the_app_click(native_device):
    path, ioctl, requests, descriptors = native_device
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    try:
        assert output.effect("click", 3, 2)
        assert output.press()
        assert requests == [deck_haptics.RAW_INFO_REQUEST, deck_haptics.FEATURE_REQUEST, deck_haptics.FEATURE_REQUEST]
        assert bytes(ioctl.call_args_list[1].args[2]) == deck_haptics.effect_report("click", 3, 2)
        assert bytes(ioctl.call_args_list[2].args[2]) == deck_haptics.effect_report(gain_db=5)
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


def test_effect_comparison_retains_valid_zero_gain_samples_without_unsupported_selector_three(capsys):
    output = Mock(pulse=Mock(return_value=True), effect=Mock(return_value=True))
    sleep = Mock()
    deck_haptics.compare_effects(output, sleep=sleep)
    output.pulse.assert_called_once_with()
    output.press.assert_not_called()
    assert [call.args for call in output.effect.call_args_list] == [
        ("tick", 3, 2),
        ("click", 3, 2),
        ("click", 4, 2),
    ]
    assert [call.args for call in sleep.call_args_list] == [(2,), (1,)] * 4
    text = capsys.readouterr().out
    for letter in ("A", "B", "C", "D"):
        assert f"{letter}:" in text
    assert "keyboard" in text
    assert "fingers off both trackpads" in text
    assert "does not confirm the physical effect" in text
    assert "selector 3" not in text


def test_click_comparison_isolates_legacy_zero_gain_and_the_new_app_default(native_device, capsys):
    path, ioctl, requests, _descriptors = native_device
    output = deck_haptics.DeckHaptics(paths=lambda: [path], ioctl=ioctl)
    sleep = Mock()
    try:
        deck_haptics.compare_clicks(output, sleep=sleep)
        assert requests == [deck_haptics.RAW_INFO_REQUEST] + [deck_haptics.FEATURE_REQUEST] * 3
        reports = [bytes(call.args[2]) for call in ioctl.call_args_list[1:]]
        assert reports[0] == deck_haptics.pulse_report()
        assert reports[1] == bytes.fromhex("00 ea 0d 02 02 03 00") + bytes(58)
        assert reports[2] == bytes.fromhex("00 ea 0d 02 02 03 05") + bytes(58)
        assert [call.args for call in sleep.call_args_list] == [(2,), (1,)] * 3
        text = capsys.readouterr().out
        assert "previous legacy pulse" in text
        assert "gain 0 dB" in text and "gain +5 dB" in text
        assert "fingers off both trackpads" in text
        assert "does not confirm the physical effect" in text
    finally:
        assert output.close()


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
        assert bytes(ioctl.call_args_list[2].args[2]) == bytes.fromhex("00 ea 0d 02 02 03 05") + bytes(58)
    finally:
        assert output.close()
    assert_closed(descriptors[0])


def test_burst_comparison_announces_four_finite_samples_without_extra_baseline_or_effects(capsys):
    output = Mock(pulse=Mock(return_value=True), burst=Mock(return_value=True))
    sleep = Mock()
    deck_haptics.compare_bursts(output, sleep=sleep)
    output.pulse.assert_called_once_with()
    output.press.assert_not_called()
    assert [call.args for call in output.burst.call_args_list] == [(2000, 3), (2000, 5), (4000, 5)]
    output.effect.assert_not_called()
    assert [call.args for call in sleep.call_args_list] == [(2,), (1,)] * 4
    text = capsys.readouterr().out
    for letter in ("A", "B", "C", "D"):
        assert f"{letter}:" in text
    assert "at most 30 ms" in text
    assert "fingers off both trackpads" in text
    assert "app uses the +5 dB Click" in text
    assert "does not confirm the physical effect" in text


@pytest.mark.parametrize(
    ("option", "comparison"), [("--compare-bursts", "compare_bursts"), ("--compare-clicks", "compare_clicks")]
)
def test_comparison_cli_selects_only_its_requested_mode_and_closes_output(monkeypatch, option, comparison):
    output = Mock()
    compare = Mock()
    monkeypatch.setattr(deck_haptics.sys, "platform", "linux")
    monkeypatch.setattr(deck_haptics, "DeckHaptics", Mock(return_value=output))
    monkeypatch.setattr(deck_haptics, comparison, compare)
    deck_haptics.main([option])
    compare.assert_called_once_with(output)
    output.close.assert_called_once_with()
    output.press.assert_not_called()
    output.effect.assert_not_called()
