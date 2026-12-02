"""Envío de alertas, botones de estado y resumen diario en Telegram vía httpx."""

import html
import logging
import os
from dataclasses import dataclass, field
from typing import Any

import httpx

from filters import RelevantSite, haversine_km
from scrapers.base import Listing

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"

STATUS_LABELS: dict[str, str] = {
    "dismissed": "Descartado ❌",
    "pending": "Pendiente de respuesta ⏳",
    "unreviewed": "Sin revisar 🔁",
}


@dataclass
class TelegramUpdatesResult:
    """Resultado de procesar botones y comandos pendientes en Telegram."""

    last_update_id: int | None = None
    status_changes: dict[str, str] = field(default_factory=dict)
    digest_requested: bool = False


def build_listing_keyboard(listing_id: str) -> dict[str, Any]:
    """Construye los 3 botones inline de estado para un anuncio."""
    return {
        "inline_keyboard": [
            [
                {
                    "text": "❌ Descartar",
                    "callback_data": f"status:dismissed:{listing_id}",
                },
                {
                    "text": "⏳ Pendiente",
                    "callback_data": f"status:pending:{listing_id}",
                },
                {
                    "text": "🔁 Revisar luego",
                    "callback_data": f"status:unreviewed:{listing_id}",
                },
            ]
        ]
    }


def format_listing_message(
    listing: Listing,
    *,
    relevant_site: RelevantSite | None = None,
) -> str:
    """Formatea un anuncio en HTML seguro para la API de Telegram."""
    title = html.escape(listing.title)
    city = html.escape(listing.city)
    source = html.escape(listing.source)
    prop_type = html.escape(listing.property_type.capitalize())
    url = html.escape(listing.url, quote=True)
    available = html.escape(listing.available_from or "No especificada")

    if listing.registration is True:
        registration_label = "Sí"
    elif listing.registration is False:
        registration_label = "No"
    else:
        registration_label = "No especificado"

    lines = [
        f"🏠 <b>{title}</b>",
        f"💶 Precio: <b>€{listing.price:.0f}/mes</b>",
        f"🏷️ Tipo: {prop_type} | 📍 Ciudad: {city}",
    ]

    if (
        relevant_site is not None
        and listing.latitude is not None
        and listing.longitude is not None
    ):
        distance_km = haversine_km(
            listing.latitude,
            listing.longitude,
            relevant_site.latitude,
            relevant_site.longitude,
        )
        site_name = html.escape(relevant_site.name)
        lines.append(f"📏 Distancia a {site_name}: <b>{distance_km:.1f} km</b>")

    lines.extend(
        [
            f"📅 Disponible: {available}",
            f"🕒 Publicado: {html.escape(listing.published_at or 'No especificada')}",
            f"📝 Registro municipal: {registration_label}",
            f"🔎 Fuente: {source}",
            f'🔗 <a href="{url}">Ver anuncio</a>',
        ]
    )
    return "\n".join(lines)


def _format_digest_entry(entry: dict[str, Any]) -> str:
    title = html.escape(str(entry.get("title") or entry.get("id") or "Anuncio"))
    city = html.escape(str(entry.get("city") or "?"))
    price = entry.get("price")
    price_str = f"€{float(price):.0f}" if isinstance(price, (int, float)) else "?"
    url = entry.get("url")
    if isinstance(url, str) and url:
        safe_url = html.escape(url, quote=True)
        return f'• <a href="{safe_url}">{title}</a> ({city}, {price_str})'
    return f"• {title} ({city}, {price_str})"


def format_daily_digest(
    pending: list[dict[str, Any]],
    unreviewed: list[dict[str, Any]],
    *,
    include_empty_notice: bool = False,
) -> str | None:
    """Genera un único mensaje HTML resumiendo anuncios pendientes y sin revisar."""
    if not pending and not unreviewed:
        if include_empty_notice:
            return "✅ No tienes anuncios pendientes ni sin revisar."
        return None

    lines = ["📋 <b>Resumen de anuncios</b>"]
    if pending:
        lines.append(f"\n⏳ <b>Pendientes de respuesta ({len(pending)})</b>")
        lines.extend(_format_digest_entry(item) for item in pending)
    if unreviewed:
        lines.append(f"\n🔁 <b>Sin revisar ({len(unreviewed)})</b>")
        lines.extend(_format_digest_entry(item) for item in unreviewed)

    return "\n".join(lines)


