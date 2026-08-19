"""Tests for optional authentication on the MCP server."""

import importlib
import os

import pytest

AUTH_ENV = (
    "GARMIN_MCP_AUTH_PROVIDER",
    "GARMIN_MCP_AUTH_REALM_URL",
    "GARMIN_MCP_AUTH_BASE_URL",
)


def _reload_server():
    import garmin_connect_mcp.server as server

    return importlib.reload(server)


@pytest.fixture(autouse=True)
def _clean_auth_env(monkeypatch):
    """Each test decides its own auth environment, and leaves the module unconfigured."""
    for name in AUTH_ENV:
        monkeypatch.delenv(name, raising=False)
    yield
    # Drop the variables before reloading: monkeypatch undoes them after this
    # fixture, and reloading with them still set would re-raise the test's error.
    for name in AUTH_ENV:
        os.environ.pop(name, None)
    _reload_server()


def test_server_is_unauthenticated_by_default():
    """Without opt-in the server behaves as it always has."""
    server = _reload_server()

    assert server.mcp.auth is None


def test_keycloak_provider_is_wired_when_configured(monkeypatch):
    """Setting the provider and its urls puts an auth provider on the server."""
    monkeypatch.setenv("GARMIN_MCP_AUTH_PROVIDER", "keycloak")
    monkeypatch.setenv("GARMIN_MCP_AUTH_REALM_URL", "https://kc.example.com/realms/mcp")
    monkeypatch.setenv("GARMIN_MCP_AUTH_BASE_URL", "https://mcp.example.com")

    server = _reload_server()

    assert server.mcp.auth is not None


def test_unknown_provider_is_rejected(monkeypatch):
    """A typo in the provider name fails loudly instead of serving unauthenticated."""
    monkeypatch.setenv("GARMIN_MCP_AUTH_PROVIDER", "keycloack")

    with pytest.raises(ValueError, match="Unsupported"):
        _reload_server()


def test_missing_urls_are_reported(monkeypatch):
    """Opting in without the required urls names what is missing."""
    monkeypatch.setenv("GARMIN_MCP_AUTH_PROVIDER", "keycloak")

    with pytest.raises(ValueError, match="GARMIN_MCP_AUTH_REALM_URL"):
        _reload_server()
