"""Tests unitarios para el módulo storage.py (persistencia en seen.json)."""

import json
from pathlib import Path

import pytest

from scrapers.base import Listing
from storage import filter_new_listings, load_seen, save_seen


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
