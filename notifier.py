"""Envío de alertas, botones de estado, comandos y resumen interactivo en Telegram."""

import html
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from filters import RelevantSite, haversine_km
from scrapers.base import Listing

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
DEFAULT_DIGEST_CHUNK_SIZE = 8
MAX_TELEGRAM_TEXT_LENGTH = 3800
MAX_REVIEW_CARDS = 10
BUTTON_INDEX_RE = re.compile(r"#\d+")

STATUS_LABELS: dict[str, str] = {
    "dismissed": "Descartado ❌",
    "pending": "Pendiente de respuesta ⏳",
    "unreviewed": "Sin revisar 🔁",
}


@dataclass(frozen=True, slots=True)
class DigestMessage:
    """Un mensaje del resumen diario/bajo demanda con su teclado inline opcional."""

    text: str
    reply_markup: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class TelegramAction:
    """Acción ordenada recibida desde Telegram (clic de botón o comando)."""

    kind: Literal["status", "bulk_dismiss_unreviewed", "delete_message"]
    listing_id: str | None = None
    status: str | None = None
    message_id: int | None = None
    reply_markup: dict[str, Any] | None = None


@dataclass
class TelegramUpdatesResult:
    """Resultado de procesar botones y comandos pendientes en Telegram."""

    last_update_id: int | None = None
    status_changes: dict[str, str] = field(default_factory=dict)
    actions: list[TelegramAction] = field(default_factory=list)
    digest_requested: bool = False
    review_requested: bool = False
    cleanup_requested: bool = False
    help_requested: bool = False


def build_listing_keyboard(
    listing_id: str,
    *,
    current_status: str | None = None,
) -> dict[str, Any]:
    """Construye los 3 botones inline de estado para un anuncio individual."""
    dismiss_label = "✓ Descartado" if current_status == "dismissed" else "❌ Descartar"
    pending_label = "✓ Pendiente" if current_status == "pending" else "⏳ Pendiente"
    unreviewed_label = (
        "✓ Sin revisar" if current_status == "unreviewed" else "🔁 Revisar luego"
    )
    return {
        "inline_keyboard": [
            [
                {
                    "text": dismiss_label,
                    "callback_data": f"status:dismissed:{listing_id}",
                },
                {
                    "text": pending_label,
                    "callback_data": f"status:pending:{listing_id}",
                },
                {
                    "text": unreviewed_label,
                    "callback_data": f"status:unreviewed:{listing_id}",
                },
            ]
        ]
    }


def build_report_card_keyboard(listing_id: str | None = None) -> dict[str, Any]:
    """Construye los botones de una tarjeta de reporte diario con borrado al leer."""
    rows: list[list[dict[str, str]]] = []
    if listing_id:
        rows.append(
            [
                {
                    "text": "❌ Descartar",
                    "callback_data": f"status:dismissed:{listing_id}",
                },
                {
                    "text": "⏳ Pendiente",
                    "callback_data": f"status:pending:{listing_id}",
                },
            ]
        )
    rows.append([{"text": "✅ Leído (borrar)", "callback_data": "delete:msg"}])
    return {"inline_keyboard": rows}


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
    if listing.available_until:
        available = f"{available} (hasta {html.escape(listing.available_until)})"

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

    if listing.bedrooms is not None:
        lines.append(f"🛏️ Dormitorios: <b>{listing.bedrooms}</b>")

    furnished_labels = {
        "furnished": "Amueblado",
        "upholstered": "Semiamueblado",
        "unfurnished": "Sin amueblar",
    }
    if listing.furnished and listing.furnished in furnished_labels:
        lines.append(f"🪑 Mobiliario: {furnished_labels[listing.furnished]}")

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


def format_stored_listing_card(entry: dict[str, Any]) -> str:
    """Formatea una entrada guardada en seen.json como tarjeta individual (/revisar)."""
    title = html.escape(str(entry.get("title") or entry.get("id") or "Anuncio"))
    city = html.escape(str(entry.get("city") or "No especificada"))
    price = entry.get("price")
    price_str = f"€{float(price):.0f}/mes" if isinstance(price, (int, float)) else "?"
    raw_type = entry.get("property_type")
    prop_type = (
        html.escape(str(raw_type).capitalize())
        if isinstance(raw_type, str) and raw_type.strip()
        else "Alojamiento"
    )
    lines = [
        f"🏠 <b>{title}</b>",
        f"💶 Precio: <b>{price_str}</b>",
        f"🏷️ Tipo: {prop_type} | 📍 Ciudad: {city}",
    ]
    url = entry.get("url")
    if isinstance(url, str) and url:
        safe_url = html.escape(url, quote=True)
        lines.append(f'🔗 <a href="{safe_url}">Ver anuncio</a>')
    return "\n".join(lines)


