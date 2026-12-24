"""Tests unitarios para el módulo storage.py (persistencia en seen.json)."""

import json
from pathlib import Path

import pytest

from scrapers.base import Listing
from storage import (
    SeenState,
    filter_new_listings,
    load_seen,
    load_state,
    save_seen,
    save_state,
)


def _make_listing(listing_id: str) -> Listing:
    return Listing(
        id=listing_id,
        title=f"Listing {listing_id}",
        price=600.0,
        property_type="room",
        city="Delft",
        url=f"https://example.com/{listing_id}",
        source="test",
    )


def test_load_seen_returns_empty_set_when_file_missing(tmp_path: Path) -> None:
    missing = tmp_path / "seen.json"
    assert load_seen(missing) == set()


def test_load_seen_returns_empty_set_when_file_empty(tmp_path: Path) -> None:
    empty_file = tmp_path / "seen.json"
    empty_file.write_text("   \n", encoding="utf-8")
    assert load_seen(empty_file) == set()


def test_load_seen_raises_on_invalid_structure(tmp_path: Path) -> None:
    bad_file = tmp_path / "seen.json"
    bad_file.write_text(json.dumps({"not": "a list"}), encoding="utf-8")
    with pytest.raises(ValueError, match="Formato inválido"):
        load_seen(bad_file)


def test_save_and_load_seen_roundtrip_is_sorted(tmp_path: Path) -> None:
    seen_file = tmp_path / "nested" / "seen.json"
    ids = {"room-c", "room-a", "room-b"}

    save_seen(ids, seen_file)

    raw_list = json.loads(seen_file.read_text(encoding="utf-8"))
    assert raw_list == ["room-a", "room-b", "room-c"]
    assert load_seen(seen_file) == ids


def test_filter_new_listings_excludes_seen_and_deduplicates_batch() -> None:
    listings = [
        _make_listing("id-1"),
        _make_listing("id-2"),
        _make_listing("id-2"),
        _make_listing("id-3"),
    ]
    seen_ids = {"id-1"}

    result = filter_new_listings(listings, seen_ids)
    assert [item.id for item in result] == ["id-2", "id-3"]


def test_load_state_migrates_legacy_list_format(tmp_path: Path) -> None:
    seen_file = tmp_path / "seen.json"
    seen_file.write_text(json.dumps(["id-1", "id-2"]), encoding="utf-8")

    state = load_state(seen_file)
    assert state.seen_ids == {"id-1", "id-2"}
    assert state.items["id-1"]["status"] == "unreviewed"


def test_seen_state_records_updates_and_persists_statuses(tmp_path: Path) -> None:
    seen_file = tmp_path / "seen.json"
    state = SeenState()
    state.record_listings([_make_listing("id-1"), _make_listing("id-2")])
    assert state.set_status("id-1", "pending")
    assert state.set_status("id-2", "dismissed")
    state.last_update_id = 42
    state.last_digest_date = "2026-12-01"

    save_state(state, seen_file)
    reloaded = load_state(seen_file)

    assert reloaded.last_update_id == 42
    assert reloaded.last_digest_date == "2026-12-01"
    assert [item["id"] for item in reloaded.get_by_status("pending")] == ["id-1"]
    assert [item["id"] for item in reloaded.get_by_status("dismissed")] == ["id-2"]
    assert reloaded.get_by_status("unreviewed") == []


def test_seen_state_marks_unavailable_and_excludes_from_active(tmp_path: Path) -> None:
    seen_file = tmp_path / "seen.json"
    state = SeenState()
    state.record_listings(
        [_make_listing("id-1"), _make_listing("id-2"), _make_listing("id-3")]
    )
    state.set_status("id-1", "pending")
    state.set_status("id-3", "dismissed")

    removed = state.mark_unavailable(["id-1", "id-2", "id-3", "id-missing"])
    assert [item["id"] for item in removed] == ["id-1", "id-2"]
    assert removed[0]["previous_status"] == "pending"
    assert removed[1]["previous_status"] == "unreviewed"
    assert state.get_active_items() == {}
    assert state.items["id-3"]["status"] == "dismissed"

    save_state(state, seen_file)
    reloaded = load_state(seen_file)
    assert reloaded.items["id-1"]["status"] == "unavailable"
    assert reloaded.items["id-2"]["status"] == "unavailable"
    assert reloaded.seen_ids == {"id-1", "id-2", "id-3"}


def test_seen_state_dismiss_all_unreviewed_preserves_pending() -> None:
    state = SeenState()
    state.record_listings([_make_listing("id-1"), _make_listing("id-2")])
    state.set_status("id-1", "pending")

    dismissed = state.dismiss_all_unreviewed()
    assert dismissed == ["id-2"]
    assert state.items["id-1"]["status"] == "pending"
    assert state.items["id-2"]["status"] == "dismissed"


def test_seen_state_backfill_metadata_repairs_legacy_entries() -> None:
    state = SeenState(items={"id-1": {"status": "unreviewed"}})
    assert state.backfill_from_listings([_make_listing("id-1")]) is True
    assert state.items["id-1"]["title"] == "Listing id-1"
    assert state.items["id-1"]["city"] == "Delft"
    assert state.items["id-1"]["price"] == 600.0
    assert state.items["id-1"]["url"] == "https://example.com/id-1"
    # Una segunda llamada con datos ya completos no marca cambios.
    assert state.backfill_from_listings([_make_listing("id-1")]) is False
