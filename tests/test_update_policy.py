from pytrain.utils.update_policy import self_update_disabled


def test_self_update_disabled(monkeypatch):
    monkeypatch.delenv("PYTRAIN_DISABLE_SELF_UPDATE", raising=False)
    assert self_update_disabled() is False
    for value in ("1", "true", "YES", "On"):
        monkeypatch.setenv("PYTRAIN_DISABLE_SELF_UPDATE", value)
        assert self_update_disabled() is True
    monkeypatch.setenv("PYTRAIN_DISABLE_SELF_UPDATE", "0")
    assert self_update_disabled() is False


def test_startup_receipt_survives_one_relaunch_and_is_consumed(tmp_path, monkeypatch):
    from pytrain.utils import update_policy

    receipt = tmp_path / "cache" / "startup-attempt"
    monkeypatch.setattr(update_policy, "startup_update_receipt", lambda: receipt)
    assert update_policy.consume_startup_update_attempt() is False
    assert update_policy.record_startup_update_attempt() is True
    assert update_policy.record_startup_update_attempt() is False
    assert update_policy.consume_startup_update_attempt() is True
    assert not receipt.exists()
    assert update_policy.consume_startup_update_attempt() is False
    assert update_policy.record_startup_update_attempt() is True


def test_startup_receipt_is_scoped_to_the_application_and_environment(tmp_path, monkeypatch):
    from pytrain.utils import update_policy

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(update_policy.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(update_policy.sys, "argv", ["pycab-qt"])
    first = update_policy.startup_update_receipt()
    monkeypatch.setattr(update_policy.sys, "argv", ["pycontrols"])
    assert update_policy.startup_update_receipt() != first
    monkeypatch.setattr(update_policy.sys, "argv", ["pycab-qt"])
    monkeypatch.setattr(update_policy.sys, "executable", "/another/environment/python")
    assert update_policy.startup_update_receipt() != first


def test_unwritable_receipt_never_blocks_startup(tmp_path, monkeypatch, caplog):
    from pytrain.utils import update_policy

    blocked = tmp_path / "not-a-directory"
    blocked.write_text("occupied")
    monkeypatch.setattr(update_policy, "startup_update_receipt", lambda: blocked / "attempt")
    assert update_policy.record_startup_update_attempt() is False
    assert "continuing with the installed client" in caplog.text


def test_unclearable_receipt_prevents_another_automatic_update(tmp_path, monkeypatch, caplog):
    from pytrain.utils import update_policy

    receipt = tmp_path / "directory"
    receipt.mkdir()
    monkeypatch.setattr(update_policy, "startup_update_receipt", lambda: receipt)
    assert update_policy.consume_startup_update_attempt() is True
    assert "continuing without another automatic update" in caplog.text
