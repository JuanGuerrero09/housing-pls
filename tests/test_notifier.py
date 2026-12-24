"""Tests unitarios offline para notifier.py (botones inline, getUpdates y resumen)."""

import json

import httpx

from notifier import (
    TelegramAction,
    build_digest_messages,
    build_listing_keyboard,
    build_report_card_keyboard,
    build_updated_keyboard,
    delete_telegram_message,
    format_daily_digest,
    format_listing_message,
    format_stored_listing_card,
    process_telegram_updates,
    sync_telegram_keyboards,
)
from scrapers.base import Listing


def test_build_listing_keyboard_has_three_status_buttons() -> None:
    keyboard = build_listing_keyboard("kamernet-123")
    buttons = keyboard["inline_keyboard"][0]
    callbacks = [btn["callback_data"] for btn in buttons]
    assert callbacks == [
        "status:dismissed:kamernet-123",
        "status:pending:kamernet-123",
        "status:unreviewed:kamernet-123",
    ]


def test_format_daily_digest_groups_pending_and_unreviewed() -> None:
    assert format_daily_digest([], []) is None
    assert format_daily_digest([], [], include_empty_notice=True) is not None

    text = format_daily_digest(
        pending=[
            {
                "id": "kamernet-1",
                "title": "Room Delft",
                "city": "Delft",
                "price": 650,
                "url": "https://kamernet.nl/1",
            }
        ],
        unreviewed=[
            {
                "id": "kamernet-2",
                "title": "Studio Rijswijk",
                "city": "Rijswijk",
                "price": 950,
                "url": "https://kamernet.nl/2",
            }
        ],
    )
    assert text is not None
    assert "Pendientes de respuesta (1)" in text
    assert "Sin revisar (1)" in text
    assert "Room Delft" in text
    assert "Studio Rijswijk" in text


def test_process_telegram_updates_handles_callbacks_and_command() -> None:
    answered_ids: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": [
                        {
                            "update_id": 100,
                            "callback_query": {
                                "id": "cb-1",
                                "message": {"chat": {"id": 999}},
                                "data": "status:pending:kamernet-123",
                            },
                        },
                        {
                            "update_id": 101,
                            "callback_query": {
                                "id": "cb-other",
                                "message": {"chat": {"id": 777}},
                                "data": "status:dismissed:kamernet-123",
                            },
                        },
                        {
                            "update_id": 102,
                            "message": {
                                "chat": {"id": 999},
                                "text": "/pendientes",
                            },
                        },
                    ],
                },
            )
        if request.url.path.endswith("/answerCallbackQuery"):
            answered_ids.append("ok")
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = process_telegram_updates(
            "fake-token\n", " 999\n", last_update_id=99, client=client
        )

    assert result.last_update_id == 102
    # Ignoró el callback del chat 777 y conservó el del chat autorizado 999.
    assert result.status_changes == {"kamernet-123": "pending"}
    assert result.digest_requested is True
    assert len(answered_ids) == 1


def test_build_digest_messages_chunks_and_attaches_individual_buttons() -> None:
    unreviewed = [
        {
            "id": f"kamernet-{i}",
            "title": f"Room {i}",
            "city": "Delft",
            "price": 500 + i * 10,
            "url": f"https://kamernet.nl/{i}",
        }
        for i in range(1, 11)
    ]
    pending = [
        {
            "id": "kamernet-99",
            "title": "Pending Studio",
            "city": "Rijswijk",
            "price": 900,
            "url": "https://kamernet.nl/99",
        }
    ]
    removed = [
        {
            "id": "kamernet-old",
            "title": "Old Room",
            "previous_status": "pending",
        },
        {
            "id": "kamernet-dead",
            "title": "Dead Room",
            "previous_status": "unreviewed",
        },
    ]

    messages = build_digest_messages(
        pending=pending,
        unreviewed=unreviewed,
        removed_unavailable=removed,
        chunk_size=6,
    )

    # 1 mensaje de pendientes + 2 bloques de sin revisar (6 y 4).
    assert len(messages) == 3
    assert "Se eliminaron 2 anuncios" in messages[0].text
    assert "Pendientes que desaparecieron: Old Room" in messages[0].text
    assert "Pendientes de respuesta (1)" in messages[0].text
    assert messages[0].reply_markup is not None
    assert messages[0].reply_markup["inline_keyboard"][0][0]["callback_data"] == (
        "status:dismissed:kamernet-99"
    )

    # Bloque 1 de sin revisar: 6 filas individuales sin botón masivo todavía.
    assert "Sin revisar (1–6 de 10)" in messages[1].text
    assert messages[1].reply_markup is not None
    assert len(messages[1].reply_markup["inline_keyboard"]) == 6
    assert messages[1].reply_markup["inline_keyboard"][0][1]["callback_data"] == (
        "status:pending:kamernet-1"
    )

    # Bloque 2 (último) de sin revisar: 4 filas individuales + botón de descarte masivo.
    assert "Sin revisar (7–10 de 10)" in messages[2].text
    assert messages[2].reply_markup is not None
    kb_last = messages[2].reply_markup["inline_keyboard"]
    assert len(kb_last) == 5
    assert kb_last[-1][0]["callback_data"] == "bulk:dismiss_unreviewed"


