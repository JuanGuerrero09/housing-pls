"""Persistencia en seen.json para deduplicación, estados y resumen diario."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from scrapers.base import Listing

DEFAULT_SEEN_PATH = Path("seen.json")

ListingStatus = Literal["unreviewed", "pending", "dismissed", "unavailable"]
ACTIVE_STATUSES: frozenset[str] = frozenset({"unreviewed", "pending"})
VALID_STATUSES: frozenset[str] = frozenset(
    {"unreviewed", "pending", "dismissed", "unavailable"}
)


@dataclass
class SeenState:
    """Estado persistido del bot en seen.json."""

    items: dict[str, dict[str, Any]] = field(default_factory=dict)
    last_update_id: int | None = None
    last_digest_date: str | None = None

    @property
    def seen_ids(self) -> set[str]:
        """Devuelve el conjunto de todos los IDs registrados."""
        return set(self.items.keys())

    def record_listings(self, listings: list[Listing]) -> None:
        """Registra anuncios recién notificados con estado inicial 'unreviewed'."""
        for listing in listings:
            self.items.setdefault(
                listing.id,
                {
                    "status": "unreviewed",
                    "title": listing.title,
                    "city": listing.city,
                    "price": listing.price,
                    "property_type": listing.property_type,
                    "url": listing.url,
                },
            )

    def backfill_metadata(
        self,
        listing_id: str,
        *,
        title: str | None = None,
        city: str | None = None,
        price: float | None = None,
        property_type: str | None = None,
        url: str | None = None,
    ) -> bool:
        """Rellena metadatos faltantes de una entrada ya guardada (ej. legadas)."""
        entry = self.items.get(listing_id)
        if entry is None:
            return False

        changed = False
        updates: dict[str, Any] = {
            "title": title,
            "city": city,
            "price": price,
            "property_type": property_type,
            "url": url,
        }
        for key, value in updates.items():
            if value not in (None, "") and entry.get(key) in (None, ""):
                entry[key] = value
                changed = True
        return changed

    def backfill_from_listings(self, listings: list[Listing]) -> bool:
        """Completa metadatos faltantes en seen.json usando anuncios scrapeados."""
        changed = False
        for listing in listings:
            if listing.id in self.items and self.backfill_metadata(
                listing.id,
                title=listing.title,
                city=listing.city,
                price=listing.price,
                property_type=listing.property_type,
                url=listing.url,
            ):
                changed = True
        return changed

    def set_status(self, listing_id: str, status: str) -> bool:
        """Actualiza el estado de un anuncio conocido; devuelve True si cambió."""
        if status not in VALID_STATUSES:
            return False
        entry = self.items.get(listing_id)
        if entry is None:
            self.items[listing_id] = {"status": status}
            return True
        if entry.get("status") == status:
            return False
        entry["status"] = status
        return True

    def get_active_items(self) -> dict[str, dict[str, Any]]:
        """Devuelve los anuncios aún activos en seguimiento (pending o unreviewed)."""
        return {
            listing_id: self.items[listing_id]
            for listing_id in sorted(self.items)
            if self.items[listing_id].get("status") in ACTIVE_STATUSES
        }

    def dismiss_all_unreviewed(self) -> list[str]:
        """Marca como 'dismissed' todos los anuncios actualmente en 'unreviewed'."""
        dismissed_ids: list[str] = []
        for listing_id in sorted(self.items):
            entry = self.items[listing_id]
            if entry.get("status") == "unreviewed":
                entry["status"] = "dismissed"
                dismissed_ids.append(listing_id)
        return dismissed_ids

    def mark_unavailable(self, listing_ids: Iterable[str]) -> list[dict[str, Any]]:
        """Marca como 'unavailable' los anuncios activos caídos en el portal."""
        removed: list[dict[str, Any]] = []
        for listing_id in sorted(set(listing_ids)):
            entry = self.items.get(listing_id)
            if entry is None:
                continue
            previous_status = entry.get("status")
            if previous_status not in ACTIVE_STATUSES:
                continue
            entry["status"] = "unavailable"
            removed.append(
                {
                    "id": listing_id,
                    "previous_status": previous_status,
                    **entry,
                }
            )
        return removed

    def get_by_status(self, status: ListingStatus) -> list[dict[str, Any]]:
        """Devuelve las entradas con el estado indicado (incluyendo su 'id')."""
        result: list[dict[str, Any]] = []
        for listing_id in sorted(self.items):
            entry = self.items[listing_id]
            if entry.get("status") == status:
                result.append({"id": listing_id, **entry})
        return result

    def to_dict(self) -> dict[str, Any]:
        """Serializa el estado en un diccionario ordenado para diffs limpios."""
        return {
            "last_update_id": self.last_update_id,
            "last_digest_date": self.last_digest_date,
            "items": {key: self.items[key] for key in sorted(self.items)},
        }


def load_state(path: Path | str = DEFAULT_SEEN_PATH) -> SeenState:
    """Carga SeenState desde seen.json (migrando automáticamente listas antiguas)."""
    file_path = Path(path)
    if not file_path.exists():
        return SeenState()

    raw_content = file_path.read_text(encoding="utf-8").strip()
    if not raw_content:
        return SeenState()

    data = json.loads(raw_content)

    # Retrocompatibilidad con el formato inicial (lista simple de IDs).
    if isinstance(data, list):
        if not all(isinstance(item, str) for item in data):
            raise ValueError(
                f"Formato inválido en {file_path}: lista contiene elementos no string."
            )
        return SeenState(items={item: {"status": "unreviewed"} for item in data})

    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        raise ValueError(
            f"Formato inválido en {file_path}: se esperaba lista o dict con 'items'."
        )

    last_update_id = data.get("last_update_id")
    if last_update_id is not None and not isinstance(last_update_id, int):
        last_update_id = None

    last_digest_date = data.get("last_digest_date")
    if last_digest_date is not None and not isinstance(last_digest_date, str):
        last_digest_date = None

    items: dict[str, dict[str, Any]] = {}
    for key, value in data["items"].items():
        if isinstance(key, str) and isinstance(value, dict):
            status = value.get("status", "unreviewed")
            if status not in VALID_STATUSES:
                status = "unreviewed"
            items[key] = {**value, "status": status}

    return SeenState(
        items=items,
        last_update_id=last_update_id,
        last_digest_date=last_digest_date,
    )


def save_state(state: SeenState, path: Path | str = DEFAULT_SEEN_PATH) -> None:
    """Guarda SeenState formateado y ordenado en seen.json."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(state.to_dict(), indent=2, ensure_ascii=False) + "\n"
    file_path.write_text(serialized, encoding="utf-8")


def load_seen(path: Path | str = DEFAULT_SEEN_PATH) -> set[str]:
    """Carga el conjunto de IDs ya notificados desde un archivo JSON."""
    return load_state(path).seen_ids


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
