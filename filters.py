"""Reglas de filtrado de anuncios por ciudad, presupuesto, registro, fecha y texto."""

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from scrapers.base import Listing

EARTH_RADIUS_KM = 6371.0

DEFAULT_EXCLUDE_KEYWORDS: tuple[str, ...] = (
    "no registration",
    "geen inschrijving",
    "registration not possible",
    "inschrijving niet mogelijk",
    "female only",
    "girls only",
    "alleen vrouwen",
    "dutch only",
    "dutch speaking",
    "dutch speakers only",
    "dutch speaker only",
    "alleen nederlands",
    "alleen nederlandstalig",
)


@dataclass(frozen=True, slots=True)
class BudgetRule:
    """Límite de precio y requisito de registro para un tipo de alojamiento."""

    max_price: float
    require_registration: bool = False
    max_price_by_bedrooms: tuple[tuple[int, float], ...] = ()

    def resolve_max_price(
        self, bedrooms: int | None
    ) -> tuple[float | None, str | None]:
        """Devuelve (precio_máximo, motivo_rechazo) aplicando topes por dormitorios."""
        if not self.max_price_by_bedrooms:
            return self.max_price, None
        if bedrooms is None:
            return None, "bedrooms_unknown"

        tiers = dict(self.max_price_by_bedrooms)
        min_bedrooms = min(tiers)
        max_bedrooms = max(tiers)
        if bedrooms < min_bedrooms:
            return None, f"bedrooms_too_few:{bedrooms}<{min_bedrooms}"
        if bedrooms in tiers:
            return tiers[bedrooms], None
        if bedrooms > max_bedrooms:
            return tiers[max_bedrooms], None

        lower_keys = [count for count in tiers if count <= bedrooms]
        return tiers[max(lower_keys)], None


@dataclass(frozen=True, slots=True)
class RelevantSite:
    """Ubicación de referencia para calcular distancia (y opcionalmente filtrar)."""

    name: str
    latitude: float
    longitude: float
    max_distance_km: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "RelevantSite | None":
        """Construye un RelevantSite desde config.yaml si contiene coordenadas."""
        if not isinstance(data, dict):
            return None
        lat = data.get("latitude")
        lon = data.get("longitude")
        if lat is None or lon is None:
            return None
        max_dist = data.get("max_distance_km")
        return cls(
            name=str(data.get("name") or "Relevant site").strip(),
            latitude=float(lat),
            longitude=float(lon),
            max_distance_km=float(max_dist) if max_dist is not None else None,
        )


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calcula la distancia en kilómetros en línea recta entre dos coordenadas."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@dataclass(frozen=True, slots=True)
class FilterConfig:
    """Configuración tipada para evaluar anuncios."""

    cities: frozenset[str] = field(default_factory=frozenset)
    budgets: dict[str, BudgetRule] = field(
        default_factory=lambda: {
            "room": BudgetRule(max_price=700.0, require_registration=False),
            "studio": BudgetRule(max_price=1000.0, require_registration=True),
        }
    )
    exclude_keywords: tuple[str, ...] = DEFAULT_EXCLUDE_KEYWORDS
    earliest_move_in: date | None = None
    latest_move_in: date | None = None
    relevant_site: RelevantSite | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FilterConfig":
        """Construye un FilterConfig desde el diccionario de config.yaml."""
        raw_cities = data.get("cities", [])
        cities = frozenset(city.strip().lower() for city in raw_cities if city.strip())

        raw_budgets = data.get("budgets", {})
        budgets: dict[str, BudgetRule] = {}
        for prop_type, rule_data in raw_budgets.items():
            if not isinstance(rule_data, dict):
                continue
            raw_by_bedrooms = rule_data.get("max_price_by_bedrooms") or {}
            by_bedrooms_pairs: list[tuple[int, float]] = []
            if isinstance(raw_by_bedrooms, dict):
                for raw_count, raw_cap in raw_by_bedrooms.items():
                    by_bedrooms_pairs.append((int(raw_count), float(raw_cap)))
            by_bedrooms_tuple = tuple(sorted(by_bedrooms_pairs))

            raw_max_price = rule_data.get("max_price")
            if raw_max_price is None and by_bedrooms_tuple:
                raw_max_price = max(cap for _, cap in by_bedrooms_tuple)
            if raw_max_price is not None:
                budgets[prop_type.strip().lower()] = BudgetRule(
                    max_price=float(raw_max_price),
                    require_registration=bool(
                        rule_data.get("require_registration", False)
                    ),
                    max_price_by_bedrooms=by_bedrooms_tuple,
                )

        if not budgets:
            budgets = {
                "room": BudgetRule(max_price=700.0, require_registration=False),
                "studio": BudgetRule(max_price=1000.0, require_registration=True),
            }

        raw_keywords = data.get("exclude_keywords")
        if raw_keywords is None:
            exclude_keywords = DEFAULT_EXCLUDE_KEYWORDS
        else:
            exclude_keywords = tuple(
                kw.strip().lower() for kw in raw_keywords if kw and kw.strip()
            )

        move_in = data.get("target_move_in") or {}
        earliest = _parse_iso_date(move_in.get("earliest"))
        latest = _parse_iso_date(move_in.get("latest"))
        relevant_site = RelevantSite.from_dict(data.get("relevant_site"))

        return cls(
            cities=cities,
            budgets=budgets,
            exclude_keywords=exclude_keywords,
            earliest_move_in=earliest,
            latest_move_in=latest,
            relevant_site=relevant_site,
        )


