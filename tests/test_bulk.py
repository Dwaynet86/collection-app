"""List page and bulk edit: validation, permissions, request handling (database layer stubbed)."""
import re
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from werkzeug.datastructures import MultiDict

from app.bulk import BulkError, parse_bulk
from app.bulk_repository import Outcome
from tests.conftest import ITEM


# ---- validation ---------------------------------------------------------------------

def op(**form):
    return parse_bulk(MultiDict(form))


def test_unknown_or_missing_action_is_rejected():
    for form in ({}, {"action": "drop_table"}):
        with pytest.raises(BulkError):
            op(**form)


def test_set_trip_needs_a_numeric_id():
    assert op(action="set_trip", trip_id="7") == {"action": "set_trip", "trip_id": 7}
    for bad in ("", "x", "-1", "1;DROP"):
        with pytest.raises(BulkError):
            op(action="set_trip", trip_id=bad)


def test_tags_are_normalised_and_required():
    assert op(action="add_tags", tags=" Red ,red, Big  Thing ")["tags"] == ["red", "big thing"]
    with pytest.raises(BulkError):
        op(action="remove_tags", tags=" , ")
    with pytest.raises(BulkError):
        op(action="add_tags", tags=",".join(f"t{i}" for i in range(21)))
    with pytest.raises(BulkError):
        op(action="add_tags", tags="x" * 41)


def test_date_must_be_valid_and_not_in_the_future():
    assert op(action="set_date", date_acquired="2024-03-04")["date_acquired"] == date(2024, 3, 4)
    for bad in ("", "nope", (date.today() + timedelta(days=1)).isoformat()):
        with pytest.raises(BulkError):
            op(action="set_date", date_acquired=bad)


def test_place_needs_text_or_a_pin_and_both_coordinates():
    assert op(action="set_place", location_acquired="  Lisbon  ")["location_acquired"] == "Lisbon"
    full = op(action="set_place", latitude="38.7", longitude="-9.1")
    assert (full["latitude"], full["longitude"], full["location_acquired"]) == (38.7, -9.1, None)
    for bad in ({}, {"latitude": "38"}, {"latitude": "95", "longitude": "0"}, {"location_acquired": "x" * 201}):
        with pytest.raises(BulkError):
            op(action="set_place", **bad)


def test_cost_parsing():
    assert op(action="set_cost", cost="$1,234.5")["cost"] == Decimal("1234.50")
    for bad in ("", "abc", "-3"):
        with pytest.raises(BulkError):
            op(action="set_cost", cost=bad)


def test_delete_needs_the_confirmation_word():
    assert op(action="delete", confirm=" delete ")["action"] == "delete"
    for bad in ("", "yes", "DELET"):
        with pytest.raises(BulkError):
            op(action="delete", confirm=bad)


def test_clear_actions_need_no_value():
    for action in ("clear_date", "clear_pin", "clear_cost"):
        assert op(action=action) == {"action": action}


# ---- the list page ---------------------------------------------------------------------

def test_list_shows_columns_without_images_and_hides_cost_by_default(client, login):
    login()
    html = client.get("/c/coins/list/").get_data(as_text=True)
    assert "item-table" in html and "<img" not in html.split("<main")[1]
    assert "Portugal 2024" in html and "Lisbon" in html and "$45.00" not in html
    assert 'class="num' not in html
    shown = client.get("/c/coins/list/?show=cost").get_data(as_text=True)
    assert "$45.00" in shown and "Hide cost" in shown
    assert "$45.00" not in client.get("/c/coins/list/?show=costly").get_data(as_text=True)


def test_viewers_can_read_the_list_but_not_select_or_change(client, login, stub):
    login(); stub["role"] = "viewer"
    html = client.get("/c/coins/list/").get_data(as_text=True)
    assert "item-table" in html and "row-check" not in html and "bulk-bar" not in html
    assert client.post("/c/coins/list/bulk", data={"action": "clear_cost", "ids": "1"}).status_code == 403


def test_editors_get_checkboxes_and_the_bar_but_no_delete_option(client, login, stub):
    login(); stub["role"] = "editor"
    html = client.get("/c/coins/list/").get_data(as_text=True)
    assert 'class="row-check"' in html and 'id="bulk-bar"' in html and 'id="bulk-confirm"' in html
    assert '<option value="set_trip">' in html and '<option value="delete">' not in html
    stub["role"] = "owner"
    assert '<option value="delete">' in client.get("/c/coins/list/").get_data(as_text=True)


def test_list_requires_login_and_membership(client, stub):
    assert client.get("/c/coins/list/").status_code == 302
    stub["role"] = None
    with client.session_transaction() as s:
        s["_user_id"] = "1"
    assert client.get("/c/coins/list/").status_code == 404


def test_gallery_and_nav_link_to_the_list(client, login):
    login()
    html = client.get("/c/coins/?q=a&tag=b").get_data(as_text=True)
    assert "View as list" in html and "/c/coins/list/?q=a&amp;tag=b" in html
    assert 'href="/c/coins/list/"' in html


# ---- applying a change ----------------------------------------------------------------------

@pytest.fixture
def apply_stub():
    with patch("app.bulk_repository.apply", return_value=Outcome(2)) as apply:
        yield apply


def post(client, **data):
    return client.post("/c/coins/list/bulk", data=MultiDict(data), follow_redirects=False)


