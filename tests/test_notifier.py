"""Tests unitarios offline para notifier.py (botones inline, getUpdates y resumen)."""

import httpx

from notifier import (
    build_listing_keyboard,
    format_daily_digest,
    process_telegram_updates,
)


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
