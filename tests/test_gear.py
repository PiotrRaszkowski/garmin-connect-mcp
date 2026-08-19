"""Tests for gear listing and attaching gear to activities."""

import json

import pytest

from garmin_connect_mcp.cache import clear_cache
from garmin_connect_mcp.client import GarminAPIError
from garmin_connect_mcp.tools.gear import (
    manage_activity_gear,
    manage_default_gear,
    query_gear,
)

PROFILE_ID = 9906496
GEAR = [
    {
        "uuid": "aaa",
        "displayName": "Oczojebne",
        "gearTypeName": "Shoes",
        "gearStatusName": "active",
    },
    {
        "uuid": "bbb",
        "displayName": "Codzienna czerwien",
        "gearTypeName": "Shoes",
        "gearStatusName": "active",
    },
    {
        "uuid": "ccc",
        "displayName": "Czarne auuu",
        "gearTypeName": "Shoes",
        "gearStatusName": "retired",
    },
    {
        "uuid": "ddd",
        "customMakeModel": "Mevo eBike",
        "gearTypeName": "Bike",
        "gearStatusName": "active",
    },
]


class FakeGarminClient:
    """Records Garmin API calls, standing in for the library."""

    def __init__(self, failing_method=None):
        self._failing_method = failing_method
        self.calls = []

    def safe_call(self, method_name, *args, **kwargs):
        self.calls.append((method_name, args))
        if method_name == self._failing_method:
            raise GarminAPIError("Garmin rejected the request")
        if method_name == "get_user_profile":
            return {"id": PROFILE_ID}
        if method_name == "get_gear":
            return GEAR
        if method_name == "get_gear_defaults":
            return [{"uuid": "aaa", "activityTypePk": 1, "defaultGear": True}]
        if method_name == "get_gear_stats":
            return {"totalDistance": 42000}
        if method_name == "get_activity_gear":
            return [GEAR[0]]
        return {}


class FakeContext:
    def __init__(self, client):
        self._client = client

    async def get_state(self, key):
        assert key == "client"
        return self._client


@pytest.fixture(autouse=True)
def _clear_gear_cache():
    """Gear and the profile number are cached process-wide."""
    clear_cache("gear")
    yield
    clear_cache("gear")


async def test_gear_is_fetched_for_the_signed_in_profile():
    """get_gear needs the profile number; omitting it is what returned nothing."""
    client = FakeGarminClient()

    await query_gear(include_defaults=False, ctx=FakeContext(client))

    assert ("get_gear", (str(PROFILE_ID),)) in client.calls


async def test_listing_exposes_names_and_uuids():
    """Gear is listed with the UUIDs needed to attach it to an activity."""
    client = FakeGarminClient()

    result = json.loads(await query_gear(include_defaults=False, ctx=FakeContext(client)))

    items = {g["name"]: g["uuid"] for g in result["data"]["gear"]}
    assert items["Oczojebne"] == "aaa"
    assert items["Mevo eBike"] == "ddd"


async def test_retired_gear_is_hidden_by_default():
    """Retired shoes only clutter the list unless asked for."""
    client = FakeGarminClient()

    hidden = json.loads(await query_gear(include_defaults=False, ctx=FakeContext(client)))
    shown = json.loads(
        await query_gear(include_defaults=False, include_retired=True, ctx=FakeContext(client))
    )

    assert "Czarne auuu" not in [g["name"] for g in hidden["data"]["gear"]]
    assert "Czarne auuu" in [g["name"] for g in shown["data"]["gear"]]


async def test_stats_are_only_fetched_when_requested():
    """Statistics cost one request per item, so they are opt-in."""
    client = FakeGarminClient()

    await query_gear(include_defaults=False, ctx=FakeContext(client))

    assert not any(name == "get_gear_stats" for name, _ in client.calls)