def format_help_message() -> str:
    """Devuelve una guía corta de comandos disponibles en Telegram."""
    return "\n".join(
        [
            "🤖 <b>Comandos disponibles</b>",
            "",
            "• /pendientes: limpia anuncios caídos y envía el resumen con botones "
            "individuales.",
            "• /revisar: envía tarjetas individuales de tus anuncios sin revisar "
            "(hasta 10 por tanda).",
            "• /limpiar: comprueba qué anuncios siguen activos en Kamernet y quita "
            "los no disponibles.",
            "• /descartar_sin_revisar: descarta de golpe todos los anuncios sin "
            "revisar.",
            "• /ayuda: muestra esta ayuda.",
            "",
            "<i>Los clics en botones y comandos se aplican en la siguiente ejecución "
            "automática del bot.</i>",
        ]
    )


def _format_digest_entry(entry: dict[str, Any], *, prefix: str = "•") -> str:
    title = html.escape(str(entry.get("title") or entry.get("id") or "Anuncio"))
    city = html.escape(str(entry.get("city") or "?"))
    price = entry.get("price")
    price_str = f"€{float(price):.0f}" if isinstance(price, (int, float)) else "?"
    url = entry.get("url")
    if isinstance(url, str) and url:
        safe_url = html.escape(url, quote=True)
        return f'{prefix} <a href="{safe_url}">{title}</a> ({city}, {price_str})'
    return f"{prefix} {title} ({city}, {price_str})"


def _short_button_hint(index: int, entry: dict[str, Any]) -> str:
    parts = [f"#{index}"]
    city = entry.get("city")
    if isinstance(city, str) and city.strip():
        clean_city = city.strip()
        if len(clean_city) > 11:
            clean_city = f"{clean_city[:10]}."
        parts.append(clean_city)
    price = entry.get("price")
    if isinstance(price, (int, float)):
        parts.append(f"€{float(price):.0f}")
    return " ".join(parts)


def _format_cleanup_notice(removed_unavailable: list[dict[str, Any]]) -> list[str]:
    if not removed_unavailable:
        return []
    count = len(removed_unavailable)
    noun = (
        "1 anuncio que ya no está disponible"
        if count == 1
        else f"{count} anuncios que ya no están disponibles"
    )
    lines = [f"🧹 <i>Se eliminaron {noun}.</i>"]
    expired_pending = [
        item for item in removed_unavailable if item.get("previous_status") == "pending"
    ]
    if expired_pending:
        titles = ", ".join(
            html.escape(str(item.get("title") or item.get("id") or "Anuncio"))
            for item in expired_pending[:5]
        )
        suffix = (
            f" (+{len(expired_pending) - 5} más)" if len(expired_pending) > 5 else ""
        )
        lines.append(f"⚠️ <i>Pendientes que desaparecieron: {titles}{suffix}</i>")
    return lines


def _split_entries_into_chunks(
    entries: list[dict[str, Any]],
    *,
    max_items: int,
    max_chars: int,
) -> list[list[dict[str, Any]]]:
    """Divide una lista de entradas en bloques seguros por cantidad y longitud."""
    if not entries:
        return []
    safe_max_items = max(1, max_items)
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_chars = 0

    for entry in entries:
        line_len = len(_format_digest_entry(entry, prefix=f"{len(current) + 1}.")) + 1
        if current and (
            len(current) >= safe_max_items or current_chars + line_len > max_chars
        ):
            chunks.append(current)
            current = []
            current_chars = 0
        current.append(entry)
        current_chars += line_len

    if current:
        chunks.append(current)
    return chunks