def test_apply_to_ticked_rows_and_keep_filters_in_the_redirect(client, login, stub, apply_stub):
    login(); stub["role"] = "editor"
    r = post(client, action="set_cost", cost="12", ids=["1", "2", "x"], f_q="mug", f_tag="red", f_trip="2",
             f_sort="name", f_show="cost", f_page="3")
    assert r.status_code == 302
    assert r.headers["Location"] == "/c/coins/list/?q=mug&tag=red&trip=2&sort=name&show=cost&page=3"
    cid, ids, operation = apply_stub.call_args.args
    assert (cid, ids, operation["action"], operation["cost"]) == (10, [1, 2], "set_cost", Decimal("12.00"))
    assert b"Set the cost on 2 items" in client.get(r.headers["Location"]).data


def test_nothing_selected_changes_nothing(client, login, stub, apply_stub):
    login(); stub["role"] = "editor"
    r = client.post("/c/coins/list/bulk", data={"action": "clear_cost"}, follow_redirects=True)
    assert b"Select at least one item" in r.data
    apply_stub.assert_not_called()


def test_invalid_value_changes_nothing(client, login, stub, apply_stub):
    login(); stub["role"] = "editor"
    r = client.post("/c/coins/list/bulk", data={"action": "set_cost", "cost": "abc", "ids": "1"}, follow_redirects=True)
    assert b"number" in r.data
    apply_stub.assert_not_called()


def test_apply_to_all_matching_checks_the_count_the_user_saw(client, login, stub, apply_stub):
    login(); stub["role"] = "editor"
    with patch("app.repository.matching_ids", return_value=[4, 5, 6]) as mi:
        post(client, action="clear_cost", scope="filtered", expected_count="3", f_q="mug", f_tag="red", f_trip="2")
        mi.assert_called_once_with(10, "mug", "red", 2, 5001)
        assert apply_stub.call_args.args[1] == [4, 5, 6]
        apply_stub.reset_mock()
        r = client.post("/c/coins/list/bulk", data={"action": "clear_cost", "scope": "filtered", "expected_count": "2"},
                        follow_redirects=True)
    assert b"number of matching items changed" in r.data
    apply_stub.assert_not_called()


def test_too_many_matching_items_is_refused(client, login, stub, apply_stub):
    login(); stub["role"] = "editor"
    with patch("app.repository.matching_ids", return_value=list(range(5001))):
        r = client.post("/c/coins/list/bulk", data={"action": "clear_cost", "scope": "filtered", "expected_count": "5001"},
                        follow_redirects=True)
    assert b"5,000" in r.data
    apply_stub.assert_not_called()


def test_only_owners_can_delete_and_must_confirm(client, login, stub):
    login(); stub["role"] = "editor"
    with patch("app.bulk_repository.apply", return_value=Outcome(1, ["a.webp"])) as apply:
        assert post(client, action="delete", confirm="DELETE", ids="1").status_code == 403
        stub["role"] = "owner"
        r = client.post("/c/coins/list/bulk", data={"action": "delete", "ids": "1"}, follow_redirects=True)
        assert b"Type DELETE" in r.data
        apply.assert_not_called()
        with patch("app.images.delete_image") as delete_image:
            r = client.post("/c/coins/list/bulk", data={"action": "delete", "confirm": "DELETE", "ids": "1", "f_page": "4"})
        assert r.headers["Location"] == "/c/coins/list/"           # page is reset after deleting
        delete_image.assert_called_once_with("a.webp")


def test_image_files_are_kept_if_the_database_change_fails(client, login, stub):
    login(); stub["role"] = "owner"
    with patch("app.bulk_repository.apply", side_effect=BulkError("nope")), patch("app.images.delete_image") as delete_image:
        client.post("/c/coins/list/bulk", data={"action": "delete", "confirm": "DELETE", "ids": "1"})
    delete_image.assert_not_called()


def test_results_are_described_plainly(client, login, stub):
    login(); stub["role"] = "editor"
    cases = [
        ({"action": "add_tags", "tags": "red"}, Outcome(0), b"already had those tags"),
        ({"action": "remove_tags", "tags": "red"}, Outcome(0), b"None of the selected items had those tags"),
        ({"action": "set_trip", "trip_id": "2"}, Outcome(1, detail="Rome"), b"Moved 1 item to Rome"),
        ({"action": "add_tags", "tags": "red, big"}, Outcome(3), b"Added red, big to 3 items"),
        ({"action": "clear_pin"}, Outcome(0), b"no longer exist"),
    ]
    for data, outcome, expected in cases:
        with patch("app.bulk_repository.apply", return_value=outcome):
            r = client.post("/c/coins/list/bulk", data={**data, "ids": "1"}, follow_redirects=True)
        assert expected in r.data, expected


def test_front_end_has_no_html_string_building():
    from pathlib import Path
    text = (Path(__file__).parent.parent / "app/static/js/bulk.js").read_text()
    assert "innerHTML" not in text and "insertAdjacentHTML" not in text


def test_hidden_elements_stay_hidden_whatever_their_display_rule():
    """Regression: `dialog.dialog label { display: grid }` made the 'Type DELETE' box show for every action."""
    from pathlib import Path
    css = (Path(__file__).parent.parent / "app/static/css/style.css").read_text()
    assert "[hidden] { display: none !important; }" in css


def test_only_the_delete_action_asks_for_the_confirmation_word(client, login, stub):
    login(); stub["role"] = "owner"
    with patch("app.bulk_repository.apply", return_value=Outcome(2)):
        r = client.post("/c/coins/list/bulk", data={"action": "set_place", "location_acquired": "Lisbon", "ids": "1"},
                        follow_redirects=True)
    assert b"Updated the location on 2 items" in r.data and b"Type DELETE" not in r.data
