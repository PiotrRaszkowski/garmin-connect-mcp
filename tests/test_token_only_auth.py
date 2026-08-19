"""Tests for running the server from stored tokens alone."""

import pytest
from fastmcp.exceptions import ToolError

from garmin_connect_mcp.auth import GarminConfig, has_stored_tokens
from garmin_connect_mcp.client import init_garmin_client
from garmin_connect_mcp.middleware import ConfigMiddleware


@pytest.fixture
def token_dir(tmp_path, monkeypatch):
    """Point GARMINTOKENS at an empty directory the test controls."""
    directory = tmp_path / "tokens"
    directory.mkdir()
    monkeypatch.setenv("GARMINTOKENS", str(directory))
    return directory


class FakeMiddlewareContext:
    """Stands in for the FastMCP middleware context."""

    fastmcp_context = None


async def _run_middleware():
    called = False

    async def call_next(_context):
        nonlocal called
        called = True
        return "tool result"

    result = await ConfigMiddleware().on_call_tool(FakeMiddlewareContext(), call_next)
    return result, called


def test_empty_token_directory_is_not_stored_tokens(token_dir):
    """An empty token directory means no previous sign-in."""
    assert has_stored_tokens() is False


def test_token_file_counts_as_stored_tokens(token_dir):
    """Any token file left by a sign-in counts."""
    (token_dir / "garmin_tokens.json").write_text("{}")

    assert has_stored_tokens() is True


async def test_tools_run_from_tokens_without_credentials(token_dir, mocker):
    """Stored tokens are enough; the password is only needed to obtain them."""
    (token_dir / "garmin_tokens.json").write_text("{}")
    mocker.patch("garmin_connect_mcp.middleware.init_garmin_client", return_value=mocker.Mock())

    result, called = await _run_middleware()

    assert called is True
    assert result == "tool result"


async def test_tools_are_refused_without_tokens_or_credentials(token_dir, monkeypatch):
    """With neither tokens nor credentials there is nothing to authenticate with."""
    monkeypatch.delenv("GARMIN_EMAIL", raising=False)
    monkeypatch.delenv("GARMIN_PASSWORD", raising=False)

    with pytest.raises(ToolError, match="not configured"):
        await _run_middleware()


def test_credential_login_is_skipped_when_no_password_is_set(token_dir, mocker):
    """Without a password the client gives up rather than calling Garmin."""
    garmin = mocker.patch("garmin_connect_mcp.client.Garmin")

    client = init_garmin_client(GarminConfig(garmin_email="", garmin_password=""))

    assert client is None
    garmin.assert_not_called()
