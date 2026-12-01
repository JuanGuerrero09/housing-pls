"""Punto de entrada one-shot del Delft Room Monitor Bot."""

import argparse
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from filters import FilterConfig, filter_listings
from notifier import (
    format_daily_digest,
    notify_listings,
    process_telegram_updates,
    resolve_telegram_credentials,
    send_telegram_message,
)
from scrapers.base import BaseScraper, Listing
from scrapers.kamernet import KamernetScraper
from scrapers.mock import MockScraper
from storage import (
    DEFAULT_SEEN_PATH,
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
    max_prices = {
        prop_type.strip().lower(): float(rule["max_price"])
        for prop_type, rule in raw_budgets.items()
        if isinstance(rule, dict) and "max_price" in rule
    }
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
    digest_requested = False

    bot_token, chat_id = resolve_telegram_credentials()
    if not dry_run and bot_token and chat_id:
        try:
            updates = process_telegram_updates(bot_token, chat_id, state.last_update_id)
            if updates.last_update_id != state.last_update_id:
                state.last_update_id = updates.last_update_id
                state_dirty = True
            for listing_id, new_status in updates.status_changes.items():
                if state.set_status(listing_id, new_status):
                    state_dirty = True
                    logger.info(
                        "Estado actualizado desde Telegram: %s -> %s",
                        listing_id,
                        new_status,
                    )
            digest_requested = updates.digest_requested
        except Exception:
            logger.warning(
                "No se pudieron procesar actualizaciones de Telegram.",
                exc_info=True,
            )

    scrapers = get_scrapers(raw_config, use_mock=use_mock)
    raw_listings = collect_listings(scrapers)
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

    if (digest_requested or scheduled_due) and bot_token and chat_id:
        digest_text = format_daily_digest(
            state.get_by_status("pending"),
            state.get_by_status("unreviewed"),
            include_empty_notice=digest_requested,
        )
        if digest_text is not None:
            try:
                send_telegram_message(digest_text, bot_token, chat_id)
                logger.info("Resumen diario enviado a Telegram.")
            except Exception:
                logger.exception("Error enviando resumen diario a Telegram.")
        if scheduled_due:
            state.last_digest_date = today_iso
            state_dirty = True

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
