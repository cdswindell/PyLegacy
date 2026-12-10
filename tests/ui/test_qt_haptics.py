"""Button feedback remains optional, bounded, local, and independent of commands."""

import io
import queue
import plistlib
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QSettings

from pytrain_ui.qt import deck_haptics, haptic_output, haptic_protocol, haptics


@pytest.fixture
def settings(tmp_path):
    application = QCoreApplication.instance() or QCoreApplication([])
    yield QSettings(str(tmp_path / "haptics.ini"), QSettings.Format.IniFormat)
    application.processEvents()


def test_button_feedback_is_enabled_by_default_and_remembers_local_choice(settings):
    output, restarted_output = Mock(), Mock()
    factory = Mock(side_effect=[output, restarted_output])
    feedback = haptics.HapticFeedback(settings, output_factory=factory)
    changed = Mock()
    feedback.changed.connect(changed)
    assert feedback.enabled
    feedback.setEnabled(False)
    feedback.setEnabled(False)
    feedback.press()
    output.press.assert_not_called()
    changed.assert_called_once_with()
    restored = haptics.HapticFeedback(settings, headless=True)
    assert not restored.enabled
    feedback.setEnabled(True)
    feedback.press()
    restarted_output.press.assert_called_once_with()
    assert factory.call_count == 2
    feedback.close()
    restored.close()
    assert output.close.call_count == 2
    restarted_output.close.assert_called_once_with()


def test_duplicate_pointer_notifications_are_combined_without_delaying_the_next_tap(settings):
    now = [10.0]
    output = Mock()
    feedback = haptics.HapticFeedback(settings, output_factory=lambda: output, clock=lambda: now[0])
    feedback.press()
    feedback.press()
    now[0] += 0.02
    feedback.press()
    assert output.press.call_count == 1
    now[0] += 0.04
    feedback.press()
    assert output.press.call_count == 2
    feedback.close()
    now[0] += 1
    feedback.press()
    assert output.press.call_count == 2
    output.close.assert_called_once_with()


def test_headless_qt_never_starts_a_hardware_helper(settings):
    factory = Mock(side_effect=AssertionError("Headless tests must not activate hardware"))
    feedback = haptics.HapticFeedback(settings, headless=True, output_factory=factory)
    feedback.press()
    feedback.close()
    factory.assert_not_called()


def test_busy_output_cannot_block_presses_or_shutdown_and_drops_queued_feedback(monkeypatch):
    writing = threading.Event()
    release = threading.Event()
    stopped = threading.Event()
    calls = []

    def write(payload):
        calls.append(haptic_protocol.REQUEST.unpack(payload)[0])
        writing.set()
        assert release.wait(2), "The test must release its simulated blocked device"

    process = Mock(
        stdin=Mock(write=write), poll=Mock(return_value=None), wait=Mock(side_effect=lambda **_: stopped.set())
    )
    # The subprocess factory name must retain its public API spelling.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(haptics.subprocess, "Popen", Mock(return_value=process))
    output = haptics.HapticOutput()
    try:
        output.press()
        assert writing.wait(1)
        start = time.monotonic()
        for _ in range(1000):
            output.press()
        output.close()
        assert time.monotonic() - start < 0.5, "Feedback and close must return while the device is blocked"
        process.terminate.assert_called()
        assert not stopped.is_set(), "Only the output thread may wait for helper exit"
    finally:
        release.set()
        assert stopped.wait(1)
        output.close()
    assert len(calls) == 1, "Queued pulses must not play during shutdown"


def test_missing_helper_is_a_noop_for_subsequent_presses(monkeypatch):
    attempted = threading.Event()

    def unavailable(*_args, **_kwargs):
        attempted.set()
        raise OSError("No output helper")

    # The subprocess factory name must retain its public API spelling.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(haptics.subprocess, "Popen", unavailable)
    output = haptics.HapticOutput()
    assert attempted.wait(1)
    output.press()
    output.close()