def send_telegram_message(
    text: str,
    bot_token: str,
    chat_id: str,
    *,
    reply_markup: dict[str, Any] | None = None,
    client: httpx.Client | None = None,
    timeout: float = 10.0,
) -> None:
    """Envía un mensaje de texto/HTML a Telegram usando POST /sendMessage."""
    clean_token = bot_token.strip()
    clean_chat_id = chat_id.strip()
    endpoint = f"{TELEGRAM_API_BASE}/bot{clean_token}/sendMessage"
    payload: dict[str, Any] = {
        "chat_id": clean_chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    if client is not None:
        response = client.post(endpoint, json=payload, timeout=timeout)
    else:
        with httpx.Client(timeout=timeout) as temp_client:
            response = temp_client.post(endpoint, json=payload)

    response.raise_for_status()
    body = response.json()
    if not body.get("ok"):
        description = body.get("description", "Unknown Telegram API error")
        raise RuntimeError(f"Telegram API respondió con error: {description}")


def _answer_callback_query(
    bot_token: str,
    callback_query_id: str,
    text: str,
    *,
    client: httpx.Client,
    timeout: float = 10.0,
) -> None:
    endpoint = f"{TELEGRAM_API_BASE}/bot{bot_token}/answerCallbackQuery"
    try:
        client.post(
            endpoint,
            json={"callback_query_id": callback_query_id, "text": text},
            timeout=timeout,
        )
    except Exception:
        logger.debug("No se pudo confirmar callback_query %s", callback_query_id)


def process_telegram_updates(
    bot_token: str,
    chat_id: str,
    last_update_id: int | None = None,
    *,
    client: httpx.Client | None = None,
    timeout: float = 10.0,
) -> TelegramUpdatesResult:
    """Lee clics de botones y comandos /pendientes vía POST /getUpdates."""
    clean_token = bot_token.strip()
    clean_chat_id = chat_id.strip()
    result = TelegramUpdatesResult(last_update_id=last_update_id)
    endpoint = f"{TELEGRAM_API_BASE}/bot{clean_token}/getUpdates"
    payload: dict[str, Any] = {
        "timeout": 0,
        "allowed_updates": ["message", "callback_query"],
    }
    if last_update_id is not None:
        payload["offset"] = last_update_id + 1

    owns_client = client is None
    http_client = httpx.Client(timeout=timeout) if owns_client else client
    try:
        response = http_client.post(endpoint, json=payload, timeout=timeout)
        response.raise_for_status()
        body = response.json()
        if not body.get("ok"):
            return result

        target_chat_id = str(clean_chat_id)
        for update in body.get("result") or []:
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                if result.last_update_id is None or update_id > result.last_update_id:
                    result.last_update_id = update_id

            callback = update.get("callback_query")
            if isinstance(callback, dict):
                cb_chat_id = (callback.get("message") or {}).get("chat", {}).get("id")
                if str(cb_chat_id) != target_chat_id:
                    continue
                data = str(callback.get("data") or "")
                parts = data.split(":", maxsplit=2)
                if len(parts) == 3 and parts[0] == "status":
                    _, new_status, listing_id = parts
                    if new_status in STATUS_LABELS and listing_id:
                        result.status_changes[listing_id] = new_status
                        cb_id = callback.get("id")
                        if isinstance(cb_id, str):
                            _answer_callback_query(
                                clean_token,
                                cb_id,
                                f"Marcado: {STATUS_LABELS[new_status]}",
                                client=http_client,
                                timeout=timeout,
                            )
                continue

            message = update.get("message")
            if isinstance(message, dict):
                msg_chat_id = (message.get("chat") or {}).get("id")
                if str(msg_chat_id) != target_chat_id:
                    continue
                text = str(message.get("text") or "").strip().lower()
                if text.startswith("/pendientes"):
                    result.digest_requested = True

        return result
    finally:
        if owns_client:
            http_client.close()


def resolve_telegram_credentials(
    bot_token: str | None = None,
    chat_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Resuelve y limpia (strip) credenciales desde argumentos o entorno."""
    raw_token = bot_token if bot_token is not None else os.getenv("TELEGRAM_BOT_TOKEN")
    raw_chat_id = chat_id if chat_id is not None else os.getenv("TELEGRAM_CHAT_ID")
    clean_token = raw_token.strip() if raw_token else None
    clean_chat_id = raw_chat_id.strip() if raw_chat_id else None
    return clean_token or None, clean_chat_id or None


def notify_listings(
    listings: list[Listing],
    *,
    dry_run: bool = False,
    relevant_site: RelevantSite | None = None,
    bot_token: str | None = None,
    chat_id: str | None = None,
    client: httpx.Client | None = None,
) -> list[Listing]:
    """Notifica una lista de anuncios (o los imprime en consola si dry_run=True)."""
    if not listings:
        return []

    if dry_run:
        for listing in listings:
            print("=" * 60)
            print("[DRY-RUN] Alerta generada:")
            print(format_listing_message(listing, relevant_site=relevant_site))
        print("=" * 60)
        return list(listings)

    resolved_token, resolved_chat_id = resolve_telegram_credentials(bot_token, chat_id)
    if not resolved_token or not resolved_chat_id:
        raise ValueError(
            "Faltan credenciales de Telegram: define TELEGRAM_BOT_TOKEN y "
            "TELEGRAM_CHAT_ID en el entorno o en .env."
        )

    notified: list[Listing] = []
    owns_client = client is None
    http_client = httpx.Client(timeout=10.0) if owns_client else client
    try:
        for listing in listings:
            message = format_listing_message(listing, relevant_site=relevant_site)
            keyboard = build_listing_keyboard(listing.id)
            try:
                send_telegram_message(
                    message,
                    resolved_token,
                    resolved_chat_id,
                    reply_markup=keyboard,
                    client=http_client,
                )
                notified.append(listing)
            except Exception:
                logger.exception(
                    "Error al enviar notificación para el anuncio %s", listing.id
                )
    finally:
        if owns_client:
            http_client.close()

    return notified
