"""Tests unitarios offline para la orquestación en main.py."""

from pathlib import Path
from typing import Any

import pytest

import main
from notifier import TelegramAction, TelegramUpdatesResult
from scrapers.base import AvailabilityResult, BaseScraper, Listing
from storage import SeenState, load_state, save_state


class _StubScraper(BaseScraper):
    name = "kamernet"

    def __init__(
        self,
        listings: list[Listing] | None = None,
        availability: dict[str, AvailabilityResult] | None = None,
    ) -> None:
        self._listings = listings or []
        self._availability = availability or {}
        self.checked_ids: list[str] = []

    def fetch_listings(self) -> list[Listing]:
        return list(self._listings)

    def check_availability(
        self, items: dict[str, dict[str, Any]]
    ) -> dict[str, AvailabilityResult]:
        self.checked_ids.extend(sorted(items.keys()))
        return {
            lid: self._availability[lid] for lid in items if lid in self._availability
        }


def test_prune_unavailable_items_skips_scraped_and_backfills_live() -> None:
    state = SeenState(
        items={
            "kamernet-1": {"status": "unreviewed"},  # aparece en raw_listings
            "kamernet-2": {"status": "unreviewed"},  # legada aún viva
            "kamernet-3": {"status": "pending", "title": "Gone room"},  # caída 404
            "kamernet-4": {"status": "dismissed"},  # ya descartada, no se revisa
        }
    )
    scraper = _StubScraper(
        availability={
            "kamernet-2": AvailabilityResult(
                available=True,
                title="Backfilled Room",
                city="Delft",
                price=550.0,
                property_type="room",
                url="https://kamernet.nl/en/for-rent/room-delft/x/room-2",
            ),
            "kamernet-3": AvailabilityResult(available=False),
        }
    )

    removed, changed = main.prune_unavailable_items(
        state,
        [scraper],
        active_scraped_ids={"kamernet-1"},
    )

    # Solo consultó los activos que NO vinieron en el scrape actual.
    assert scraper.checked_ids == ["kamernet-2", "kamernet-3"]
    assert changed is True
    assert [item["id"] for item in removed] == ["kamernet-3"]
    assert removed[0]["previous_status"] == "pending"
    assert state.items["kamernet-3"]["status"] == "unavailable"
    assert state.items["kamernet-2"]["title"] == "Backfilled Room"
    assert state.items["kamernet-2"]["city"] == "Delft"


def test_run_applies_actions_in_order_prunes_and_sends_interactive_digest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "cities: [Delft]\n"
        "budgets:\n"
        "  room:\n"
        "    max_price: 700\n"
        "daily_digest:\n"
        "  enabled: false\n",
        encoding="utf-8",
    )
    seen_file = tmp_path / "seen.json"
    initial_state = SeenState(
        items={
            "kamernet-1": {
                "status": "unreviewed",
                "title": "Keep as pending",
                "city": "Delft",
                "price": 600.0,
                "url": "https://kamernet.nl/1",
            },
            "kamernet-2": {
                "status": "unreviewed",
                "title": "Dismiss in bulk",
                "city": "Delft",
                "price": 650.0,
                "url": "https://kamernet.nl/2",
            },
            "kamernet-3": {
                "status": "pending",
                "title": "Expired pending",
                "city": "Delft",
                "price": 620.0,
                "url": "https://kamernet.nl/3",
            },
        }
    )
    save_state(initial_state, seen_file)

    stub_scraper = _StubScraper(
        listings=[],
        availability={
            "kamernet-1": AvailabilityResult(available=True),
            "kamernet-3": AvailabilityResult(available=False),
        },
    )

    sent_messages: list[dict[str, Any]] = []

    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    monkeypatch.setattr(
        main, "resolve_telegram_credentials", lambda: ("fake-token", "999")
    )
    monkeypatch.setattr(main, "get_scrapers", lambda *_args, **_kw: [stub_scraper])
    monkeypatch.setattr(
        main,
        "process_telegram_updates",
        lambda *_args, **_kw: TelegramUpdatesResult(
            last_update_id=500,
            actions=[
                TelegramAction(
                    kind="status",
                    listing_id="kamernet-1",
                    status="pending",
                    message_id=10,
                ),
                TelegramAction(kind="bulk_dismiss_unreviewed", message_id=10),
            ],
            digest_requested=True,
        ),
    )
    monkeypatch.setattr(main, "sync_telegram_keyboards", lambda *_args, **_kw: 1)

    def fake_send(
        text: str,
        bot_token: str,
        chat_id: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        disable_web_page_preview: bool = False,
        client: Any = None,
        timeout: float = 10.0,
    ) -> None:
        sent_messages.append(
            {
                "text": text,
                "reply_markup": reply_markup,
                "disable_web_page_preview": disable_web_page_preview,
            }
        )

    monkeypatch.setattr(main, "send_telegram_message", fake_send)

    exit_code = main.run(config_path=config_file, seen_path=seen_file)
    assert exit_code == 0

    final_state = load_state(seen_file)
    assert final_state.last_update_id == 500
    # kamernet-1 pasó a pending antes del descarte en bloque, así que sobrevivió.
    assert final_state.items["kamernet-1"]["status"] == "pending"
    # kamernet-2 estaba unreviewed y fue descartado por la acción en bloque.
    assert final_state.items["kamernet-2"]["status"] == "dismissed"
    # kamernet-3 devolvió no disponible y fue marcado como unavailable.
    assert final_state.items["kamernet-3"]["status"] == "unavailable"

    # Se envió confirmación del descarte en bloque + resumen interactivo con botones.
    assert len(sent_messages) == 2
    assert "se descartaron <b>1</b> anuncios sin revisar" in sent_messages[0]["text"]
    assert "Keep as pending" in sent_messages[1]["text"]
    assert "Expired pending" in sent_messages[1]["text"]
    assert sent_messages[1]["disable_web_page_preview"] is True
    assert sent_messages[1]["reply_markup"] is not None


