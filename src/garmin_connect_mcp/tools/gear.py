"""Gear and equipment tools for Garmin Connect MCP server."""

import difflib
from typing import Annotated, Any

from fastmcp import Context

from ..cache import cached_call
from ..client import GarminAPIError, GarminClientWrapper
from ..response_builder import ResponseBuilder


@cached_call("gear")
async def _profile_number(client: GarminClientWrapper) -> str:
    """Garmin keys gear by profile number, which the gear endpoints demand explicitly."""
    profile = client.safe_call("get_user_profile")
    profile_id = profile.get("id") if isinstance(profile, dict) else None
    if profile_id is None:
        raise GarminAPIError("Could not determine the Garmin user profile number")
    return str(profile_id)


@cached_call("gear")
async def _fetch_gear(client: GarminClientWrapper) -> list[dict[str, Any]]:
    """Fetch the gear locker for the signed-in athlete."""
    gear = client.safe_call("get_gear", await _profile_number(client))
    return [item for item in gear or [] if isinstance(item, dict)]


def _gear_label(item: dict[str, Any]) -> str:
    """Human-facing name of a gear item, however Garmin chose to fill it in."""
    return str(item.get("displayName") or item.get("customMakeModel") or item.get("uuid") or "")


def _is_retired(item: dict[str, Any]) -> bool:
    return str(item.get("gearStatusName", "")).lower() == "retired"


def _resolve_gear(gear_items: list[dict[str, Any]], gear: str) -> dict[str, Any] | None:
    """Resolve a gear name or UUID to the locker entry.

    Callers — usually a language model — should not have to carry Garmin's UUIDs
    around, so a name is accepted and matched case-insensitively. Active gear wins
    over retired gear when names collide.
    """
    wanted = gear.strip().lower()

    matches = [
        item
        for item in gear_items
        if str(item.get("uuid", "")).lower() == wanted or _gear_label(item).lower() == wanted
    ]
    if not matches:
        return None

    matches.sort(key=_is_retired)
    return matches[0]


def _gear_suggestions(gear_items: list[dict[str, Any]], gear: str) -> list[str]:
    """Suggest gear the caller likely meant."""
    active = sorted(_gear_label(i) for i in gear_items if not _is_retired(i))
    if not active:
        return ["No active gear found in your Garmin gear locker"]

    close = difflib.get_close_matches(
        gear.strip().lower(), [a.lower() for a in active], n=5, cutoff=0.4
    )
    if close:
        originals = [a for a in active if a.lower() in close]
        return [f"Did you mean: {', '.join(originals)}"]

    return [f"Active gear: {', '.join(active[:10])}"]


async def query_gear(
    include_defaults: Annotated[bool, "Include default gear per activity type"] = True,
    include_stats: Annotated[
        bool, "Include usage statistics (one request per active item)"
    ] = False,
    include_retired: Annotated[bool, "Include gear marked as retired"] = False,
    ctx: Context | None = None,
) -> str:
    """
    Query the gear locker.

    Lists shoes, bikes and other equipment with their UUIDs, so gear can be
    attached to activities by name.
    """
    assert ctx is not None
    try:
        client = await ctx.get_state("client")

        gear_items = await _fetch_gear(client)
        visible = gear_items if include_retired else [i for i in gear_items if not _is_retired(i)]

        data: dict[str, Any] = {
            "gear": [
                {
                    "name": _gear_label(item),
                    "uuid": item.get("uuid"),
                    "type": item.get("gearTypeName"),
                    "status": item.get("gearStatusName"),
                }
                for item in visible
            ]
        }

        if include_defaults:
            data["defaults"] = client.safe_call("get_gear_defaults", await _profile_number(client))

        if include_stats:
            data["stats"] = {
                _gear_label(item): client.safe_call("get_gear_stats", item["uuid"])
                for item in visible
                if item.get("uuid")
            }

        retired_count = sum(1 for i in gear_items if _is_retired(i))
        insights = [f"{len(visible)} gear items"]
        if retired_count and not include_retired:
            insights.append(f"{retired_count} retired items hidden")

        return ResponseBuilder.build_response(
            data=data,
            analysis={"insights": insights},
            metadata={"includes": {"defaults": include_defaults, "stats": include_stats}},
        )

    except GarminAPIError as e:
        return ResponseBuilder.build_error_response(
            e.message,
            "api_error",
            ["Check your Garmin Connect credentials", "Verify your internet connection"],
        )
    except Exception as e:
        return ResponseBuilder.build_error_response(str(e), "internal_error")


