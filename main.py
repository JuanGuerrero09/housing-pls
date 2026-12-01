"""Punto de entrada one-shot del Delft Room Monitor Bot."""

import argparse
import logging
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from filters import FilterConfig, filter_listings
from notifier import notify_listings
from scrapers.base import BaseScraper, Listing
from scrapers.kamernet import KamernetScraper
from scrapers.mock import MockScraper
from storage import DEFAULT_SEEN_PATH, filter_new_listings, load_seen, save_seen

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
    """Ejecuta el ciclo one-shot: config, scrapers, filtros, alertas y seen.json."""
    load_dotenv()

    raw_config = load_config(config_path)
    filter_config = FilterConfig.from_dict(raw_config)

    scrapers = get_scrapers(raw_config, use_mock=use_mock)
    raw_listings = collect_listings(scrapers)
    matched_listings = filter_listings(raw_listings, filter_config)

    seen_ids = load_seen(seen_path)
    new_listings = filter_new_listings(matched_listings, seen_ids)

    logger.info(
        "Resumen: %d obtenidos -> %d cumplen filtros -> %d nuevos.",
        len(raw_listings),
        len(matched_listings),
        len(new_listings),
    )

    if not new_listings:
        logger.info("No hay anuncios nuevos para notificar.")
        return 0

    notified = notify_listings(
        new_listings,
        dry_run=dry_run,
        relevant_site=filter_config.relevant_site,
    )

    if dry_run:
        logger.info(
            "Modo --dry-run activo: sin envío a Telegram ni cambios en %s.",
            seen_path,
        )
        return 0

    if notified:
        updated_seen = seen_ids | {listing.id for listing in notified}
        save_seen(updated_seen, seen_path)
        logger.info(
            "Se notificaron %d anuncios y se actualizó %s.",
            len(notified),
            seen_path,
        )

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
