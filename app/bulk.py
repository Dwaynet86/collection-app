"""Validation for bulk edits on the List page.

parse_bulk turns the submitted form into a clean, validated operation dict
(or raises BulkError with a message for the user). It never touches the database.
"""
from datetime import date

from .forms import (MAX_LOCATION, MAX_TAG_LENGTH, MAX_TAGS, parse_coordinates, parse_cost,
                    parse_tags)

# action -> label shown in the menu
ACTIONS = {
    "set_trip": "Set trip",
    "add_tags": "Add tags",
    "remove_tags": "Remove tags",
    "set_date": "Set date acquired",
    "clear_date": "Clear date acquired",
    "set_place": "Set location / map pin",
    "clear_pin": "Clear map pin",
    "set_cost": "Set cost",
    "clear_cost": "Clear cost",
    "delete": "Delete items",
}
DELETE_WORD = "DELETE"


class BulkError(ValueError):
    """A bulk edit can't be applied; the message is safe to show to the user."""


def parse_bulk(form) -> dict:
    """Validate the action and its value. Returns {"action": ..., plus the values it needs}."""
    action = form.get("action", "")
    if action not in ACTIONS:
        raise BulkError("Choose what to do with the selected items.")
    op: dict = {"action": action}

    if action == "set_trip":
        raw = str(form.get("trip_id", "")).strip()
        if not raw.isdigit():
            raise BulkError("Choose a trip.")
        op["trip_id"] = int(raw)

    elif action in ("add_tags", "remove_tags"):
        tags = parse_tags(form.get("tags", ""))
        if not tags:
            raise BulkError("Enter at least one tag, separated by commas.")
        if len(tags) > MAX_TAGS or any(len(t) > MAX_TAG_LENGTH for t in tags):
            raise BulkError(f"Use at most {MAX_TAGS} tags of up to {MAX_TAG_LENGTH} characters each.")
        op["tags"] = tags

    elif action == "set_date":
        try:
            when = date.fromisoformat(str(form.get("date_acquired", "")).strip())
        except ValueError:
            raise BulkError("Enter a valid date.") from None
        if when > date.today():
            raise BulkError("The date can't be in the future.")
        op["date_acquired"] = when

    elif action == "set_place":
        location = " ".join(str(form.get("location_acquired", "")).split())
        if len(location) > MAX_LOCATION:
            raise BulkError(f"Keep the location under {MAX_LOCATION} characters.")
        lat, lon, error = parse_coordinates(str(form.get("latitude", "")), str(form.get("longitude", "")))
        if error:
            raise BulkError(error)
        if not location and lat is None:
            raise BulkError("Enter a location, pick a place on the map search, or both.")
        op.update(location_acquired=location or None, latitude=lat, longitude=lon)

    elif action == "set_cost":
        cost, error = parse_cost(str(form.get("cost", "")))
        if error:
            raise BulkError(error)
        if cost is None:
            raise BulkError("Enter a cost, like 24.99.")
        op["cost"] = cost

    elif action == "delete":
        if str(form.get("confirm", "")).strip().upper() != DELETE_WORD:
            raise BulkError(f"Type {DELETE_WORD} to confirm deleting items. Nothing was deleted.")
    return op