def _build_section_digest_messages(
    entries: list[dict[str, Any]],
    *,
    section: Literal["pending", "unreviewed"],
    chunk_size: int,
    header_prefix: list[str],
) -> list[DigestMessage]:
    if not entries:
        return []

    total = len(entries)
    prefix_chars = sum(len(line) + 1 for line in header_prefix) + 120
    max_body_chars = max(800, MAX_TELEGRAM_TEXT_LENGTH - prefix_chars)
    chunks = _split_entries_into_chunks(
        entries,
        max_items=chunk_size,
        max_chars=max_body_chars,
    )

    messages: list[DigestMessage] = []
    seen_so_far = 0
    for chunk_idx, chunk in enumerate(chunks):
        start_num = seen_so_far + 1
        end_num = seen_so_far + len(chunk)
        seen_so_far = end_num

        range_label = (
            f"{start_num}–{end_num} de {total}" if len(chunks) > 1 else str(total)
        )
        section_header = (
            f"⏳ <b>Pendientes de respuesta ({range_label})</b>"
            if section == "pending"
            else f"🔁 <b>Sin revisar ({range_label})</b>"
        )

        lines: list[str] = []
        if chunk_idx == 0 and header_prefix:
            lines.extend(header_prefix)
            lines.append("")
        lines.append(section_header)

        keyboard_rows: list[list[dict[str, str]]] = []
        for local_idx, entry in enumerate(chunk, start=1):
            lines.append(_format_digest_entry(entry, prefix=f"{local_idx}."))
            listing_id = str(entry.get("id") or "").strip()
            if not listing_id:
                continue
            hint = _short_button_hint(local_idx, entry)
            if section == "pending":
                keyboard_rows.append(
                    [
                        {
                            "text": f"❌ {hint}",
                            "callback_data": f"status:dismissed:{listing_id}",
                        },
                        {
                            "text": f"🔁 #{local_idx} Sin revisar",
                            "callback_data": f"status:unreviewed:{listing_id}",
                        },
                    ]
                )
            else:
                keyboard_rows.append(
                    [
                        {
                            "text": f"❌ {hint}",
                            "callback_data": f"status:dismissed:{listing_id}",
                        },
                        {
                            "text": f"⏳ #{local_idx} Pendiente",
                            "callback_data": f"status:pending:{listing_id}",
                        },
                    ]
                )

        if section == "unreviewed" and chunk_idx == len(chunks) - 1:
            keyboard_rows.append(
                [
                    {
                        "text": "🧹 Descartar todos sin revisar",
                        "callback_data": "bulk:dismiss_unreviewed",
                    }
                ]
            )

        reply_markup = {"inline_keyboard": keyboard_rows} if keyboard_rows else None
        messages.append(DigestMessage(text="\n".join(lines), reply_markup=reply_markup))

    return messages


def build_digest_messages(
    pending: list[dict[str, Any]],
    unreviewed: list[dict[str, Any]],
    *,
    include_empty_notice: bool = False,
    removed_unavailable: list[dict[str, Any]] | None = None,
    chunk_size: int = DEFAULT_DIGEST_CHUNK_SIZE,
) -> list[DigestMessage]:
    """Construye uno o más mensajes de resumen con botones individuales por anuncio."""
    removed = removed_unavailable or []
    cleanup_lines = _format_cleanup_notice(removed)

    if not pending and not unreviewed:
        if include_empty_notice:
            lines = ["✅ No tienes anuncios pendientes ni sin revisar."]
            lines.extend(cleanup_lines)
            return [DigestMessage(text="\n".join(lines))]
        expired_pending = [
            item for item in removed if item.get("previous_status") == "pending"
        ]
        if expired_pending:
            lines = ["📋 <b>Resumen de anuncios</b>", *cleanup_lines]
            return [DigestMessage(text="\n".join(lines))]
        return []

    top_header = ["📋 <b>Resumen de anuncios</b>", *cleanup_lines]
    messages: list[DigestMessage] = []

    if pending:
        messages.extend(
            _build_section_digest_messages(
                pending,
                section="pending",
                chunk_size=chunk_size,
                header_prefix=top_header,
            )
        )
        top_header = []

    if unreviewed:
        messages.extend(
            _build_section_digest_messages(
                unreviewed,
                section="unreviewed",
                chunk_size=chunk_size,
                header_prefix=top_header,
            )
        )

    return messages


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
    disable_web_page_preview: bool = False,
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
        "disable_web_page_preview": disable_web_page_preview,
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


