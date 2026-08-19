"""Tests for updating activity metadata."""

import json

import pytest

from garmin_connect_mcp.cache import clear_cache
from garmin_connect_mcp.client import GarminAPIError
from garmin_connect_mcp.tools.activities import update_activity

ACTIVITY_TYPES = [
    {"typeId": 1, "typeKey": "running", "parentTypeId": 17},
    {"typeId": 6, "typeKey": "trail_running", "parentTypeId": 1},
    {"typeId": 5, "typeKey": "lap_swimming", "parentTypeId": 26},
]


class FakeGarminClient:
    """Records the Garmin API calls a tool makes, standing in for the library."""

    def __init__(self, activity_types=None, failing_method=None):
        self._activity_types = ACTIVITY_TYPES if activity_types is None else activity_types
        self._failing_method = failing_method
        self.calls = []

    def safe_call(self, method_name, *args, **kwargs):
        self.calls.append((method_name, args))

        if method_name == self._failing_method:
            raise GarminAPIError("Garmin rejected the request")

        if method_name == "get_activity_types":
            return self._activity_types

        return {"activityId": args[0] if args else None}

    @property
    def written_methods(self):
        return [name for name, _ in self.calls if name != "get_activity_types"]


class FakeContext:
    """Minimal MCP context exposing the client the way the middleware does."""

    def __init__(self, client):
        self._client = client

    async def get_state(self, key):
        assert key == "client"
        return self._client


@pytest.fixture(autouse=True)
def _clear_activity_type_cache():
    """Activity types are cached process-wide; keep tests independent."""
    clear_cache("activity_types")
    yield
    clear_cache("activity_types")


async def test_rename_sets_only_the_name():
    """Renaming touches the name endpoint and nothing else."""
    client = FakeGarminClient()

    result = json.loads(
        await update_activity("123", name="Morning trail run", ctx=FakeContext(client))
    )

    assert client.calls == [("set_activity_name", ("123", "Morning trail run"))]
    assert result["data"]["updated"] == {"name": "Morning trail run"}
    assert result["data"]["activity_id"] == "123"


async def test_description_is_written_verbatim():
    """A new description reaches Garmin unchanged."""
    client = FakeGarminClient()

    result = json.loads(
        await update_activity("123", description="Felt easy", ctx=FakeContext(client))
    )

    assert client.calls == [("set_activity_description", ("123", "Felt easy"))]
    assert result["data"]["updated"] == {"description": "Felt easy"}


async def test_type_key_is_resolved_to_garmin_ids():
    """Callers name a type; the id triplet Garmin demands is looked up for them."""
    client = FakeGarminClient()

    result = json.loads(
        await update_activity("123", activity_type="trail_running", ctx=FakeContext(client))
    )

    assert ("set_activity_type", ("123", 6, "trail_running", 1)) in client.calls
    assert result["data"]["updated"] == {"activity_type": "trail_running"}


async def test_type_key_matching_ignores_case():
    """Type keys are matched case-insensitively."""
    client = FakeGarminClient()

    await update_activity("123", activity_type="Trail_Running", ctx=FakeContext(client))

    assert ("set_activity_type", ("123", 6, "trail_running", 1)) in client.calls


async def test_all_three_fields_update_together():
    """One call can set name, type and description at once."""
    client = FakeGarminClient()

    result = json.loads(
        await update_activity(
            "123",
            name="Swim",
            activity_type="lap_swimming",
            description="Drills",
            ctx=FakeContext(client),
        )
    )

    assert set(result["data"]["updated"]) == {"name", "activity_type", "description"}
    assert client.written_methods == [
        "set_activity_name",
        "set_activity_type",
        "set_activity_description",
    ]


async def test_unknown_type_writes_nothing():
    """An unrecognised type is rejected before any field is written."""
    client = FakeGarminClient()

    result = json.loads(
        await update_activity(
            "123",
            name="Should not be applied",
            activity_type="moonwalking",
            ctx=FakeContext(client),
        )
    )

    assert result["error"]["type"] == "invalid_parameters"
    assert client.written_methods == []


async def test_unknown_type_suggests_close_matches():
    """A near-miss type key is answered with the keys the caller likely meant."""
    client = FakeGarminClient()

    result = json.loads(
        await update_activity("123", activity_type="trailrunning", ctx=FakeContext(client))
    )

    assert "trail_running" in " ".join(result["error"]["suggestions"])


async def test_no_fields_is_rejected_without_calling_garmin():
    """Asking for an update without fields is a caller error, not an API call."""
    client = FakeGarminClient()

    result = json.loads(await update_activity("123", ctx=FakeContext(client)))

    assert result["error"]["type"] == "invalid_parameters"
    assert client.calls == []


async def test_api_failure_is_reported_as_api_error():
    """A Garmin-side rejection surfaces as an api_error rather than a traceback."""
    client = FakeGarminClient(failing_method="set_activity_name")

    result = json.loads(await update_activity("123", name="New name", ctx=FakeContext(client)))

    assert result["error"]["type"] == "api_error"
    assert "Garmin rejected the request" in result["error"]["message"]


async def test_activity_types_are_fetched_once_across_calls():
    """The type catalogue is cached rather than refetched for every update."""
    client = FakeGarminClient()

    await update_activity("123", activity_type="running", ctx=FakeContext(client))
    await update_activity("456", activity_type="running", ctx=FakeContext(client))

    assert [name for name, _ in client.calls].count("get_activity_types") == 1