def test_helper_eof_discards_pending_feedback():
    pending = queue.Queue(maxsize=1)
    message = haptic_protocol.REQUEST.pack(time.monotonic(), haptic_protocol.BUTTON_GAIN, haptic_protocol.BOTH_PADS)
    haptic_output.read_presses(io.BytesIO(message * 10), pending)
    assert pending.get_nowait() is None
    assert pending.empty()


@pytest.fixture
def controller_devices(monkeypatch):
    monkeypatch.delenv("PYTRAIN_PLATFORM", raising=False)
    for key in ("PYGAME_HIDE_SUPPORT_PROMPT", "SDL_VIDEODRIVER", "SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"):
        monkeypatch.setenv(key, "test")
    devices = []
    events = []
    pygame = SimpleNamespace(
        JOYDEVICEADDED=1,
        JOYDEVICEREMOVED=2,
        display=Mock(),
        set_error=Mock(),
        get_error=Mock(return_value=""),
        joystick=SimpleNamespace(init=Mock(), get_count=lambda: len(devices), Joystick=lambda index: devices[index]),
        event=Mock(get=lambda: events[:]),
    )
    monkeypatch.setitem(sys.modules, "pygame", pygame)
    monkeypatch.setattr(haptic_output, "SDLRumbleSupport", lambda _pygame: lambda _instance_id: True)
    return devices, events


def test_controller_feedback_selects_one_capable_device_and_uses_a_finite_light_pulse(controller_devices):
    devices, _events = controller_devices
    unsupported = Mock(get_instance_id=lambda: 1, rumble=Mock(return_value=False))
    capable = Mock(get_instance_id=lambda: 2, rumble=Mock(return_value=True))
    other = Mock(get_instance_id=lambda: 3, rumble=Mock(return_value=True))
    devices.extend([unsupported, capable, other])
    controller = haptic_output.ControllerHaptics()
    for _ in range(2):
        assert controller.press()
    unsupported.rumble.assert_called_once_with(0.25, 0.25, 20)
    assert capable.rumble.call_count == 2
    capable.rumble.assert_called_with(0.25, 0.25, 20)
    other.rumble.assert_not_called()


def test_controller_level_feedback_scales_amplitude_without_changing_finite_duration(controller_devices):
    devices, _events = controller_devices
    capable = Mock(get_instance_id=lambda: 2, rumble=Mock(return_value=True))
    devices.append(capable)
    controller = haptic_output.ControllerHaptics()
    for gain in (-15, -3, 5):
        assert controller.press(gain)
    amplitudes = [call.args[0] for call in capable.rumble.call_args_list]
    assert amplitudes == sorted(amplitudes)
    assert amplitudes[0] == pytest.approx(0.025)
    assert amplitudes[-1] == 0.25
    assert all(call.args[0] == call.args[1] and call.args[2] == 20 for call in capable.rumble.call_args_list)


def test_controller_disconnect_and_reconnect_restore_output(controller_devices):
    devices, events = controller_devices
    first = Mock(get_instance_id=lambda: 7, rumble=Mock(side_effect=RuntimeError("Disconnected")))
    devices.append(first)
    controller = haptic_output.ControllerHaptics()
    assert not controller.press()
    events.append(SimpleNamespace(type=2, instance_id=7))
    controller.poll()
    first.quit.assert_called_once_with()
    events.clear()
    devices[0] = Mock(get_instance_id=lambda: 8, rumble=Mock(return_value=True))
    events.append(SimpleNamespace(type=1, device_index=0))
    controller.poll()
    assert controller.press()
    devices[0].rumble.assert_called_once_with(0.25, 0.25, 20)


@pytest.mark.parametrize("controller_accepts", [False, True])
@pytest.mark.parametrize("age", [0, 1])
def test_helper_routes_fresh_presses_to_controller_or_mac_and_ignores_stale_feedback(
    monkeypatch, controller_accepts, age
):
    controller = Mock(press=Mock(return_value=controller_accepts))
    mac = Mock()
    monkeypatch.setattr(haptic_output.sys, "platform", "darwin")
    monkeypatch.setattr(haptic_output, "MacHaptics", Mock(return_value=mac))
    monkeypatch.setattr(haptic_output, "ControllerHaptics", Mock(return_value=controller))

    def read(_stream, pending):
        pending.put((time.monotonic() - age, haptic_protocol.BUTTON_GAIN, haptic_protocol.BOTH_PADS))
        pending.put(None)

    monkeypatch.setattr(haptic_output, "read_presses", read)
    haptic_output.run(None)
    assert controller.press.call_count == (0 if age else 1)
    assert mac.press.call_count == (0 if age or controller_accepts else 1)


