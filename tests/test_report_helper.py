"""Tests unitarios offline para report_helper.py."""

import json
from pathlib import Path

import httpx

from report_helper import (
    fetch_active_report_payload,
    send_report_messages,
    split_telegram_html,
)
from scrapers.kamernet import KamernetScraper
from storage import SeenState, save_state


def test_split_telegram_html_respects_max_length() -> None:
    text = ("Bloque de texto largo.\n\n" * 10).strip()
    parts = split_telegram_html(text, max_length=60)
    assert len(parts) > 1
    assert all(len(part) <= 60 for part in parts)


def test_fetch_active_report_payload_computes_distance_and_drops_404(
    tmp_path: Path,
) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "cities: [Delft]\n"
        "relevant_site:\n"
        "  name: IHE Delft\n"
        "  latitude: 52.0086\n"
        "  longitude: 4.3568\n",
        encoding="utf-8",
    )
    seen_file = tmp_path / "seen.json"
    save_state(
        SeenState(
            items={
                "kamernet-100": {
                    "status": "unreviewed",
                    "url": "https://kamernet.nl/en/for-rent/room-delft/x/room-100",
                },
                "kamernet-200": {
                    "status": "unreviewed",
                    "url": "https://kamernet.nl/en/for-rent/room-delft/x/room-200",
                },
            }
        ),
        seen_file,
    )

    active_html = (
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"pageProps":{"targetPageProps":{"listingDetails":{'
        '"listingId":200,"listingTypeId":1,"englishTitle":"Sunny room",'
        '"englishDescription":"Nice student house near TU Delft.",'
        '"computedCityName":"Delft","citySlug":"delft","streetSlug":"x",'
        '"totalRentalPrice":580,"furnishingId":4,"isActive":true,"isBlocked":false,'
        '"postalCodeLat":51.999,"postalCodeLong":4.356,'
        '"availabilityStartDate":"2027-02-01T00:00:00"}}}}}'
        "</script>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/room-200"):
            return httpx.Response(200, text=active_html)
        return httpx.Response(404, text="Not found")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        scraper = KamernetScraper(cities=["Delft"], client=client)
        payload = fetch_active_report_payload(
            config_path=config_file,
            seen_path=seen_file,
            scraper=scraper,
        )

    assert payload["active_count"] == 1
    assert payload["unavailable_ids"] == ["kamernet-100"]
    item = payload["items"][0]
    assert item["id"] == "kamernet-200"
    assert item["furnished"] == "furnished"
    assert item["distance_km"] is not None
    assert 0.5 < item["distance_km"] < 2.0


def test_send_report_messages_attaches_delete_button() -> None:
    sent_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    entries = [
        {"text": "<b>Resumen</b>", "listing_id": None, "deletable": True},
        {"text": "<b>Tarjeta</b>", "listing_id": "kamernet-200", "deletable": True},
    ]

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        count = send_report_messages(
            entries,
            bot_token="tok",
            chat_id="999",
            client=client,
        )

    assert count == 2
    assert len(sent_payloads) == 2
    assert sent_payloads[0]["disable_web_page_preview"] is True
    kb0 = sent_payloads[0]["reply_markup"]
    kb1 = sent_payloads[1]["reply_markup"]
    assert isinstance(kb0, dict) and isinstance(kb1, dict)
    assert kb0["inline_keyboard"][0][0]["callback_data"] == "delete:msg"
    assert (
        kb1["inline_keyboard"][0][0]["callback_data"] == "status:dismissed:kamernet-200"
    )
    assert kb1["inline_keyboard"][1][0]["callback_data"] == "delete:msg"
