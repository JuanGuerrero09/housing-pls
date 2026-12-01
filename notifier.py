"""Envío de notificaciones a Telegram mediante HTTP POST directo a sendMessage."""

import html
import logging
import os

import httpx

from filters import RelevantSite, haversine_km
from scrapers.base import Listing

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"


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


def send_telegram_message(
    text: str,
    bot_token: str,
    chat_id: str,
    *,
    client: httpx.Client | None = None,
    timeout: float = 10.0,
) -> None:
    """Envía un mensaje de texto/HTML a Telegram usando POST /sendMessage."""
    endpoint = f"{TELEGRAM_API_BASE}/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }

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

    resolved_token = bot_token or os.getenv("TELEGRAM_BOT_TOKEN")
    resolved_chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID")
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
            try:
                send_telegram_message(
                    message,
                    resolved_token,
                    resolved_chat_id,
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
