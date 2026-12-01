"""Persistencia simple en seen.json para evitar alertas duplicadas."""

import json
from pathlib import Path

from scrapers.base import Listing

DEFAULT_SEEN_PATH = Path("seen.json")


def load_seen(path: Path | str = DEFAULT_SEEN_PATH) -> set[str]:
    """Carga el conjunto de IDs ya notificados desde un archivo JSON."""
    file_path = Path(path)
    if not file_path.exists():
        return set()

    raw_content = file_path.read_text(encoding="utf-8").strip()
    if not raw_content:
        return set()

    data = json.loads(raw_content)
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise ValueError(
            f"Formato inválido en {file_path}: se esperaba una lista JSON de strings."
        )

    return set(data)


def save_seen(seen_ids: set[str], path: Path | str = DEFAULT_SEEN_PATH) -> None:
    """Guarda el conjunto de IDs vistos ordenado alfabéticamente en JSON."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(sorted(seen_ids), indent=2, ensure_ascii=False) + "\n"
    file_path.write_text(serialized, encoding="utf-8")


def filter_new_listings(listings: list[Listing], seen_ids: set[str]) -> list[Listing]:
    """Devuelve solo los anuncios cuyo ID no existe en seen_ids (sin duplicados)."""
    new_listings: list[Listing] = []
    batch_ids: set[str] = set()

    for listing in listings:
        if listing.id in seen_ids or listing.id in batch_ids:
            continue
        batch_ids.add(listing.id)
        new_listings.append(listing)

    return new_listings