async def test_gear_can_be_attached_by_name():
    """Callers name the shoes; the UUID is looked up for them."""
    client = FakeGarminClient()

    result = json.loads(
        await manage_activity_gear("add", "24025663889", gear="Oczojebne", ctx=FakeContext(client))
    )

    assert ("add_gear_to_activity", ("aaa", "24025663889")) in client.calls
    assert result["data"]["gear"]["uuid"] == "aaa"


async def test_gear_name_matching_ignores_case():
    """'oczojebne' is how a person would say it."""
    client = FakeGarminClient()

    await manage_activity_gear("add", "1", gear="oczojebne", ctx=FakeContext(client))

    assert ("add_gear_to_activity", ("aaa", "1")) in client.calls


async def test_gear_can_be_detached():
    """Removing uses the same name resolution as adding."""
    client = FakeGarminClient()

    await manage_activity_gear("remove", "1", gear="Oczojebne", ctx=FakeContext(client))

    assert ("remove_gear_from_activity", ("aaa", "1")) in client.calls


async def test_unknown_gear_suggests_close_matches_and_writes_nothing():
    """A near-miss name is answered with candidates, not a silent failure."""
    client = FakeGarminClient()

    result = json.loads(
        await manage_activity_gear("add", "1", gear="oczojebnee", ctx=FakeContext(client))
    )

    assert result["error"]["type"] == "invalid_parameters"
    assert "Oczojebne" in " ".join(result["error"]["suggestions"])
    assert not any(name == "add_gear_to_activity" for name, _ in client.calls)


async def test_add_without_gear_is_rejected():
    """Attaching nothing is a caller error, not an API call."""
    client = FakeGarminClient()

    result = json.loads(await manage_activity_gear("add", "1", ctx=FakeContext(client)))

    assert result["error"]["type"] == "invalid_parameters"
    assert client.calls == []


async def test_get_lists_gear_linked_to_the_activity():
    """Reading back what an activity was recorded with."""
    client = FakeGarminClient()

    result = json.loads(await manage_activity_gear("get", "1", ctx=FakeContext(client)))

    assert ("get_activity_gear", ("1",)) in client.calls
    assert result["data"]["activity_id"] == "1"


async def test_api_failure_is_reported_as_api_error():
    """A Garmin-side rejection surfaces as api_error, not a traceback."""
    client = FakeGarminClient(failing_method="add_gear_to_activity")

    result = json.loads(
        await manage_activity_gear("add", "1", gear="Oczojebne", ctx=FakeContext(client))
    )

    assert result["error"]["type"] == "api_error"


async def test_default_gear_is_set_by_name():
    """Defaults are addressed by gear name and sport key, not UUIDs and ids."""
    client = FakeGarminClient()

    result = json.loads(
        await manage_default_gear("set", "running", "Oczojebne", ctx=FakeContext(client))
    )

    assert ("set_gear_default", ("running", "aaa", True)) in client.calls
    assert result["data"]["default"] is True


async def test_default_gear_can_be_cleared():
    """Unsetting passes defaultGear=False, which Garmin turns into a delete."""
    client = FakeGarminClient()

    result = json.loads(
        await manage_default_gear("unset", "running", "Oczojebne", ctx=FakeContext(client))
    )

    assert ("set_gear_default", ("running", "aaa", False)) in client.calls
    assert result["data"]["default"] is False


async def test_default_gear_rejects_unknown_gear_without_writing():
    """An unrecognised name is caught before Garmin is told anything."""
    client = FakeGarminClient()

    result = json.loads(
        await manage_default_gear("set", "running", "oczojebnee", ctx=FakeContext(client))
    )

    assert result["error"]["type"] == "invalid_parameters"
    assert not any(name == "set_gear_default" for name, _ in client.calls)


async def test_default_gear_rejects_invalid_action():
    """A typo in the action fails loudly rather than guessing."""
    client = FakeGarminClient()

    result = json.loads(
        await manage_default_gear("make", "running", "Oczojebne", ctx=FakeContext(client))
    )

    assert result["error"]["type"] == "invalid_parameters"
    assert client.calls == []
