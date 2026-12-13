"""List: every item as a detailed table (no images), with select-and-apply bulk edits.

Anyone in the collection can view the list; editors and owners can change items in bulk,
and only owners can delete in bulk. Costs are only included when the URL has ?show=cost.
"""
from math import ceil

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from .. import bulk_repository as bulk_repo, images, repository as repo, trip_repository as trip_repo
from ..bulk import ACTIONS, BulkError, parse_bulk
from ..permissions import collection_access

bp = Blueprint("itemlist", __name__)


def _cid() -> int:
    return g.collection["id"]


def _clean(f: dict) -> dict:
    """Drop empty and default values so redirects keep tidy URLs."""
    return {k: v for k, v in f.items() if v not in (None, "") and not (k == "sort" and v == "added") and not (k == "page" and v == 1)}


def _filters(source, prefix: str = "") -> dict:
    """The list's filters from a query string, or from a form whose fields carry a prefix (f_)."""
    get = lambda name: str(source.get(prefix + name, "")).strip()
    trip = get("trip")
    return {
        "q": get("q"), "tag": get("tag"), "trip": int(trip) if trip.isdigit() else None,
        "sort": get("sort") or "added", "show": "cost" if "cost" in get("show").split(",") else None,
        "page": max(int(get("page")), 1) if get("page").isdigit() else 1,
    }


@bp.get("/")
@collection_access("viewer")
def index():
    f = _filters(request.args)
    per_page = current_app.config["LIST_PER_PAGE"]
    items, total = repo.list_items(_cid(), f["q"], f["tag"], f["trip"], f["sort"], f["page"], per_page)
    return render_template(
        "itemlist.html", items=items, total=total, search=f["q"], tag=f["tag"], trip=f["trip"],
        sort=f["sort"], show=f["show"], page=f["page"], pages=max(ceil(total / per_page), 1),
        tags=repo.list_tags(_cid()), trips=trip_repo.list_trips(_cid()),
        actions={k: v for k, v in ACTIONS.items() if k != "delete" or g.role == "owner"},
    )


def _target_ids(f: dict) -> list[int]:
    """The items to change: the ticked rows, or everything matching the filters."""
    limit = current_app.config["MAX_BULK_ITEMS"]
    if request.form.get("scope") == "filtered":
        ids = repo.matching_ids(_cid(), f["q"], f["tag"], f["trip"], limit + 1)
        expected = request.form.get("expected_count", type=int)
        if len(ids) > limit:
            raise BulkError(f"That's more than {limit:,} items. Narrow the filters and try again.")
        if expected != len(ids):
            raise BulkError(f"The number of matching items changed (it was {expected}, now {len(ids)}). "
                            "Nothing was changed. Review the list and try again.")
        return ids
    ids = [int(v) for v in request.form.getlist("ids") if v.isdigit()][:limit]
    if not ids:
        raise BulkError("Select at least one item first.")
    return ids


def _plural(n: int, word: str = "item") -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _summary(op: dict, outcome: bulk_repo.Outcome) -> str:
    n, items = outcome.affected, _plural(outcome.affected)
    action = op["action"]
    if n == 0:
        return {"add_tags": "All the selected items already had those tags.",
                "remove_tags": "None of the selected items had those tags."}.get(
                    action, "Those items no longer exist, so nothing was changed.")
    return {
        "set_trip": f"Moved {items} to {outcome.detail}.",
        "add_tags": f"Added {', '.join(op.get('tags', []))} to {items}.",
        "remove_tags": f"Removed {', '.join(op.get('tags', []))} from {items}.",
        "set_date": f"Set the date acquired on {items}.",
        "clear_date": f"Cleared the date acquired on {items}.",
        "set_place": f"Updated the location on {items}.",
        "clear_pin": f"Removed the map pin from {items}.",
        "set_cost": f"Set the cost on {items}.",
        "clear_cost": f"Cleared the cost on {items}.",
        "delete": f"Deleted {items}.",
    }[action]


@bp.post("/bulk")
@collection_access("editor")
def bulk():
    f = _filters(request.form, prefix="f_")
    try:
        op = parse_bulk(request.form)
        if op["action"] == "delete" and g.role != "owner":
            abort(403)
        outcome = bulk_repo.apply(_cid(), _target_ids(f), op)
    except BulkError as exc:
        flash(str(exc), "error")
        return redirect(url_for("itemlist.index", **_clean(f)))

    for name in outcome.files:          # only after the database change has committed
        images.delete_image(name)
    flash(_summary(op, outcome), "success")
    if op["action"] == "delete":
        f["page"] = 1
    return redirect(url_for("itemlist.index", **_clean(f)))
