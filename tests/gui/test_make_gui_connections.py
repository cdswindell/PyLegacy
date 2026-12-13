"""Tk launcher generation shares PyTrain's explicit client endpoint semantics."""

import pytest

from src.pytrain.cli import make_base
from src.pytrain.cli.make_gui import MakeGui


@pytest.mark.parametrize(
    ("arguments", "client", "suffix"),
    [
        (["-server", "192.168.1.189"], True, "-server 192.168.1.189"),
        (["-client"], True, "-client"),
        (["-base"], False, "-base"),
        (["-base", "192.168.1.100", "-ser2"], False, "-base 192.168.1.100 -ser2"),
        (["-ser2"], False, "-ser2"),
    ],
)
def test_gui_launcher_preserves_connection_choice_without_installing(monkeypatch, tmp_path, arguments, client, suffix):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(make_base.platform, "system", lambda: "Linux")
    monkeypatch.setattr(make_base.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(make_base, "get_version", lambda: "test-version")
    monkeypatch.setattr(make_base, "is_package", lambda: True)
    find_file = make_base.find_file
    monkeypatch.setattr(
        make_base,
        "find_file",
        lambda candidate, *roots: find_file(candidate, *roots) if roots else "/venv/bin/activate",
    )
    monkeypatch.setattr(MakeGui, "validate_username", staticmethod(lambda _user: True))
    monkeypatch.setattr(MakeGui, "confirm_environment", lambda _self: False)
    gui = MakeGui([*arguments, "-yes", "control_panel"])
    assert gui.is_client is client
    assert gui.is_server is not client
    assert gui.command_line == f"pytrain -headless {suffix} -buttons buttons.py"
    # Only generator writes are invoked; no GUI, service or native process is started.
    path = gui.make_shell_script()
    assert path == tmp_path / "launch_pytrain.bash"
    source = path.read_text(encoding="utf-8")
    assert f"-headless{gui.config['___CLIENT___']}{gui.config['___LIONELBASE___']}" in source
    if client:
        assert gui.config["___LCSSER2___"] == ""
        assert gui.config["___LIONELBASE___"] == ""
