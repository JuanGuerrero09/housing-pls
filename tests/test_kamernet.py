"""Tests unitarios offline para scrapers/kamernet.py usando fixtures locales."""

from pathlib import Path

import httpx
import pytest

from filters import FilterConfig, RelevantSite, evaluate_listing
from notifier import format_listing_message
from scrapers.kamernet import (
    KamernetScraper,
    build_fallback_detail_url,
    city_to_slug,
    parse_availability_response,
    parse_detail_html,
    parse_search_html,
    summary_to_listing,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def search_html() -> str:
    return (FIXTURES_DIR / "kamernet_search.html").read_text(encoding="utf-8")


@pytest.fixture
def detail_html() -> str:
    return (FIXTURES_DIR / "kamernet_detail.html").read_text(encoding="utf-8")


def test_city_to_slug_normalizes_aliases_and_spaces() -> None:
    assert city_to_slug("Delft") == "delft"
    assert city_to_slug("The Hague") == "den-haag"
    assert city_to_slug("Den Haag") == "den-haag"
    assert city_to_slug("Alphen aan den Rijn") == "alphen-aan-den-rijn"


def test_parse_search_html_merges_listings_and_top_ads(search_html: str) -> None:
    summaries = parse_search_html(search_html)
    ids = [item["listingId"] for item in summaries]
    assert ids == [2422302, 2422281, 2422526, 2420595]


def test_summary_to_listing_maps_room_apartment_and_studio(
    search_html: str,
) -> None:
    summaries = parse_search_html(search_html)
    listings = [
        listing
        for item in summaries
        if (listing := summary_to_listing(item)) is not None
    ]

    assert [item.id for item in listings] == [
        "kamernet-2422302",
        "kamernet-2422281",
        "kamernet-2422526",
        "kamernet-2420595",
    ]
    assert listings[0].property_type == "room"
    assert listings[0].available_from == "2027-02-01"
    assert (
        listings[0].url
        == "https://kamernet.nl/en/for-rent/room-delft/phoenixstraat/room-2422302"
    )
    assert listings[2].property_type == "apartment"
    assert (
        listings[2].url
        == "https://kamernet.nl/en/for-rent/apartment-rotterdam/bierstraat/apartment-2422526"
    )
    assert listings[3].property_type == "studio"
    assert (
        listings[3].url
        == "https://kamernet.nl/en/for-rent/studio-den-haag/wateringsestraat/studio-2420595"
    )


def test_detail_enrichment_injects_gender_and_language_tags_for_filters(
    search_html: str,
    detail_html: str,
) -> None:
    summaries = parse_search_html(search_html)
    target_summary = next(item for item in summaries if item["listingId"] == 2422281)
    details = parse_detail_html(detail_html)

    listing = summary_to_listing(target_summary, details=details)
    assert listing is not None
    assert listing.title == "Student house looking for female roommate"
    assert listing.registration is True
    assert listing.latitude == pytest.approx(51.98934)
    assert listing.longitude == pytest.approx(4.343613)
    assert listing.published_at == "2026-12-01 10:17"
    assert "[Kamernet: female only]" in listing.description
    assert "[Kamernet: dutch only]" in listing.description

    site = RelevantSite(name="IHE Delft", latitude=52.0086, longitude=4.3568)
    message = format_listing_message(listing, relevant_site=site)
    assert "Distancia a IHE Delft:" in message
    assert "km" in message
    assert "Publicado: 2026-12-01 10:17" in message

    cfg = FilterConfig.from_dict({"cities": ["Delft"]})
    is_valid, reason = evaluate_listing(listing, cfg)
    assert not is_valid
    assert reason == "excluded_keyword:female only"


def test_kamernet_scraper_fetches_details_only_for_candidates(
    search_html: str,
    detail_html: str,
) -> None:
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested_urls.append(url)
        if request.url.path.endswith("/properties-delft"):
            return httpx.Response(200, text=search_html)
        if request.url.path.endswith("/room-2422281"):
            return httpx.Response(200, text=detail_html)
        if request.url.path.endswith("/room-2422302"):
            return httpx.Response(500, text="Server error")
        return httpx.Response(404, text="Not found")

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        scraper = KamernetScraper(
            cities=["Delft"],
            max_prices={"room": 700.0, "studio": 1000.0},
            client=client,
        )
        listings = scraper.fetch_listings()

    # Solo consulta búsqueda de Delft (con radius=1, searchCategories=1,4 y pageNo=1)
    # + detalle de los 2 rooms en Delft <= 700 €.
    assert requested_urls == [
        "https://kamernet.nl/en/for-rent/properties-delft"
        "?radius=1&searchCategories=1%2C4&pageNo=1",
        "https://kamernet.nl/en/for-rent/room-delft/phoenixstraat/room-2422302",
        "https://kamernet.nl/en/for-rent/room-delft/van-hasseltlaan/room-2422281",
    ]
    by_id = {item.id: item for item in listings}
    assert set(by_id) == {"kamernet-2422302", "kamernet-2422281", "kamernet-2420595"}
    # El 2422302 devolvió 500 en detalle -> cae al resumen sin romper el scraper.
    assert by_id["kamernet-2422302"].title == "Room - Phoenixstraat, Delft"
    # El 2422281 sí se enriqueció con título y registro del detalle.
    assert by_id["kamernet-2422281"].registration is True


def test_build_fallback_detail_url_extracts_numeric_id() -> None:
    assert (
        build_fallback_detail_url("kamernet-2374454")
        == "https://kamernet.nl/en/for-rent/room-nl/listing/room-2374454"
    )
    assert build_fallback_detail_url("mock-1") is None


def test_parse_availability_response_handles_active_inactive_and_errors() -> None:
    assert parse_availability_response(404, "not found").available is False
    assert parse_availability_response(410, "gone").available is False
    assert parse_availability_response(500, "server error").available is None
    no_data = parse_availability_response(200, "<html>no next data</html>")
    assert no_data.available is None

    null_details_html = (
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"pageProps":{"hasError404":false,"targetPageProps":{"listingDetails":null}}}}'
        "</script>"
    )
    assert parse_availability_response(200, null_details_html).available is False

    inactive_html = (
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"pageProps":{"targetPageProps":{"listingDetails":{"isActive":false}}}}}'
        "</script>"
    )
    assert parse_availability_response(200, inactive_html).available is False

    active_html = (
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"pageProps":{"targetPageProps":{"listingDetails":{'
        '"listingId":2342113,"listingTypeId":1,"englishTitle":" Quiet room ",'
        '"computedCityName":"Den Haag","citySlug":"den-haag",'
        '"streetSlug":"soesterbergstraat","totalRentalPrice":650,'
        '"isActive":true,"isBlocked":false}}}}}'
        "</script>"
    )
    active = parse_availability_response(200, active_html)
    assert active.available is True
    assert active.title == "Quiet room"
    assert active.city == "Den Haag"
    assert active.price == 650.0
    assert active.property_type == "room"
    assert (
        active.url
        == "https://kamernet.nl/en/for-rent/room-den-haag/soesterbergstraat/room-2342113"
    )


def test_kamernet_scraper_check_availability_legacy_and_errors() -> None:
    active_html = (
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"pageProps":{"targetPageProps":{"listingDetails":{'
        '"listingId":2342113,"listingTypeId":1,"englishTitle":"Quiet room",'
        '"computedCityName":"Den Haag","citySlug":"den-haag",'
        '"streetSlug":"soesterbergstraat","totalRentalPrice":650,'
        '"isActive":true,"isBlocked":false}}}}}'
        "</script>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/room-2374454"):
            return httpx.Response(404, text="Not Found")
        if request.url.path.endswith("/room-2342113"):
            return httpx.Response(200, text=active_html)
        if request.url.path.endswith("/room-2422302"):
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(404)

    items = {
        "kamernet-2374454": {"status": "unreviewed"},  # legada sin URL
        "kamernet-2342113": {"status": "unreviewed"},  # legada aún viva
        "kamernet-2422302": {
            "status": "pending",
            "url": "https://kamernet.nl/en/for-rent/room-delft/phoenixstraat/room-2422302",
        },
        "other-1": {"status": "unreviewed"},  # de otro portal, se ignora
    }

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        scraper = KamernetScraper(client=client)
        results = scraper.check_availability(items)

    assert set(results) == {
        "kamernet-2374454",
        "kamernet-2342113",
        "kamernet-2422302",
    }
    assert results["kamernet-2374454"].available is False
    assert results["kamernet-2342113"].available is True
    assert results["kamernet-2342113"].title == "Quiet room"
    assert results["kamernet-2422302"].available is None


def test_apartment_bedrooms_extracted_from_details_or_title() -> None:
    summary = {
        "listingId": 2427993,
        "listingType": 2,
        "street": "Aarnout Drostlaan",
        "streetSlug": "aarnout-drostlaan",
        "city": "Den Haag",
        "citySlug": "den-haag",
        "totalRentalPrice": 1650,
        "availabilityStartDate": "2027-02-01T00:00:00",
        "availabilityEndDate": "2027-09-15T00:00:00",
    }
    listing_from_field = summary_to_listing(
        summary,
        details={"numOfBedrooms": 2, "furnishingId": 4},
    )
    assert listing_from_field is not None
    assert listing_from_field.bedrooms == 2
    assert listing_from_field.furnished == "furnished"
    assert listing_from_field.available_until == "2027-09-15"

    listing_from_title = summary_to_listing(
        summary,
        details={
            "numOfBedrooms": None,
            "englishTitle": "Spacious 3-bedroom student apartment",
        },
    )
    assert listing_from_title is not None
    assert listing_from_title.bedrooms == 3


def test_kamernet_scraper_enables_apartments_in_search_categories() -> None:
    scraper = KamernetScraper(
        cities=["Delft"],
        max_prices={"room": 700.0, "studio": 1000.0, "apartment": 2400.0},
    )
    assert scraper.search_categories == "1,2,4"
