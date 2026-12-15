"""BPC2 commands infer their format from the layout's real module configuration."""

from unittest.mock import Mock

import pytest

from src.pytrain.cli import bpc2 as module
from src.pytrain.pdi.bpc2_req import Bpc2Req
from src.pytrain.pdi.constants import Bpc2Action, PdiCommand
from src.pytrain.pdi.pdi_state_store import PdiStateStore
from src.pytrain.protocol.constants import CommandScope
from tests.db.test_bpc2_train_modes import power_store as power_store

# Re-export the shared fixture for pytest discovery in this test module.
__all__ = ["power_store"]


@pytest.fixture
def cli_layout(power_store, monkeypatch):
    monkeypatch.setattr(PdiStateStore, "_instance", None)
    factory = Mock(return_value=Mock())
    monkeypatch.setattr(module, "Bpc2Cmd", factory)

    def configure(mode, base=20):
        packet = Bpc2Req(Bpc2Req(base, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=mode).as_bytes)
        PdiStateStore().register_pdi_device(packet)
        power_store(packet)

    return factory, configure


@pytest.mark.parametrize("mode", [0, 2])
@pytest.mark.parametrize("on", [False, True])
@pytest.mark.parametrize("address", range(20, 28))
def test_cli_infers_each_terminal_mode_and_preserves_server(cli_layout, mode, on, address):
    factory, configure = cli_layout
    configure(mode)
    module.Bpc2Cli(cmd_line=[str(address), "-on" if on else "-off", "-server", "192.0.2.4"])
    target, request = factory.call_args.args
    decoded = Bpc2Req(request.as_bytes)
    assert target == decoded.tmcc_id == address
    assert decoded.pdi_command == PdiCommand.BPC2_SET
    assert decoded.action == (Bpc2Action.CONTROL1 if mode == 0 else Bpc2Action.CONTROL3)
    assert decoded.scope == (CommandScope.TRAIN if mode == 0 else CommandScope.ACC)
    assert decoded.state == int(on)
    assert factory.call_args.kwargs == {"server": "192.0.2.4"}
    factory.return_value.fire.assert_called_once_with(server="192.0.2.4")


def test_unknown_module_does_not_guess_a_command_format(cli_layout):
    factory, _configure = cli_layout
    with pytest.raises(ValueError, match="unknown.*Synchronize"):
        module.Bpc2Cli(cmd_line=["23", "-on"])
    factory.assert_not_called()


def test_overlapping_train_and_accessory_assignments_require_layout_resolution(cli_layout):
    factory, configure = cli_layout
    configure(0, 20)
    configure(2, 22)
    with pytest.raises(ValueError, match="ambiguous"):
        module.Bpc2Cli(cmd_line=["23", "-on"])
    factory.assert_not_called()


@pytest.mark.parametrize("mode", [1, 3])
def test_reserved_single_address_modes_cannot_send_ordinary_on_off(cli_layout, mode):
    factory, configure = cli_layout
    configure(mode)
    with pytest.raises(ValueError, match="reserved"):
        module.Bpc2Cli(cmd_line=["20", "-on"])
    factory.assert_not_called()


@pytest.mark.parametrize("qualifier", ["-train", "--train", "-accessory", "--accessory"])
def test_cli_does_not_offer_addressing_qualifiers(qualifier):
    with pytest.raises(SystemExit):
        module.Bpc2Cli.command_parser().parse_args(["23", qualifier, "-on"])