async def manage_activity_gear(
    action: Annotated[str, "Action: 'get', 'add' or 'remove'"],
    activity_id: Annotated[str, "Activity ID"],
    gear: Annotated[str | None, "Gear name or UUID (for add/remove), e.g. 'Oczojebne'"] = None,
    ctx: Context | None = None,
) -> str:
    """
    Get, attach or detach the gear used for an activity.

    Actions:
    - get: List gear currently linked to the activity
    - add: Link gear to the activity (provide gear name or UUID)
    - remove: Unlink gear from the activity (provide gear name or UUID)
    """
    assert ctx is not None
    try:
        client = await ctx.get_state("client")

        if action == "get":
            linked = client.safe_call("get_activity_gear", activity_id)
            return ResponseBuilder.build_response(
                data={"activity_id": activity_id, "gear": linked},
                metadata={"action": "get"},
            )

        if action not in {"add", "remove"}:
            return ResponseBuilder.build_error_response(
                f"Invalid action: {action}",
                "invalid_parameters",
                ["Valid actions: 'get', 'add', 'remove'"],
            )

        if not gear:
            return ResponseBuilder.build_error_response(
                f"Gear required for {action} action",
                "invalid_parameters",
                ["Provide a gear name or UUID", "Use query_gear to list available gear"],
            )

        gear_items = await _fetch_gear(client)
        resolved = _resolve_gear(gear_items, gear)
        if resolved is None:
            return ResponseBuilder.build_error_response(
                f"Unknown gear: {gear}",
                "invalid_parameters",
                _gear_suggestions(gear_items, gear),
            )

        method = "add_gear_to_activity" if action == "add" else "remove_gear_from_activity"
        client.safe_call(method, resolved["uuid"], activity_id)

        verb = "Linked" if action == "add" else "Unlinked"
        return ResponseBuilder.build_response(
            data={
                "activity_id": activity_id,
                "gear": {"name": _gear_label(resolved), "uuid": resolved["uuid"]},
            },
            analysis={"insights": [f"{verb} {_gear_label(resolved)} on activity {activity_id}"]},
            metadata={"action": action},
        )

    except GarminAPIError as e:
        return ResponseBuilder.build_error_response(
            e.message,
            "api_error",
            ["Verify the activity ID is correct", "Retired gear cannot be linked"],
        )
    except Exception as e:
        return ResponseBuilder.build_error_response(str(e), "internal_error")


async def manage_default_gear(
    action: Annotated[str, "Action: 'set' or 'unset'"],
    activity_type: Annotated[str, "Activity type key, e.g. 'running', 'trail_running', 'cycling'"],
    gear: Annotated[str, "Gear name or UUID, e.g. 'Oczojebne'"],
    ctx: Context | None = None,
) -> str:
    """
    Set or clear the gear Garmin attaches to new activities of a given type.

    Actions:
    - set: Make this gear the default for the activity type
    - unset: Stop using this gear as the default for the activity type

    This changes future activities only; already recorded ones keep their gear
    (use manage_activity_gear to change those).
    """
    assert ctx is not None
    try:
        client = await ctx.get_state("client")

        if action not in {"set", "unset"}:
            return ResponseBuilder.build_error_response(
                f"Invalid action: {action}",
                "invalid_parameters",
                ["Valid actions: 'set', 'unset'"],
            )

        gear_items = await _fetch_gear(client)
        resolved = _resolve_gear(gear_items, gear)
        if resolved is None:
            return ResponseBuilder.build_error_response(
                f"Unknown gear: {gear}",
                "invalid_parameters",
                _gear_suggestions(gear_items, gear),
            )

        client.safe_call(
            "set_gear_default",
            activity_type,
            resolved["uuid"],
            action == "set",
        )

        verb = "is now the default" if action == "set" else "is no longer the default"
        return ResponseBuilder.build_response(
            data={
                "activity_type": activity_type,
                "gear": {"name": _gear_label(resolved), "uuid": resolved["uuid"]},
                "default": action == "set",
            },
            analysis={"insights": [f"{_gear_label(resolved)} {verb} for {activity_type}"]},
            metadata={"action": action},
        )

    except GarminAPIError as e:
        return ResponseBuilder.build_error_response(
            e.message,
            "api_error",
            [
                "Activity type must be a sport key like 'running' or 'trail_running'",
                "Retired gear cannot be set as default",
            ],
        )
    except Exception as e:
        return ResponseBuilder.build_error_response(str(e), "internal_error")
