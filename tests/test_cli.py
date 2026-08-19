"""Tests for the command-line entry point."""

import pytest

from garmin_connect_mcp import cli


def test_no_arguments_serves_over_stdio(mocker):
    """Running without arguments keeps the historical stdio behaviour."""
    run = mocker.patch("garmin_connect_mcp.server.mcp.run")

    cli.main([])

    run.assert_called_once_with()


def test_stdio_transport_ignores_http_options(mocker):
    """Host and port are irrelevant to stdio and must not be forwarded."""
    run = mocker.patch("garmin_connect_mcp.server.mcp.run")

    cli.main(["--transport", "stdio", "--host", "0.0.0.0", "--port", "9000"])

    run.assert_called_once_with()


def test_http_transport_uses_documented_defaults(mocker):
    """The http transport binds loopback on port 8000 at /mcp by default."""
    run = mocker.patch("garmin_connect_mcp.server.mcp.run")

    cli.main(["--transport", "http"])

    run.assert_called_once_with(transport="http", host="127.0.0.1", port=8000, path="/mcp")


def test_http_transport_forwards_overrides(mocker):
    """Explicit host, port and path reach the server unchanged."""
    run = mocker.patch("garmin_connect_mcp.server.mcp.run")

    cli.main(["--transport", "http", "--host", "0.0.0.0", "--port", "9000", "--path", "/garmin"])

    run.assert_called_once_with(transport="http", host="0.0.0.0", port=9000, path="/garmin")


def test_auth_command_runs_setup_instead_of_server(mocker):
    """The auth subcommand starts the credential setup and never serves."""
    run = mocker.patch("garmin_connect_mcp.server.mcp.run")
    auth = mocker.patch("garmin_connect_mcp.scripts.setup_auth.main")

    cli.main(["auth"])

    auth.assert_called_once_with()
    run.assert_not_called()


def test_unknown_command_exits_with_usage_error(mocker):
    """An unrecognised subcommand fails loudly rather than starting a server."""
    run = mocker.patch("garmin_connect_mcp.server.mcp.run")

    with pytest.raises(SystemExit) as exc_info:
        cli.main(["nonsense"])

    assert exc_info.value.code == 2
    run.assert_not_called()


def test_unknown_transport_exits_with_usage_error(mocker):
    """Transports the server cannot serve are rejected by the parser."""
    run = mocker.patch("garmin_connect_mcp.server.mcp.run")

    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--transport", "carrier-pigeon"])

    assert exc_info.value.code == 2
    run.assert_not_called()