def delete_telegram_message(
    bot_token: str,
    chat_id: str,
    message_id: int,
    *,
    client: httpx.Client | None = None,
    timeout: float = 10.0,
) -> bool:
    """Borra un mensaje del bot en Telegram (si supera 48h, lo reduce a '✅ Leído')."""
    clean_token = bot_token.strip()
    clean_chat_id = chat_id.strip()
    delete_endpoint = f"{TELEGRAM_API_BASE}/bot{clean_token}/deleteMessage"
    edit_endpoint = f"{TELEGRAM_API_BASE}/bot{clean_token}/editMessageText"

    owns_client = client is None
    http_client = httpx.Client(timeout=timeout) if owns_client else client
    try:
        try:
            response = http_client.post(
                delete_endpoint,
                json={"chat_id": clean_chat_id, "message_id": message_id},
                timeout=timeout,
            )
            if response.status_code == 200 and response.json().get("ok"):
                return True
        except Exception:
            logger.debug(
                "deleteMessage falló para mensaje %d; usando editMessageText.",
                message_id,
                exc_info=True,
            )

        try:
            fallback = http_client.post(
                edit_endpoint,
                json={
                    "chat_id": clean_chat_id,
                    "message_id": message_id,
                    "text": "✅ Leído",
                    "reply_markup": {"inline_keyboard": []},
                },
                timeout=timeout,
            )
            return fallback.status_code == 200 and bool(fallback.json().get("ok"))
        except Exception:
            logger.debug(
                "No se pudo reducir el mensaje %d a '✅ Leído'.",
                message_id,
                exc_info=True,
            )
            return False
    finally:
        if owns_client:
            http_client.close()


def edit_message_reply_markup(
    bot_token: str,
    chat_id: str,
    message_id: int,
    reply_markup: dict[str, Any],
    *,
    client: httpx.Client | None = None,
    timeout: float = 10.0,
) -> bool:
    """Actualiza el teclado inline de un mensaje existente en Telegram."""
    clean_token = bot_token.strip()
    clean_chat_id = chat_id.strip()
    endpoint = f"{TELEGRAM_API_BASE}/bot{clean_token}/editMessageReplyMarkup"
    payload: dict[str, Any] = {
        "chat_id": clean_chat_id,
        "message_id": message_id,
        "reply_markup": reply_markup,
    }
    try:
        if client is not None:
            response = client.post(endpoint, json=payload, timeout=timeout)
        else:
            with httpx.Client(timeout=timeout) as temp_client:
                response = temp_client.post(endpoint, json=payload)
        if response.status_code != 200:
            logger.debug(
                "editMessageReplyMarkup devolvió HTTP %d para mensaje %d.",
                response.status_code,
                message_id,
            )
            return False
        body = response.json()
        return bool(body.get("ok"))
    except Exception:
        logger.debug(
            "No se pudo actualizar el teclado del mensaje %d.",
            message_id,
            exc_info=True,
        )
        return False


def _extract_status_callback(callback_data: str) -> tuple[str, str] | None:
    parts = callback_data.split(":", maxsplit=2)
    if (
        len(parts) == 3
        and parts[0] == "status"
        and parts[1] in STATUS_LABELS
        and parts[2]
    ):
        return parts[1], parts[2]
    return None


def _extract_row_listing_id(row: list[dict[str, Any]]) -> str | None:
    for button in row:
        parsed = _extract_status_callback(str(button.get("callback_data") or ""))
        if parsed is not None:
            return parsed[1]
    return None


def _is_single_listing_keyboard(rows: list[list[dict[str, Any]]]) -> str | None:
    if len(rows) != 1 or len(rows[0]) != 3:
        return None
    listing_ids: set[str] = set()
    for button in rows[0]:
        parsed = _extract_status_callback(str(button.get("callback_data") or ""))
        if parsed is None:
            return None
        listing_ids.add(parsed[1])
    if len(listing_ids) == 1:
        return next(iter(listing_ids))
    return None


