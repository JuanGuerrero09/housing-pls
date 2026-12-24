"""Punto de entrada one-shot del Delft Room Monitor Bot."""

import argparse
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml
from dotenv import load_dotenv

from filters import FilterConfig, filter_listings
from notifier import (
    MAX_REVIEW_CARDS,
    TelegramUpdatesResult,
    build_digest_messages,
    build_listing_keyboard,
    delete_telegram_message,
    format_help_message,
    format_stored_listing_card,
    notify_listings,
    process_telegram_updates,
    resolve_telegram_credentials,
    send_telegram_message,
    sync_telegram_keyboards,
)
from scrapers.base import BaseScraper, Listing
from scrapers.kamernet import KamernetScraper
from scrapers.mock import MockScraper
from storage import (
    DEFAULT_SEEN_PATH,
    SeenState,
    filter_new_listings,
    load_state,
    save_state,
)

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("config.yaml")


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Carga y valida el archivo YAML de configuración."""
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"El archivo de configuración {file_path} debe ser un mapeo.")
    return data


def get_scrapers(
    config: dict[str, Any], *, use_mock: bool = False
) -> list[BaseScraper]:
    """Devuelve la lista de scrapers activos para esta ejecución."""
    if use_mock:
        return [MockScraper()]

    cities = config.get("cities")
    raw_budgets = config.get("budgets") or {}
    max_prices: dict[str, float] = {}
    for prop_type, rule in raw_budgets.items():
        if not isinstance(rule, dict):
            continue
        cap = rule.get("max_price")
        if cap is None and isinstance(rule.get("max_price_by_bedrooms"), dict):
            values = list(rule["max_price_by_bedrooms"].values())
            cap = max(values) if values else None
        if cap is not None:
            max_prices[prop_type.strip().lower()] = float(cap)
    return [KamernetScraper(cities=cities, max_prices=max_prices or None)]


def collect_listings(scrapers: list[BaseScraper]) -> list[Listing]:
    """Ejecuta todos los scrapers capturando fallos individuales por portal."""
    all_listings: list[Listing] = []
    for scraper in scrapers:
        try:
            fetched = scraper.fetch_listings()
            logger.info(
                "Scraper '%s' devolvió %d anuncios.", scraper.name, len(fetched)
            )
            all_listings.extend(fetched)
        except Exception:
            logger.exception("Error ejecutando scraper '%s'.", scraper.name)
    return all_listings


def prune_unavailable_items(
    state: SeenState,
    scrapers: list[BaseScraper],
    *,
    active_scraped_ids: set[str],
) -> tuple[list[dict[str, Any]], bool]:
    """Comprueba anuncios activos no vistos en este scrape y marca los caídos."""
    active_items = state.get_active_items()
    to_check = {
        listing_id: entry
        for listing_id, entry in active_items.items()
        if listing_id not in active_scraped_ids
    }
    if not to_check:
        return [], False

    unavailable_ids: list[str] = []
    metadata_changed = False

    for scraper in scrapers:
        try:
            results = scraper.check_availability(to_check)
        except Exception:
            logger.warning(
                "Error comprobando disponibilidad en scraper '%s'.",
                scraper.name,
                exc_info=True,
            )
            continue

        for listing_id, check in results.items():
            if check.available is False:
                unavailable_ids.append(listing_id)
            elif check.available is True:
                if state.backfill_metadata(
                    listing_id,
                    title=check.title,
                    city=check.city,
                    price=check.price,
                    property_type=check.property_type,
                    url=check.url,
                ):
                    metadata_changed = True

    removed = state.mark_unavailable(unavailable_ids)
    return removed, metadata_changed or bool(removed)


def _send_review_cards(
    unreviewed: list[dict[str, Any]],
    bot_token: str,
    chat_id: str,
    *,
    max_cards: int = MAX_REVIEW_CARDS,
) -> None:
    """Envía tarjetas individuales con botones para revisar anuncios uno por uno."""
    if not unreviewed:
        send_telegram_message(
            "✅ No tienes anuncios sin revisar.",
            bot_token,
            chat_id,
            disable_web_page_preview=True,
        )
        return

    batch = unreviewed[:max_cards]
    with httpx.Client(timeout=10.0) as client:
        for entry in batch:
            listing_id = str(entry.get("id") or "")
            card = format_stored_listing_card(entry)
            keyboard = build_listing_keyboard(listing_id) if listing_id else None
            send_telegram_message(
                card,
                bot_token,
                chat_id,
                reply_markup=keyboard,
                client=client,
            )
        remaining = len(unreviewed) - len(batch)
        if remaining > 0:
            send_telegram_message(
                f"ℹ️ Quedan <b>{remaining}</b> anuncios más sin revisar. "
                "Vuelve a enviar /revisar cuando termines con esta tanda.",
                bot_token,
                chat_id,
                disable_web_page_preview=True,
                client=client,
            )


def run(
    config_path: Path = DEFAULT_CONFIG_PATH,
    seen_path: Path = DEFAULT_SEEN_PATH,
    *,
    dry_run: bool = False,
    use_mock: bool = False,
) -> int:
    """Ejecuta el ciclo one-shot: sincroniza estados, scrapea, filtra y notifica."""
    load_dotenv()

    raw_config = load_config(config_path)
    filter_config = FilterConfig.from_dict(raw_config)
    state = load_state(seen_path)
    state_dirty = False
    updates = TelegramUpdatesResult(last_update_id=state.last_update_id)

    bot_token, chat_id = resolve_telegram_credentials()
    if not dry_run and bot_token and chat_id:
        try:
            updates = process_telegram_updates(bot_token, chat_id, state.last_update_id)
            if updates.last_update_id != state.last_update_id:
                state.last_update_id = updates.last_update_id
                state_dirty = True

            bulk_dismiss_requested = False
            bulk_dismissed_total = 0
            deleted_message_ids: set[int] = set()
            for action in updates.actions:
                if (
                    action.kind == "status"
                    and action.listing_id
                    and action.status
                    and state.set_status(action.listing_id, action.status)
                ):
                    state_dirty = True
                    logger.info(
                        "Estado actualizado desde Telegram: %s -> %s",
                        action.listing_id,
                        action.status,
                    )
                elif action.kind == "bulk_dismiss_unreviewed":
                    bulk_dismiss_requested = True
                    dismissed_ids = state.dismiss_all_unreviewed()
                    if dismissed_ids:
                        state_dirty = True
                        bulk_dismissed_total += len(dismissed_ids)
                        logger.info(
                            "Descartados en bloque %d anuncios sin revisar.",
                            len(dismissed_ids),
                        )
                elif action.kind == "delete_message" and action.message_id is not None:
                    deleted_message_ids.add(action.message_id)

            if deleted_message_ids:
                with httpx.Client(timeout=10.0) as client:
                    for message_id in sorted(deleted_message_ids):
                        delete_telegram_message(
                            bot_token,
                            chat_id,
                            message_id,
                            client=client,
                        )

            if updates.actions:
                item_statuses = {
                    lid: str(entry.get("status") or "unreviewed")
                    for lid, entry in state.items.items()
                }
                sync_telegram_keyboards(
                    bot_token,
                    chat_id,
                    updates.actions,
                    item_statuses,
                    skip_message_ids=deleted_message_ids,
                )

            if bulk_dismiss_requested:
                notice = (
                    f"🧹 Listo: se descartaron <b>{bulk_dismissed_total}</b> "
                    "anuncios sin revisar."
                    if bulk_dismissed_total > 0
                    else "✅ No había anuncios sin revisar para descartar."
                )
                try:
                    send_telegram_message(
                        notice,
                        bot_token,
                        chat_id,
                        disable_web_page_preview=True,
                    )
                except Exception:
                    logger.exception("Error confirmando descarte en bloque.")

            if updates.help_requested:
                try:
                    send_telegram_message(
                        format_help_message(),
                        bot_token,
                        chat_id,
                        disable_web_page_preview=True,
                    )
                except Exception:
                    logger.exception("Error enviando ayuda a Telegram.")
        except Exception:
            logger.warning(
                "No se pudieron procesar actualizaciones de Telegram.",
                exc_info=True,
            )

    scrapers = get_scrapers(raw_config, use_mock=use_mock)
    raw_listings = collect_listings(scrapers)
    if state.backfill_from_listings(raw_listings):
        state_dirty = True
    matched_listings = filter_listings(raw_listings, filter_config)
    new_listings = filter_new_listings(matched_listings, state.seen_ids)

    logger.info(
        "Resumen: %d obtenidos -> %d cumplen filtros -> %d nuevos.",
        len(raw_listings),
        len(matched_listings),
        len(new_listings),
    )

    if new_listings:
        notified = notify_listings(
            new_listings,
            dry_run=dry_run,
            relevant_site=filter_config.relevant_site,
            bot_token=bot_token,
            chat_id=chat_id,
        )
        if dry_run:
            logger.info(
                "Modo --dry-run activo: sin envío a Telegram ni cambios en %s.",
                seen_path,
            )
            return 0
        if notified:
            state.record_listings(notified)
            state_dirty = True
            logger.info("Se notificaron %d anuncios nuevos.", len(notified))
    else:
        logger.info("No hay anuncios nuevos para notificar.")
        if dry_run:
            return 0

    digest_cfg = raw_config.get("daily_digest") or {}
    digest_enabled = bool(digest_cfg.get("enabled", True))
    digest_hour_utc = int(digest_cfg.get("hour_utc", 18))
    now_utc = datetime.now(UTC)
    today_iso = now_utc.date().isoformat()
    scheduled_due = (
        digest_enabled
        and now_utc.hour >= digest_hour_utc
        and state.last_digest_date != today_iso
    )

    needs_availability_check = (
        scheduled_due
        or updates.digest_requested
        or updates.review_requested
        or updates.cleanup_requested
    )
    removed_unavailable: list[dict[str, Any]] = []
    if needs_availability_check:
        scraped_ids = {listing.id for listing in raw_listings}
        removed_unavailable, availability_changed = prune_unavailable_items(
            state,
            scrapers,
            active_scraped_ids=scraped_ids,
        )
        if availability_changed:
            state_dirty = True
        if removed_unavailable:
            logger.info(
                "Se eliminaron %d anuncios que ya no están disponibles.",
                len(removed_unavailable),
            )

    if updates.cleanup_requested and bot_token and chat_id:
        pending_count = len(state.get_by_status("pending"))
        unreviewed_count = len(state.get_by_status("unreviewed"))
        cleanup_msg = (
            f"🧹 Limpieza lista: se eliminaron <b>{len(removed_unavailable)}</b> "
            f"anuncios no disponibles.\n"
            f"Activos: <b>{pending_count}</b> pendientes y "
            f"<b>{unreviewed_count}</b> sin revisar."
        )
        try:
            send_telegram_message(
                cleanup_msg,
                bot_token,
                chat_id,
                disable_web_page_preview=True,
            )
        except Exception:
            logger.exception("Error enviando resultado de /limpiar a Telegram.")

    if (updates.digest_requested or scheduled_due) and bot_token and chat_id:
        digest_messages = build_digest_messages(
            state.get_by_status("pending"),
            state.get_by_status("unreviewed"),
            include_empty_notice=updates.digest_requested,
            removed_unavailable=removed_unavailable,
        )
        digest_sent_ok = True
        if digest_messages:
            try:
                with httpx.Client(timeout=10.0) as client:
                    for digest_msg in digest_messages:
                        send_telegram_message(
                            digest_msg.text,
                            bot_token,
                            chat_id,
                            reply_markup=digest_msg.reply_markup,
                            disable_web_page_preview=True,
                            client=client,
                        )
                logger.info(
                    "Resumen interactivo enviado a Telegram (%d mensajes).",
                    len(digest_messages),
                )
            except Exception:
                digest_sent_ok = False
                logger.exception("Error enviando resumen diario a Telegram.")
        if scheduled_due and digest_sent_ok:
            state.last_digest_date = today_iso
            state_dirty = True

    if updates.review_requested and bot_token and chat_id:
        try:
            _send_review_cards(
                state.get_by_status("unreviewed"),
                bot_token,
                chat_id,
            )
        except Exception:
            logger.exception("Error enviando tarjetas de /revisar a Telegram.")

    if state_dirty:
        save_state(state, seen_path)
        logger.info("Se actualizó %s.", seen_path)

    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parsea los argumentos de línea de comandos."""
    parser = argparse.ArgumentParser(
        description="Delft Room Monitor Bot — alertas one-shot de alojamiento."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Imprime las alertas en consola sin enviar a Telegram ni modificar "
            "seen.json."
        ),
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Ruta al archivo config.yaml (por defecto: config.yaml).",
    )
    parser.add_argument(
        "--seen-file",
        type=Path,
        default=DEFAULT_SEEN_PATH,
        help="Ruta al archivo seen.json (por defecto: seen.json).",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Usa MockScraper en lugar de los scrapers reales (útil sin conexión).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Configura logging y ejecuta el bot."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)
    return run(
        config_path=args.config,
        seen_path=args.seen_file,
        dry_run=args.dry_run,
        use_mock=args.mock,
    )


if __name__ == "__main__":
    raise SystemExit(main())
