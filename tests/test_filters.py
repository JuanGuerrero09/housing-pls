"""Tests unitarios para el módulo filters.py usando fixtures locales."""

import json
from pathlib import Path

import pytest
import yaml

from filters import (
    FilterConfig,
    RelevantSite,
    evaluate_listing,
    filter_listings,
    haversine_km,
    matches_filters,
)
from scrapers.base import Listing

FIXTURES_DIR = Path(__file__).parent / "fixtures"
ROOT_CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"


@pytest.fixture
def filter_config() -> FilterConfig:
    with ROOT_CONFIG_PATH.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    return FilterConfig.from_dict(raw)


@pytest.fixture
def fixture_listings() -> dict[str, Listing]:
    raw_items = json.loads((FIXTURES_DIR / "listings.json").read_text(encoding="utf-8"))
    return {item["id"]: Listing(**item) for item in raw_items}


def test_filter_listings_selects_only_valid_entries(
    fixture_listings: dict[str, Listing],
    filter_config: FilterConfig,
) -> None:
    result = filter_listings(list(fixture_listings.values()), filter_config)
    result_ids = {listing.id for listing in result}
    assert result_ids == {
        "valid-room-delft",
        "valid-room-boundary-700",
        "valid-studio-with-reg",
    }


def test_room_budget_boundary(
    fixture_listings: dict[str, Listing],
    filter_config: FilterConfig,
) -> None:
    assert matches_filters(fixture_listings["valid-room-boundary-700"], filter_config)

    is_valid, reason = evaluate_listing(
        fixture_listings["overpriced-room"], filter_config
    )
    assert not is_valid
    assert reason is not None
    assert reason.startswith("price_out_of_budget")


def test_studio_requires_registration_and_respects_1000_cap(
    fixture_listings: dict[str, Listing],
    filter_config: FilterConfig,
) -> None:
    assert matches_filters(fixture_listings["valid-studio-with-reg"], filter_config)

    valid_no_reg, reason_no_reg = evaluate_listing(
        fixture_listings["studio-no-reg-bool"], filter_config
    )
    assert not valid_no_reg
    assert reason_no_reg == "registration_not_allowed"

    valid_unknown, reason_unknown = evaluate_listing(
        fixture_listings["studio-unknown-reg"], filter_config
    )
    assert not valid_unknown
    assert reason_unknown == "registration_required_for_type"

    valid_expensive, reason_expensive = evaluate_listing(
        fixture_listings["overpriced-studio"], filter_config
    )
    assert not valid_expensive
    assert reason_expensive is not None
    assert reason_expensive.startswith("price_out_of_budget")


def test_city_filtering(
    fixture_listings: dict[str, Listing],
    filter_config: FilterConfig,
) -> None:
    is_valid, reason = evaluate_listing(fixture_listings["wrong-city"], filter_config)
    assert not is_valid
    assert reason == "city_not_allowed:Utrecht"


@pytest.mark.parametrize(
    ("listing_id", "expected_keyword"),
    [
        ("excluded-female-only", "female only"),
        ("excluded-dutch-desc", "alleen nederlands"),
        ("excluded-geen-inschrijving", "geen inschrijving"),
    ],
)
def test_exclusion_keywords_english_and_dutch(
    fixture_listings: dict[str, Listing],
    filter_config: FilterConfig,
    listing_id: str,
    expected_keyword: str,
) -> None:
    is_valid, reason = evaluate_listing(fixture_listings[listing_id], filter_config)
    assert not is_valid
    assert reason == f"excluded_keyword:{expected_keyword}"


def test_dutch_speakers_only_keyword_is_excluded(filter_config: FilterConfig) -> None:
    listing = Listing(
        id="dutch-speakers-only",
        title="Room in Delft - Dutch speakers only",
        price=600.0,
        property_type="room",
        city="Delft",
        url="https://example.com/dutch-speakers-only",
        source="test",
        available_from="2027-02-01",
        registration=True,
    )
    is_valid, reason = evaluate_listing(listing, filter_config)
    assert not is_valid
    assert reason == "excluded_keyword:dutch speakers only"


def test_move_in_date_window(
    fixture_listings: dict[str, Listing],
    filter_config: FilterConfig,
) -> None:
    is_valid, reason = evaluate_listing(
        fixture_listings["date-too-late"], filter_config
    )
    assert not is_valid
    assert reason == "available_too_late:2027-09-01"


def test_haversine_and_optional_max_distance_filter() -> None:
    ihe_delft = RelevantSite(
        name="IHE Delft",
        latitude=52.0086,
        longitude=4.3568,
        max_distance_km=5.0,
    )
    # ~2.3 km al sur de IHE Delft (Van Hasseltlaan)
    near_room = Listing(
        id="near-room",
        title="Room near IHE",
        price=600.0,
        property_type="room",
        city="Delft",
        url="https://example.com/near",
        source="test",
        latitude=51.98934,
        longitude=4.343613,
    )
    # ~10 km (Den Haag centro)
    far_room = Listing(
        id="far-room",
        title="Room in Den Haag",
        price=600.0,
        property_type="room",
        city="Den Haag",
        url="https://example.com/far",
        source="test",
        latitude=52.0705,
        longitude=4.3007,
    )

    assert 2.0 < haversine_km(51.98934, 4.343613, 52.0086, 4.3568) < 2.6

    cfg = FilterConfig(cities=frozenset({"delft", "den haag"}), relevant_site=ihe_delft)
    assert matches_filters(near_room, cfg)
    is_valid, reason = evaluate_listing(far_room, cfg)
    assert not is_valid
    assert reason is not None
    assert reason.startswith("too_far:")


def test_apartment_budget_by_bedrooms_rules(filter_config: FilterConfig) -> None:
    def _apt(price: float, bedrooms: int | None) -> Listing:
        return Listing(
            id=f"apt-{price}-{bedrooms}",
            title="Shared apartment in Delft",
            price=price,
            property_type="apartment",
            city="Delft",
            url="https://example.com/apt",
            source="kamernet",
            available_from="2027-02-01",
            bedrooms=bedrooms,
        )

    assert matches_filters(_apt(1700.0, 2), filter_config)
    assert matches_filters(_apt(2400.0, 3), filter_config)
    assert matches_filters(_apt(2350.0, 4), filter_config)

    ok_2_high, reason_2_high = evaluate_listing(_apt(1750.0, 2), filter_config)
    assert not ok_2_high
    assert reason_2_high == "price_out_of_budget:1750.0>1700.0"

    ok_3_high, reason_3_high = evaluate_listing(_apt(2450.0, 3), filter_config)
    assert not ok_3_high
    assert reason_3_high == "price_out_of_budget:2450.0>2400.0"

    ok_1br, reason_1br = evaluate_listing(_apt(1200.0, 1), filter_config)
    assert not ok_1br
    assert reason_1br == "bedrooms_too_few:1<2"

    ok_unknown, reason_unknown = evaluate_listing(_apt(1600.0, None), filter_config)
    assert not ok_unknown
    assert reason_unknown == "bedrooms_unknown"
