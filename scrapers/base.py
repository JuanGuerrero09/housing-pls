"""Modelo de datos estándar y clase base abstracta para todos los scrapers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

PropertyType = Literal["room", "studio"]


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
    registration: bool | None = None
    description: str = ""
    latitude: float | None = None
    longitude: float | None = None
    published_at: str | None = None


class BaseScraper(ABC):
    """Interfaz común que debe implementar cada scraper de portal."""

    name: str = "base"

    @abstractmethod
    def fetch_listings(self) -> list[Listing]:
        """Obtiene y devuelve los anuncios normalizados del portal."""