def build_updated_keyboard(
    original_markup: dict[str, Any] | None,
    item_statuses: dict[str, str],
    *,
    touched_ids: set[str] | None = None,
    bulk_dismissed: bool = False,
    fallback_listing_id: str | None = None,
) -> dict[str, Any] | None:
    """Reconstruye un teclado inline reflejando el estado actual de los anuncios."""
    touched = touched_ids or set()
    rows = (
        original_markup.get("inline_keyboard")
        if isinstance(original_markup, dict)
        else None
    )
    if not isinstance(rows, list) or not rows:
        if fallback_listing_id:
            return build_listing_keyboard(
                fallback_listing_id,
                current_status=item_statuses.get(fallback_listing_id),
            )
        return None

    single_id = _is_single_listing_keyboard(rows)
    if single_id is not None:
        return build_listing_keyboard(
            single_id,
            current_status=item_statuses.get(single_id),
        )

    updated_rows: list[list[dict[str, Any]]] = []
    for row in rows:
        if not isinstance(row, list) or not row:
            continue
        if any(
            str(btn.get("callback_data") or "") == "bulk:dismiss_unreviewed"
            for btn in row
        ):
            if bulk_dismissed:
                updated_rows.append(
                    [{"text": "✓ Sin revisar descartados", "callback_data": "noop"}]
                )
            else:
                updated_rows.append(row)
            continue

        listing_id = _extract_row_listing_id(row)
        if listing_id is None:
            updated_rows.append(row)
            continue

        current_status = item_statuses.get(listing_id)
        if listing_id not in touched and not (
            bulk_dismissed and current_status == "dismissed"
        ):
            updated_rows.append(row)
            continue

        first_text = str(row[0].get("text") or "")
        idx_match = BUTTON_INDEX_RE.search(first_text)
        num_prefix = f"{idx_match.group(0)} " if idx_match else ""

        if current_status == "dismissed":
            updated_rows.append(
                [
                    {
                        "text": f"✓ {num_prefix}Descartado",
                        "callback_data": f"status:dismissed:{listing_id}",
                    },
                    {
                        "text": f"↩️ {num_prefix}Restaurar",
                        "callback_data": f"status:unreviewed:{listing_id}",
                    },
                ]
            )
        elif current_status == "pending":
            updated_rows.append(
                [
                    {
                        "text": f"❌ {num_prefix}Descartar",
                        "callback_data": f"status:dismissed:{listing_id}",
                    },
                    {
                        "text": f"✓ {num_prefix}Pendiente",
                        "callback_data": f"status:pending:{listing_id}",
                    },
                ]
            )
        elif current_status == "unreviewed":
            updated_rows.append(
                [
                    {
                        "text": f"❌ {num_prefix}Descartar",
                        "callback_data": f"status:dismissed:{listing_id}",
                    },
                    {
                        "text": f"⏳ {num_prefix}Pendiente",
                        "callback_data": f"status:pending:{listing_id}",
                    },
                ]
            )
        else:
            updated_rows.append(row)

    return {"inline_keyboard": updated_rows}