def _parse_iso_date(value: str | None) -> date | None:
    """Intenta parsear una fecha ISO YYYY-MM-DD; devuelve None si no es válida."""
    if not value or not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _ensure_config(config: FilterConfig | dict[str, Any]) -> FilterConfig:
    if isinstance(config, FilterConfig):
        return config
    return FilterConfig.from_dict(config)


def evaluate_listing(
    listing: Listing, config: FilterConfig | dict[str, Any]
) -> tuple[bool, str | None]:
    """Evalúa un anuncio contra todas las reglas y devuelve (es_válido, motivo)."""
    cfg = _ensure_config(config)

    if cfg.cities and listing.city.strip().lower() not in cfg.cities:
        return False, f"city_not_allowed:{listing.city}"

    prop_type = listing.property_type.strip().lower()
    budget_rule = cfg.budgets.get(prop_type)
    if budget_rule is None:
        return False, f"unsupported_property_type:{listing.property_type}"

    effective_max_price, bedrooms_error = budget_rule.resolve_max_price(
        listing.bedrooms
    )
    if bedrooms_error is not None or effective_max_price is None:
        return False, bedrooms_error or "bedrooms_invalid"

    if listing.price <= 0 or listing.price > effective_max_price:
        return (
            False,
            f"price_out_of_budget:{listing.price}>{effective_max_price}",
        )

    if listing.registration is False:
        return False, "registration_not_allowed"

    if budget_rule.require_registration and listing.registration is not True:
        return False, "registration_required_for_type"

    searchable_text = f"{listing.title} {listing.description}".lower()
    for keyword in cfg.exclude_keywords:
        if keyword in searchable_text:
            return False, f"excluded_keyword:{keyword}"

    available_date = _parse_iso_date(listing.available_from)
    if available_date is not None:
        if cfg.earliest_move_in and available_date < cfg.earliest_move_in:
            return False, f"available_too_early:{listing.available_from}"
        if cfg.latest_move_in and available_date > cfg.latest_move_in:
            return False, f"available_too_late:{listing.available_from}"

    if (
        cfg.relevant_site is not None
        and cfg.relevant_site.max_distance_km is not None
        and listing.latitude is not None
        and listing.longitude is not None
    ):
        distance = haversine_km(
            listing.latitude,
            listing.longitude,
            cfg.relevant_site.latitude,
            cfg.relevant_site.longitude,
        )
        if distance > cfg.relevant_site.max_distance_km:
            return (
                False,
                f"too_far:{distance:.1f}km>{cfg.relevant_site.max_distance_km:.1f}km",
            )

    return True, None


def matches_filters(listing: Listing, config: FilterConfig | dict[str, Any]) -> bool:
    """Devuelve True si el anuncio cumple todos los criterios de búsqueda."""
    is_valid, _ = evaluate_listing(listing, config)
    return is_valid


def filter_listings(
    listings: list[Listing], config: FilterConfig | dict[str, Any]
) -> list[Listing]:
    """Filtra una lista de anuncios conservando solo los que cumplen las reglas."""
    cfg = _ensure_config(config)
    return [listing for listing in listings if matches_filters(listing, cfg)]
