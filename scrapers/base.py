"""Modelo de datos estándar y clase base abstracta para todos los scrapers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

PropertyType = Literal["room", "studio", "apartment"]


@dataclass(frozen=True, slots=True)
class AvailabilityResult:
    """Resultado de comprobar si un anuncio sigue disponible en el portal."""

    available: bool | None
    title: str | None = None
    city: str | None = None
    price: float | None = None
    property_type: PropertyType | None = None
    url: str | None = None


@dataclass(frozen=True, slots=True)
class Listing:
    """Representación normalizada de un anuncio de alojamiento."""

    id: str
    title: str
    price: float
    property_type: PropertyType
    city: str
    url: str
    source: str
    available_from: str | None = None
    available_until: str | None = None
    registration: bool | None = None
    description: str = ""
    latitude: float | None = None
    longitude: float | None = None
    published_at: str | None = None
    bedrooms: int | None = None
    furnished: str | None = None


class BaseScraper(ABC):
    """Interfaz común que debe implementar cada scraper de portal."""

    name: str = "base"

    @abstractmethod
    def fetch_listings(self) -> list[Listing]:
        """Obtiene y devuelve los anuncios normalizados del portal."""

    def check_availability(
        self, items: dict[str, dict[str, Any]]
    ) -> dict[str, AvailabilityResult]:
        """Comprueba si anuncios ya guardados siguen activos en el portal."""
        return {}
