"""Generator connection choices must preserve the runtime's client/server meaning."""

import json
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

from src.pytrain.cli import make_base, make_service
from src.pytrain.cli.make_service import MakeService


@pytest.fixture
def configure_service(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(make_base.platform, "system", lambda: "Linux")
    monkeypatch.setattr(make_base.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(make_base, "get_version", lambda: "test-version")
    monkeypatch.setattr(MakeService, "validate_username", staticmethod(lambda _user: True))
    monkeypatch.setattr(MakeService, "confirm_environment", lambda _self: False)
    monkeypatch.setattr(make_base, "find_file", lambda _path: "/venv/bin/activate")

    def configure(arguments, package=True):
        monkeypatch.setattr(make_base, "is_package", lambda: package)
        return MakeService(arguments)

    return configure


@pytest.mark.parametrize("address", ["192.168.1.189", "2001:db8::189", "fe80::189%en0"])
@pytest.mark.parametrize("package", [False, True])
def test_explicit_server_is_client_and_forwarded_without_hardware(configure_service, address, package):
    service = configure_service(["-server", address], package)
    executable = "pytrain" if package else "cli/pytrain.py"
    assert service.is_client
    assert not service.is_server
    assert service.command_line == f"{executable} -headless -server {address}"
    assert service.config["___CLIENT___"] == f" -server {address}"
    assert service.config["___LIONELBASE___"] == ""
    assert service.config["___LCSSER2___"] == ""
    assert service.config["___MODE___"] == "Client"


@pytest.mark.parametrize(
    ("arguments", "expected", "client"),
    [
        (["-client"], "-client", True),
        (["-base"], "-base", False),
        (["-base", "192.168.1.100"], "-base 192.168.1.100", False),
        (["-ser2"], "-ser2", False),
        (["-base", "-ser2"], "-base -ser2", False),
    ],
)
def test_discovery_and_hardware_modes_remain_available(configure_service, arguments, expected, client):
    service = configure_service(arguments)
    assert service.is_client is client
    assert service.is_server is not client
    assert service.command_line == f"pytrain -headless {expected}"
    assert service.config["___MODE___"] == ("Client" if client else "Server")


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["-server"],
        ["-server", "not-an-ip"],
        ["-server", "fe80::189%$(printf invalid)"],
        ["-server", "192.168.1.189", "extra"],
        ["-server", "192.168.1.189", "-client"],
        ["-server", "192.168.1.189", "-base"],
        ["-server", "192.168.1.189", "-ser2"],
        ["-client", "-base"],
        ["-client", "-ser2"],
        ["-remove", "-base"],
        ["-remove", "-server", "192.168.1.189"],
    ],
)
def test_invalid_connection_choices_stop_before_install(configure_service, arguments):
    with pytest.raises(SystemExit) as error:
        configure_service(arguments)
    assert error.value.code == 2


def test_remove_needs_no_connection_and_runs_only_removal(configure_service, monkeypatch):
    removed = []
    monkeypatch.setattr(MakeService, "remove", lambda self: removed.append(self))
    service = configure_service(["-remove"])
    assert removed == [service]


def test_connection_help_describes_endpoint_and_hardware_modes(configure_service, capsys):
    with pytest.raises(SystemExit) as error:
        configure_service(["-h"])
    assert error.value.code == 0
    help_text = capsys.readouterr().out
    assert "-server IP" in help_text
    assert "Configure a client connected" in help_text
    assert "Configure server mode using" in help_text


@pytest.mark.parametrize("package", [False, True])
@pytest.mark.parametrize("template_name", ["pytrain.bash.template", "launch_pytrain.bash.template"])
def test_both_shell_templates_pass_explicit_endpoint_to_real_process(
    configure_service, monkeypatch, tmp_path, package, template_name
):
    service = configure_service(["-server", "192.168.1.189", "-echo", "-no_cache_sync"], package)
    assert make_service.__file__ is not None
    template = Path(make_service.__file__).resolve().parents[1] / "installation" / template_name
    activation = tmp_path / "activate"
    activation.write_text(":\n", encoding="utf-8")
    recorder = tmp_path / "record.py"
    recorder.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    executable = shlex.join([sys.executable, str(recorder)])
    replacements = dict(service.config)
    replacements.update(
        {
            "___ACTIVATE___": str(activation),
            "___PYTRAIN___": executable,
            "___PLATFORM___": "",
        }
    )
    source = template.read_text(encoding="utf-8")
    for key, value in replacements.items():
        source = source.replace(key, value)
    script = tmp_path / "launcher.bash"
    script.write_text(source, encoding="utf-8")
    completed = subprocess.run(["bash", str(script)], check=True, capture_output=True, text=True)
    assert json.loads(completed.stdout) == ["-headless", "-server", "192.168.1.189", "-echo", "-no_cache_sync"]
    assert completed.stderr == ""
    # The actual service writer must also choose the client filename for an explicit endpoint.
    monkeypatch.setattr(make_service, "find_file", lambda *_args: str(template))
    path = service.make_shell_script()
    assert path == tmp_path / "pytrain_client.bash"
    assert "-headless -server 192.168.1.189" in path.read_text(encoding="utf-8")
