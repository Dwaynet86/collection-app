"""Apply one bulk edit to many items of one collection, all in a single transaction.

Every statement is scoped by collection_id, so ids from another collection are
silently ignored. If anything fails, nothing is changed. Column names are fixed
in this file; user input only ever travels as query parameters.
"""
from dataclasses import dataclass, field

from . import tag_repository as tag_repo
from .bulk import BulkError
from .db import use_conn
from .forms import MAX_TAGS


@dataclass
class Outcome:
    affected: int = 0                                   # items actually changed or deleted
    files: list[str] = field(default_factory=list)      # image files to remove once committed (delete)
    detail: str = ""                                    # e.g. the trip name


def _touch(conn, ids) -> None:
    conn.execute("UPDATE items SET updated_at = now() WHERE id = ANY(%s::bigint[])", (list(ids),))


def apply(collection_id: int, item_ids: list[int], op: dict) -> Outcome:
    """Run `op` (from bulk.parse_bulk) on the given items. Raises BulkError if it can't be applied."""
    action = op["action"]
    with use_conn() as c:
        rows = c.execute(
            """SELECT id FROM items WHERE collection_id = %s AND id = ANY(%s::bigint[])
               ORDER BY id FOR UPDATE""",
            (collection_id, list(item_ids)),
        ).fetchall()
        ids = [r["id"] for r in rows]
        if not ids:
            return Outcome()
        params = {"cid": collection_id, "ids": ids}

        if action == "delete":
            gone = c.execute(
                "DELETE FROM items WHERE collection_id = %(cid)s AND id = ANY(%(ids)s::bigint[]) "
                "RETURNING image_filename", params,
            ).fetchall()
            tag_repo.prune_unused_tags(c)
            return Outcome(len(gone), [r["image_filename"] for r in gone if r["image_filename"]])

        if action == "add_tags":
            changed = tag_repo.add_tags_to_items(c, collection_id, ids, op["tags"])
            too_many = c.execute(
                "SELECT 1 FROM item_tags WHERE item_id = ANY(%s::bigint[]) "
                "GROUP BY item_id HAVING count(*) > %s LIMIT 1", (ids, MAX_TAGS),
            ).fetchone()
            if too_many:
                raise BulkError(f"That would give an item more than {MAX_TAGS} tags. Nothing was changed.")
            _touch(c, changed) if changed else None
            return Outcome(len(changed))

        if action == "remove_tags":
            changed = tag_repo.remove_tags_from_items(c, collection_id, ids, op["tags"])
            _touch(c, changed) if changed else None
            return Outcome(len(changed))

        sets, extra, detail = {
            "set_date": ("date_acquired = %(date_acquired)s", {"date_acquired": op.get("date_acquired")}, ""),
            "clear_date": ("date_acquired = NULL", {}, ""),
            "clear_pin": ("latitude = NULL, longitude = NULL", {}, ""),
            "set_cost": ("cost = %(cost)s", {"cost": op.get("cost")}, ""),
            "clear_cost": ("cost = NULL", {}, ""),
        }.get(action, (None, {}, ""))

        if action == "set_trip":
            trip = c.execute("SELECT name FROM trips WHERE id = %s AND collection_id = %s",
                             (op["trip_id"], collection_id)).fetchone()
            if trip is None:
                raise BulkError("That trip doesn't exist in this collection.")
            sets, extra, detail = "trip_id = %(trip_id)s", {"trip_id": op["trip_id"]}, trip["name"]
        elif action == "set_place":
            parts = []
            if op.get("location_acquired"):
                parts.append("location_acquired = %(location_acquired)s")
                extra["location_acquired"] = op["location_acquired"]
            if op.get("latitude") is not None:
                parts.append("latitude = %(latitude)s, longitude = %(longitude)s")
                extra.update(latitude=op["latitude"], longitude=op["longitude"])
            sets = ", ".join(parts)
        if not sets:
            raise BulkError("That action isn't supported.")

        done = c.execute(
            f"UPDATE items SET {sets}, updated_at = now() "
            "WHERE collection_id = %(cid)s AND id = ANY(%(ids)s::bigint[])",
            {**params, **extra},
        ).rowcount
        return Outcome(done, detail=detail)