def test_run_review_and_cleanup_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "cities: [Delft]\ndaily_digest:\n  enabled: false\n",
        encoding="utf-8",
    )
    seen_file = tmp_path / "seen.json"
    save_state(
        SeenState(
            items={
                "kamernet-1": {
                    "status": "unreviewed",
                    "title": "Alive room",
                    "city": "Delft",
                    "price": 550.0,
                    "property_type": "room",
                    "url": "https://kamernet.nl/1",
                },
                "kamernet-2": {"status": "unreviewed"},
            }
        ),
        seen_file,
    )

    stub_scraper = _StubScraper(
        availability={
            "kamernet-1": AvailabilityResult(available=True),
            "kamernet-2": AvailabilityResult(available=False),
        }
    )
    sent_messages: list[dict[str, Any]] = []

    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    monkeypatch.setattr(main, "resolve_telegram_credentials", lambda: ("tok", "999"))
    monkeypatch.setattr(main, "get_scrapers", lambda *_args, **_kw: [stub_scraper])
    monkeypatch.setattr(
        main,
        "process_telegram_updates",
        lambda *_args, **_kw: TelegramUpdatesResult(
            last_update_id=600,
            review_requested=True,
            cleanup_requested=True,
        ),
    )

    def fake_send(
        text: str,
        bot_token: str,
        chat_id: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        disable_web_page_preview: bool = False,
        client: Any = None,
        timeout: float = 10.0,
    ) -> None:
        sent_messages.append({"text": text, "reply_markup": reply_markup})

    monkeypatch.setattr(main, "send_telegram_message", fake_send)

    assert main.run(config_path=config_file, seen_path=seen_file) == 0
    final_state = load_state(seen_file)
    assert final_state.items["kamernet-2"]["status"] == "unavailable"
    # Mensaje 1: respuesta de /limpiar. Mensaje 2: tarjeta individual de /revisar.
    assert len(sent_messages) == 2
    assert "se eliminaron <b>1</b>" in sent_messages[0]["text"]
    assert "Alive room" in sent_messages[1]["text"]
    assert sent_messages[1]["reply_markup"] is not None
    buttons = sent_messages[1]["reply_markup"]["inline_keyboard"][0]
    assert len(buttons) == 3


def test_run_does_not_mark_digest_sent_when_telegram_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "cities: [Delft]\ndaily_digest:\n  enabled: true\n  hour_utc: 0\n",
        encoding="utf-8",
    )
    seen_file = tmp_path / "seen.json"
    save_state(
        SeenState(
            items={
                "kamernet-1": {
                    "status": "unreviewed",
                    "title": "Alive room",
                    "city": "Delft",
                    "price": 550.0,
                    "url": "https://kamernet.nl/1",
                }
            }
        ),
        seen_file,
    )

    stub_scraper = _StubScraper(
        availability={"kamernet-1": AvailabilityResult(available=True)}
    )
    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    monkeypatch.setattr(main, "resolve_telegram_credentials", lambda: ("tok", "999"))
    monkeypatch.setattr(main, "get_scrapers", lambda *_args, **_kw: [stub_scraper])
    monkeypatch.setattr(
        main,
        "process_telegram_updates",
        lambda *_args, **_kw: TelegramUpdatesResult(),
    )

    def fail_send(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("Telegram temporary error")

    monkeypatch.setattr(main, "send_telegram_message", fail_send)

    assert main.run(config_path=config_file, seen_path=seen_file) == 0
    final_state = load_state(seen_file)
    assert final_state.last_digest_date is None


def test_run_deletes_message_on_read_button_and_skips_keyboard_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "cities: [Delft]\ndaily_digest:\n  enabled: false\n",
        encoding="utf-8",
    )
    seen_file = tmp_path / "seen.json"
    save_state(SeenState(), seen_file)

    deleted_ids: list[int] = []
    skipped_in_sync: list[set[int]] = []

    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    monkeypatch.setattr(main, "resolve_telegram_credentials", lambda: ("tok", "999"))
    monkeypatch.setattr(main, "get_scrapers", lambda *_args, **_kw: [_StubScraper()])
    monkeypatch.setattr(
        main,
        "process_telegram_updates",
        lambda *_args, **_kw: TelegramUpdatesResult(
            last_update_id=700,
            actions=[TelegramAction(kind="delete_message", message_id=42)],
        ),
    )
    monkeypatch.setattr(
        main,
        "delete_telegram_message",
        lambda _t, _c, mid, **_kw: deleted_ids.append(mid) or True,
    )
    monkeypatch.setattr(
        main,
        "sync_telegram_keyboards",
        lambda *_args, **kw: (
            skipped_in_sync.append(kw.get("skip_message_ids") or set()) or 0
        ),
    )

    assert main.run(config_path=config_file, seen_path=seen_file) == 0
    assert deleted_ids == [42]
    assert skipped_in_sync == [{42}]