@pytest.mark.parametrize("debug", [False, True])
def test_output_only_helper_exits_on_eof_without_a_gui_or_train_connection(debug):
    command = [sys.executable, "-m", "pytrain_ui.qt.haptic_output"]
    if debug:
        command.append("--debug")
    result = subprocess.run(command, input=b"", capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr.decode()
    assert result.stdout in (b"0\n", b"1\n"), "Only a non-vibrating capability report may use stdout"
    assert (b"Haptic output initialized" in result.stderr) is debug


def test_disabled_saved_preference_still_discovers_support_without_pulsing(settings):
    settings.setValue(haptics.HapticFeedback.SETTINGS_KEY, False)
    output = Mock()
    factory = Mock(return_value=output)
    feedback = haptics.HapticFeedback(settings, output_factory=factory)
    factory.assert_called_once_with()
    assert feedback.available
    feedback.press()
    output.press.assert_not_called()
    assert not settings.value(haptics.HapticFeedback.SETTINGS_KEY, type=bool)
    feedback.setEnabled(True)
    factory.assert_called_once_with()
    feedback.press()
    output.press.assert_called_once_with()
    feedback.close()


def test_capability_changes_are_delivered_to_qt_without_changing_the_saved_preference(settings):
    callbacks = []
    output = SimpleNamespace(available=False, set_availability_callback=callbacks.append, press=Mock(), close=Mock())
    feedback = haptics.HapticFeedback(settings, output_factory=lambda: output)
    changed = Mock()
    feedback.availabilityChanged.connect(changed)
    assert not feedback.available
    feedback.press()
    output.press.assert_not_called()

    def connect_device():
        output.available = True
        callbacks[0]()

    worker = threading.Thread(target=connect_device)
    worker.start()
    worker.join(timeout=1)
    assert not worker.is_alive()
    assert not feedback.available, "The device thread must not mutate Qt properties directly"
    QCoreApplication.processEvents()
    assert feedback.available
    changed.assert_called_once_with()
    assert feedback.enabled
    assert not settings.contains(haptics.HapticFeedback.SETTINGS_KEY)
    feedback.press()
    output.press.assert_called_once_with()
    output.available = False
    callbacks[0]()
    assert not feedback.available
    feedback.close()


@pytest.mark.parametrize(("actuating", "expected"), [(False, False), (True, True), (0, False), (1, True)])
def test_mac_capability_requires_an_attached_actuator_without_emitting_feedback(monkeypatch, actuating, expected):
    registry = [{"IORegistryEntryChildren": [{"DefaultMultitouchProperties": {"ActuationSupported": actuating}}]}]
    query = Mock(return_value=SimpleNamespace(stdout=plistlib.dumps(registry)))
    monkeypatch.setattr(haptic_output.subprocess, "run", query)
    assert haptic_output.mac_actuation_available() is expected
    assert query.call_args.args[0] == ["/usr/sbin/ioreg", "-a", "-r", "-l", "-c", "AppleMultitouchDevice"]
    assert query.call_args.kwargs["timeout"] == 1


@pytest.mark.parametrize("failure", [OSError("No registry"), subprocess.TimeoutExpired("/usr/sbin/ioreg", 1)])
def test_mac_capability_failure_is_unavailable_and_does_not_escape(monkeypatch, failure):
    monkeypatch.setattr(haptic_output.subprocess, "run", Mock(side_effect=failure))
    assert not haptic_output.mac_actuation_available()


def test_sdl_capability_query_uses_the_loaded_library_without_generating_a_rumble(monkeypatch):
    library = SimpleNamespace(
        SDL_JoystickFromInstanceID=Mock(return_value=123), SDL_JoystickHasRumble=Mock(return_value=1)
    )
    load = Mock(return_value=library)
    monkeypatch.setattr(haptic_output.ctypes, "CDLL", load)
    query = haptic_output.SDLRumbleSupport(SimpleNamespace(base=SimpleNamespace(__file__="/pygame/base.so")))
    assert query(7)
    load.assert_called_once_with("/pygame/base.so")
    library.SDL_JoystickFromInstanceID.assert_called_once_with(7)
    library.SDL_JoystickHasRumble.assert_called_once_with(123)
    library.SDL_JoystickFromInstanceID.return_value = None
    assert not query(8)
    assert library.SDL_JoystickHasRumble.call_count == 1


def test_controller_capability_tracks_supported_hotplug_without_a_test_vibration(monkeypatch, controller_devices):
    devices, events = controller_devices
    query = Mock(side_effect=lambda instance_id: instance_id == 2)
    monkeypatch.setattr(haptic_output, "SDLRumbleSupport", lambda _pygame: query)
    devices.append(Mock(get_instance_id=lambda: 1))
    controller = haptic_output.ControllerHaptics()
    assert not controller.available
    assert not controller.press()
    devices[0].rumble.assert_not_called()
    devices.append(Mock(get_instance_id=lambda: 2))
    events.append(SimpleNamespace(type=1, device_index=1))
    controller.poll()
    assert controller.available
    devices[1].rumble.assert_not_called()
    events[:] = [SimpleNamespace(type=2, instance_id=2)]
    controller.poll()
    assert not controller.available


def test_helper_reports_capability_changes_while_idle_without_requesting_feedback(monkeypatch):
    controller = SimpleNamespace(available=True, press=Mock())
    pending_ref = []
    polls = []

    def read(_stream, pending):
        pending_ref.append(pending)

    def poll():
        polls.append(None)
        if len(polls) == 2:
            controller.available = False
        if len(polls) == 3:
            pending_ref[0].put(None)

    controller.poll = poll
    monkeypatch.delenv("PYTRAIN_PLATFORM", raising=False)
    monkeypatch.setattr(haptic_output.sys, "platform", "linux")
    monkeypatch.setattr(haptic_output, "read_presses", read)
    monkeypatch.setattr(haptic_output, "ControllerHaptics", lambda: controller)
    status = io.BytesIO()
    haptic_output.run(None, status)
    assert status.getvalue() == b"1\n0\n"
    controller.press.assert_not_called()


def test_output_receives_capability_reports_on_its_background_reader(monkeypatch):
    lines = queue.Queue()
    lines.put(b"1\n")
    reported = threading.Event()
    finished = threading.Event()
    process = Mock(
        stdin=Mock(),
        stdout=SimpleNamespace(readline=lines.get, close=lambda: None),
        poll=Mock(return_value=None),
        terminate=lambda: lines.put(b""),
        wait=Mock(side_effect=lambda **_kwargs: finished.set()),
    )
    # The subprocess factory name must retain its public API spelling.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(haptics.subprocess, "Popen", Mock(return_value=process))
    output = haptics.HapticOutput()

    def availability_changed():
        if output.available:
            reported.set()

    output.set_availability_callback(availability_changed)
    try:
        assert reported.wait(1)
        assert output.available
        process.stdin.write.assert_not_called()
    finally:
        output.close()
        assert finished.wait(1)


def test_failed_feedback_cleanup_retains_ownership_for_retry(settings):
    output = Mock(close=Mock(side_effect=[OSError("Busy device"), None]))
    feedback = haptics.HapticFeedback(settings, output_factory=lambda: output)
    feedback.close()
    feedback.press()
    output.press.assert_not_called()
    feedback.close()
    assert output.close.call_count == 2


def test_feedback_failures_do_not_escape_into_button_commands(settings):
    output = Mock(press=Mock(side_effect=OSError("Disconnected")))
    feedback = haptics.HapticFeedback(settings, output_factory=lambda: output)
    feedback.press()
    feedback.close()
    unavailable = Mock(side_effect=RuntimeError("No worker available"))
    feedback = haptics.HapticFeedback(settings, output_factory=unavailable)
    feedback.press()
    feedback.close()


def test_controller_generated_pointer_events_remain_silent_and_restore_pointer_feedback(settings):
    output = Mock()
    feedback = haptics.HapticFeedback(settings, output_factory=lambda: output)
    with feedback.suppressed():
        feedback.press()
        with feedback.suppressed():
            feedback.press()
    output.press.assert_not_called()
    with pytest.raises(RuntimeError, match="Controller event failed"):
        with feedback.suppressed():
            raise RuntimeError("Controller event failed")
    feedback.press()
    output.press.assert_called_once_with()
    feedback.close()


@pytest.mark.parametrize(("deck", "strength", "duration"), [(False, 0.25, 20), (True, 1.0, 180)])
def test_controller_feedback_uses_the_installed_platform_pulse_profile(
    monkeypatch, controller_devices, deck, strength, duration
):
    devices, _events = controller_devices
    device = Mock(get_instance_id=lambda: 11, rumble=Mock(return_value=True))
    devices.append(device)
    monkeypatch.setenv("PYTRAIN_PLATFORM", "steamdeck" if deck else "pi")
    controller = haptic_output.ControllerHaptics()
    assert controller.press()
    device.rumble.assert_called_once_with(strength, strength, duration)


def test_successful_rumble_does_not_report_stale_device_discovery_errors(monkeypatch, controller_devices, caplog):
    devices, _events = controller_devices
    device = Mock(get_instance_id=lambda: 11, rumble=Mock(return_value=True))
    devices.append(device)
    pygame = sys.modules["pygame"]
    error = ["Unable to open /dev/input/event17"]
    monkeypatch.setitem(vars(pygame), "set_error", lambda value: error.__setitem__(0, value))
    get_error = Mock(side_effect=AssertionError("A successful SDL call must not report an old error"))
    monkeypatch.setitem(vars(pygame), "get_error", get_error)
    caplog.set_level("DEBUG", logger=haptic_output.__name__)
    controller = haptic_output.ControllerHaptics()
    assert controller.press()
    assert error == [""]
    get_error.assert_not_called()
    assert "SDL accepted button haptics" in caplog.text
    assert "event17" not in caplog.text


@pytest.mark.parametrize("result", [True, False, OSError("Native controller disconnected")])
def test_deck_helper_prefers_native_output_falls_back_and_closes_on_eof(monkeypatch, result):
    native = Mock(press=Mock(side_effect=result) if isinstance(result, Exception) else Mock(return_value=result))
    controller = Mock(press=Mock(return_value=True))
    monkeypatch.setenv("PYTRAIN_PLATFORM", "steamdeck")
    monkeypatch.setattr(haptic_output.sys, "platform", "linux")
    monkeypatch.setattr(deck_haptics, "DeckHaptics", Mock(return_value=native))
    monkeypatch.setattr(haptic_output, "ControllerHaptics", Mock(return_value=controller))

    def read(_stream, pending):
        pending.put((time.monotonic(), haptic_protocol.BUTTON_GAIN, haptic_protocol.BOTH_PADS))
        pending.put(None)

    monkeypatch.setattr(haptic_output, "read_presses", read)
    haptic_output.run(None)
    native.press.assert_called_once_with()
    assert controller.press.call_count == (0 if result is True else 1)
    native.close.assert_called_once_with()


@pytest.mark.parametrize("debug", [False, True])
def test_output_helper_inherits_parent_debug_mode(monkeypatch, caplog, debug):
    written, finished = threading.Event(), threading.Event()
    process = Mock(
        stdin=Mock(write=lambda _payload: written.set()),
        poll=Mock(return_value=None),
        wait=Mock(side_effect=lambda **_kwargs: finished.set()),
    )
    launch = Mock(return_value=process)
    # The subprocess factory name must retain its public API spelling.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(haptics.subprocess, "Popen", launch)
    caplog.set_level("DEBUG" if debug else "INFO", logger=haptics.__name__)
    output = haptics.HapticOutput()
    try:
        output.press()
        assert written.wait(1)
        assert ("--debug" in launch.call_args.args[0]) is debug
    finally:
        output.close()
        assert finished.wait(1)
