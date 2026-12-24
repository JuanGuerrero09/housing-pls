"""Utilidades CLI para el reporte diario en Antigravity y envío a Telegram."""

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from filters import FilterConfig, haversine_km
from main import DEFAULT_CONFIG_PATH, load_config
from notifier import (
    MAX_TELEGRAM_TEXT_LENGTH,
    build_report_card_keyboard,
    resolve_telegram_credentials,
    send_telegram_message,
)
from scrapers.kamernet import KamernetScraper
from storage import DEFAULT_SEEN_PATH, load_state

logger = logging.getLogger(__name__)


def split_telegram_html(
    text: str, *, max_length: int = MAX_TELEGRAM_TEXT_LENGTH
) -> list[str]:
    """Divide texto largo en bloques seguros bajo el límite de Telegram."""
    cleaned = text.strip()
    if len(cleaned) <= max_length:
        return [cleaned] if cleaned else []

    chunks: list[str] = []
    current = ""
    for paragraph in cleaned.split("\n\n"):
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= max_length:
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""
        if len(paragraph) <= max_length:
            current = paragraph
            continue
        for start in range(0, len(paragraph), max_length):
            chunks.append(paragraph[start : start + max_length])
    if current:
        chunks.append(current)
    return chunks


def fetch_active_report_payload(
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
    seen_path: Path = DEFAULT_SEEN_PATH,
    include_pending: bool = False,
    limit: int | None = None,
    scraper: KamernetScraper | None = None,
) -> dict[str, Any]:
    """Obtiene detalles frescos en Kamernet de anuncios activos en seen.json."""
    raw_config = load_config(config_path)
    filter_config = FilterConfig.from_dict(raw_config)
    state = load_state(seen_path)

    target_statuses = {"unreviewed", "pending"} if include_pending else {"unreviewed"}
    selected: dict[str, dict[str, Any]] = {}
    for listing_id in sorted(state.items, reverse=True):
        entry = state.items[listing_id]
        if entry.get("status") in target_statuses:
            selected[listing_id] = entry
            if limit is not None and len(selected) >= limit:
                break

    active_scraper = scraper or KamernetScraper(cities=raw_config.get("cities"))
    snapshots, unavailable_ids = active_scraper.fetch_detail_snapshots(selected)

    site = filter_config.relevant_site
    for item in snapshots:
        lat = item.get("latitude")
        lon = item.get("longitude")
        if site is not None and isinstance(lat, float) and isinstance(lon, float):
            item["distance_km"] = round(
                haversine_km(lat, lon, site.latitude, site.longitude), 1
            )
            item["relevant_site"] = site.name
        else:
            item["distance_km"] = None
            item["relevant_site"] = site.name if site is not None else None

    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "checked_count": len(selected),
        "active_count": len(snapshots),
        "unavailable_ids": unavailable_ids,
        "items": snapshots,
    }


def send_report_messages(
    entries: list[dict[str, Any]],
    *,
    dry_run: bool = False,
    bot_token: str | None = None,
    chat_id: str | None = None,
    client: httpx.Client | None = None,
) -> int:
    """Envía mensajes de reporte a Telegram con botón '✅ Leído (borrar)'."""
    prepared: list[tuple[str, dict[str, Any] | None]] = []
    for entry in entries:
        text = str(entry.get("text") or "").strip()
        if not text:
            continue
        raw_lid = entry.get("listing_id")
        listing_id = (
            raw_lid.strip() if isinstance(raw_lid, str) and raw_lid.strip() else None
        )
        deletable = bool(entry.get("deletable", True))
        parts = split_telegram_html(text)
        for idx, part in enumerate(parts):
            is_last = idx == len(parts) - 1
            keyboard = (
                build_report_card_keyboard(listing_id if is_last else None)
                if deletable
                else None
            )
            prepared.append((part, keyboard))

    if dry_run:
        for idx, (text, keyboard) in enumerate(prepared, start=1):
            print("=" * 60)
            print(f"[DRY-RUN REPORTE #{idx}]")
            print(text)
            if keyboard is not None:
                labels = [
                    " | ".join(btn["text"] for btn in row)
                    for row in keyboard["inline_keyboard"]
                ]
                print(f"[BOTONES] {' / '.join(labels)}")
        if prepared:
            print("=" * 60)
        return len(prepared)

    resolved_token, resolved_chat_id = resolve_telegram_credentials(bot_token, chat_id)
    if not resolved_token or not resolved_chat_id:
        raise ValueError(
            "Faltan credenciales de Telegram: define TELEGRAM_BOT_TOKEN y "
            "TELEGRAM_CHAT_ID en el entorno o en .env."
        )

    sent = 0
    owns_client = client is None
    http_client = httpx.Client(timeout=10.0) if owns_client else client
    try:
        for text, keyboard in prepared:
            send_telegram_message(
                text,
                resolved_token,
                resolved_chat_id,
                reply_markup=keyboard,
                disable_web_page_preview=True,
                client=http_client,
            )
            sent += 1
    finally:
        if owns_client:
            http_client.close()
    return sent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parsea los subcomandos CLI de report_helper.py."""
    parser = argparse.ArgumentParser(
        description="Helper para reportes diarios de alojamiento en Antigravity."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    fetch_cmd = subparsers.add_parser(
        "fetch-active",
        help="Descarga detalles frescos en Kamernet de anuncios activos en seen.json.",
    )
    fetch_cmd.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    fetch_cmd.add_argument("--seen-file", type=Path, default=DEFAULT_SEEN_PATH)
    fetch_cmd.add_argument(
        "--include-pending",
        action="store_true",
        help="Incluye también anuncios en estado 'pending'.",
    )
    fetch_cmd.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Máximo de anuncios a consultar (ordenados por ID más reciente).",
    )
    fetch_cmd.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Archivo JSON donde guardar el resultado (si se omite, imprime stdout).",
    )

    send_cmd = subparsers.add_parser(
        "send-telegram",
        help="Envía a Telegram un archivo JSON de tarjetas de reporte con botón Leído.",
    )
    send_cmd.add_argument(
        "--file",
        type=Path,
        required=True,
        help="Ruta al JSON con lista de objetos {text, listing_id?, deletable?}.",
    )
    send_cmd.add_argument(
        "--dry-run",
        action="store_true",
        help="Imprime el reporte y botones en consola sin enviar a Telegram.",
    )

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Ejecuta el subcomando solicitado."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    load_dotenv()
    args = parse_args(argv)

    if args.command == "fetch-active":
        payload = fetch_active_report_payload(
            config_path=args.config,
            seen_path=args.seen_file,
            include_pending=args.include_pending,
            limit=args.limit,
        )
        serialized = json.dumps(payload, indent=2, ensure_ascii=False)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(serialized + "\n", encoding="utf-8")
            logger.info("Guardado snapshot de reporte en %s.", args.output)
        else:
            print(serialized)
        return 0

    if args.command == "send-telegram":
        raw_entries = json.loads(args.file.read_text(encoding="utf-8"))
        if not isinstance(raw_entries, list):
            raise ValueError("El archivo de reporte debe contener una lista JSON.")
        sent_count = send_report_messages(raw_entries, dry_run=args.dry_run)
        logger.info("Mensajes de reporte procesados: %d.", sent_count)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