def sync_telegram_keyboards(
    bot_token: str,
    chat_id: str,
    actions: list[TelegramAction],
    item_statuses: dict[str, str],
    *,
    skip_message_ids: set[int] | None = None,
    client: httpx.Client | None = None,
    timeout: float = 10.0,
) -> int:
    """Actualiza los teclados de los mensajes donde el usuario pulsó botones."""
    skipped = skip_message_ids or set()
    grouped: dict[int, dict[str, Any]] = {}
    for action in actions:
        if action.message_id is None or action.message_id in skipped:
            continue
        if action.kind == "delete_message":
            continue
        bucket = grouped.setdefault(
            action.message_id,
            {
                "reply_markup": None,
                "touched_ids": set(),
                "bulk_dismissed": False,
                "fallback_listing_id": None,
            },
        )
        if action.reply_markup is not None:
            bucket["reply_markup"] = action.reply_markup
        if action.listing_id:
            bucket["touched_ids"].add(action.listing_id)
            bucket["fallback_listing_id"] = action.listing_id
        if action.kind == "bulk_dismiss_unreviewed":
            bucket["bulk_dismissed"] = True

    if not grouped:
        return 0

    updated_count = 0
    owns_client = client is None
    http_client = httpx.Client(timeout=timeout) if owns_client else client
    try:
        for message_id, bucket in grouped.items():
            new_markup = build_updated_keyboard(
                bucket["reply_markup"],
                item_statuses,
                touched_ids=bucket["touched_ids"],
                bulk_dismissed=bucket["bulk_dismissed"],
                fallback_listing_id=bucket["fallback_listing_id"],
            )
            if new_markup is None:
                continue
            if edit_message_reply_markup(
                bot_token,
                chat_id,
                message_id,
                new_markup,
                client=http_client,
                timeout=timeout,
            ):
                updated_count += 1
        return updated_count
    finally:
        if owns_client:
            http_client.close()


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
    """Lee todos los clics de botones y comandos pendientes vía POST /getUpdates."""
    clean_token = bot_token.strip()
    clean_chat_id = chat_id.strip()
    result = TelegramUpdatesResult(last_update_id=last_update_id)
    endpoint = f"{TELEGRAM_API_BASE}/bot{clean_token}/getUpdates"
    target_chat_id = str(clean_chat_id)

    owns_client = client is None
    http_client = httpx.Client(timeout=timeout) if owns_client else client
    try:
        offset = last_update_id + 1 if last_update_id is not None else None
        while True:
            payload: dict[str, Any] = {
                "timeout": 0,
                "limit": 100,
                "allowed_updates": ["message", "callback_query"],
            }
            if offset is not None:
                payload["offset"] = offset

            response = http_client.post(endpoint, json=payload, timeout=timeout)
            response.raise_for_status()
            body = response.json()
            if not body.get("ok"):
                break

            batch = body.get("result") or []
            if not batch:
                break

            max_batch_id: int | None = None
            for update in batch:
                update_id = update.get("update_id")
                if isinstance(update_id, int):
                    if max_batch_id is None or update_id > max_batch_id:
                        max_batch_id = update_id
                    if (
                        result.last_update_id is None
                        or update_id > result.last_update_id
                    ):
                        result.last_update_id = update_id

                callback = update.get("callback_query")
                if isinstance(callback, dict):
                    cb_message = callback.get("message") or {}
                    cb_chat_id = (cb_message.get("chat") or {}).get("id")
                    if str(cb_chat_id) != target_chat_id:
                        continue
                    msg_id = cb_message.get("message_id")
                    message_id = msg_id if isinstance(msg_id, int) else None
                    raw_markup = cb_message.get("reply_markup")
                    reply_markup = raw_markup if isinstance(raw_markup, dict) else None
                    cb_id = callback.get("id")

                    data = str(callback.get("data") or "")
                    parsed_status = _extract_status_callback(data)
                    if parsed_status is not None:
                        new_status, listing_id = parsed_status
                        result.status_changes[listing_id] = new_status
                        result.actions.append(
                            TelegramAction(
                                kind="status",
                                listing_id=listing_id,
                                status=new_status,
                                message_id=message_id,
                                reply_markup=reply_markup,
                            )
                        )
                        if isinstance(cb_id, str):
                            _answer_callback_query(
                                clean_token,
                                cb_id,
                                f"Marcado: {STATUS_LABELS[new_status]}",
                                client=http_client,
                                timeout=timeout,
                            )
                    elif data == "bulk:dismiss_unreviewed":
                        result.actions.append(
                            TelegramAction(
                                kind="bulk_dismiss_unreviewed",
                                message_id=message_id,
                                reply_markup=reply_markup,
                            )
                        )
                        if isinstance(cb_id, str):
                            _answer_callback_query(
                                clean_token,
                                cb_id,
                                "Descartando anuncios sin revisar...",
                                client=http_client,
                                timeout=timeout,
                            )
                    elif data == "delete:msg":
                        result.actions.append(
                            TelegramAction(
                                kind="delete_message",
                                message_id=message_id,
                            )
                        )
                        if isinstance(cb_id, str):
                            _answer_callback_query(
                                clean_token,
                                cb_id,
                                "Borrando mensaje...",
                                client=http_client,
                                timeout=timeout,
                            )
                    elif data == "noop" and isinstance(cb_id, str):
                        _answer_callback_query(
                            clean_token,
                            cb_id,
                            "",
                            client=http_client,
                            timeout=timeout,
                        )
                    continue

                message = update.get("message")
                if isinstance(message, dict):
                    msg_chat_id = (message.get("chat") or {}).get("id")
                    if str(msg_chat_id) != target_chat_id:
                        continue
                    raw_text = str(message.get("text") or "").strip().lower()
                    if not raw_text:
                        continue
                    command = raw_text.split()[0].split("@")[0]
                    if command == "/pendientes":
                        result.digest_requested = True
                    elif command == "/revisar":
                        result.review_requested = True
                    elif command == "/limpiar":
                        result.cleanup_requested = True
                    elif command == "/descartar_sin_revisar":
                        result.actions.append(
                            TelegramAction(kind="bulk_dismiss_unreviewed")
                        )
                    elif command in ("/ayuda", "/help"):
                        result.help_requested = True

            if len(batch) < 100 or max_batch_id is None:
                break
            offset = max_batch_id + 1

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