def test_process_telegram_updates_parses_bulk_and_new_commands() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": [
                        {
                            "update_id": 200,
                            "callback_query": {
                                "id": "cb-1",
                                "message": {"message_id": 50, "chat": {"id": 999}},
                                "data": "status:pending:kamernet-1",
                            },
                        },
                        {
                            "update_id": 201,
                            "callback_query": {
                                "id": "cb-2",
                                "message": {"message_id": 50, "chat": {"id": 999}},
                                "data": "bulk:dismiss_unreviewed",
                            },
                        },
                        {
                            "update_id": 202,
                            "message": {
                                "chat": {"id": 999},
                                "text": "/revisar@DelftBot",
                            },
                        },
                        {
                            "update_id": 203,
                            "message": {"chat": {"id": 999}, "text": "/limpiar"},
                        },
                        {
                            "update_id": 204,
                            "message": {"chat": {"id": 999}, "text": "/ayuda"},
                        },
                    ],
                },
            )
        if request.url.path.endswith("/answerCallbackQuery"):
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = process_telegram_updates("tok", "999", client=client)

    assert [a.kind for a in result.actions] == ["status", "bulk_dismiss_unreviewed"]
    assert result.actions[0].listing_id == "kamernet-1"
    assert result.actions[0].message_id == 50
    assert result.review_requested is True
    assert result.cleanup_requested is True
    assert result.help_requested is True


def test_build_updated_keyboard_and_sync_telegram_keyboards() -> None:
    digest_msgs = build_digest_messages(
        pending=[],
        unreviewed=[
            {"id": "kamernet-1", "title": "Room 1", "city": "Delft", "price": 500},
            {"id": "kamernet-2", "title": "Room 2", "city": "Delft", "price": 550},
        ],
    )
    original_markup = digest_msgs[0].reply_markup
    assert original_markup is not None

    updated = build_updated_keyboard(
        original_markup,
        {"kamernet-1": "pending", "kamernet-2": "dismissed"},
        touched_ids={"kamernet-1"},
        bulk_dismissed=True,
    )
    assert updated is not None
    rows = updated["inline_keyboard"]
    assert rows[0][1]["text"] == "✓ #1 Pendiente"
    assert rows[1][0]["text"] == "✓ #2 Descartado"
    assert rows[1][1]["callback_data"] == "status:unreviewed:kamernet-2"
    assert rows[2][0]["text"] == "✓ Sin revisar descartados"
    assert rows[2][0]["callback_data"] == "noop"

    # Prueba editMessageReplyMarkup en sync_telegram_keyboards
    edited_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/editMessageReplyMarkup"):
            edited_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404)

    actions = [
        TelegramAction(
            kind="status",
            listing_id="kamernet-1",
            status="pending",
            message_id=77,
            reply_markup=original_markup,
        ),
        TelegramAction(
            kind="bulk_dismiss_unreviewed",
            message_id=77,
            reply_markup=original_markup,
        ),
    ]
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        count = sync_telegram_keyboards(
            "tok",
            "999",
            actions,
            {"kamernet-1": "pending", "kamernet-2": "dismissed"},
            client=client,
        )

    assert count == 1
    assert len(edited_payloads) == 1
    assert edited_payloads[0]["message_id"] == 77


def test_format_stored_listing_card_handles_complete_and_minimal_entries() -> None:
    full = format_stored_listing_card(
        {
            "id": "kamernet-1",
            "title": "Cozy room",
            "city": "Delft",
            "price": 600,
            "property_type": "room",
            "url": "https://kamernet.nl/1",
        }
    )
    assert "Cozy room" in full
    assert "€600/mes" in full
    assert "https://kamernet.nl/1" in full

    minimal = format_stored_listing_card({"id": "kamernet-legacy"})
    assert "kamernet-legacy" in minimal


def test_report_card_keyboard_and_delete_message_callback_and_fallback() -> None:
    kb = build_report_card_keyboard("kamernet-55")
    assert (
        kb["inline_keyboard"][0][0]["callback_data"] == "status:dismissed:kamernet-55"
    )
    assert kb["inline_keyboard"][1][0]["callback_data"] == "delete:msg"

    kb_header = build_report_card_keyboard()
    assert kb_header["inline_keyboard"] == [
        [{"text": "✅ Leído (borrar)", "callback_data": "delete:msg"}]
    ]

    called_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_paths.append(request.url.path)
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": [
                        {
                            "update_id": 300,
                            "callback_query": {
                                "id": "cb-del",
                                "message": {"message_id": 88, "chat": {"id": 999}},
                                "data": "delete:msg",
                            },
                        }
                    ],
                },
            )
        if request.url.path.endswith("/answerCallbackQuery"):
            return httpx.Response(200, json={"ok": True, "result": True})
        if request.url.path.endswith("/deleteMessage"):
            # Simula mensaje con más de 48h -> dispara fallback editMessageText.
            return httpx.Response(
                400, json={"ok": False, "description": "message can't be deleted"}
            )
        if request.url.path.endswith("/editMessageText"):
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        updates = process_telegram_updates("tok", "999", client=client)
        assert len(updates.actions) == 1
        assert updates.actions[0].kind == "delete_message"
        assert updates.actions[0].message_id == 88

        ok = delete_telegram_message("tok", "999", 88, client=client)
        assert ok is True

    assert any(path.endswith("/deleteMessage") for path in called_paths)
    assert any(path.endswith("/editMessageText") for path in called_paths)


def test_format_listing_message_shows_bedrooms_furnished_and_end_date() -> None:
    apt = Listing(
        id="kamernet-999",
        title="2BR Apartment Delft",
        price=1650.0,
        property_type="apartment",
        city="Delft",
        url="https://kamernet.nl/999",
        source="kamernet",
        available_from="2027-02-01",
        available_until="2027-09-15",
        bedrooms=2,
        furnished="furnished",
    )
    msg = format_listing_message(apt)
    assert "Dormitorios: <b>2</b>" in msg
    assert "Mobiliario: Amueblado" in msg
    assert "2027-02-01 (hasta 2027-09-15)" in msg
