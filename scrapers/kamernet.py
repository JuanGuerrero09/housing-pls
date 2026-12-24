"""Scraper ligero para Kamernet basado en httpx y extracción de __NEXT_DATA__."""

import json
import logging
import re
from typing import Any

import httpx

from scrapers.base import AvailabilityResult, BaseScraper, Listing, PropertyType

logger = logging.getLogger(__name__)

KAMERNET_BASE_URL = "https://kamernet.nl"
NEXT_DATA_RE = re.compile(
    r'<script\s+id="__NEXT_DATA__"\s+type="application/json">(.*?)</script>',
    re.DOTALL,
)

# Mapeo verificado en Kamernet: 1 = Room, 2 = Apartment, 4 = Studio.
LISTING_TYPE_MAP: dict[int, PropertyType] = {
    1: "room",
    2: "apartment",
    4: "studio",
}
PROPERTY_TYPE_TO_CATEGORY: dict[PropertyType, int] = {
    "room": 1,
    "apartment": 2,
    "studio": 4,
}
FURNISHING_MAP: dict[int, str] = {
    1: "unfurnished",
    2: "upholstered",
    4: "furnished",
}
BEDROOMS_RE = re.compile(
    r"\b(\d+)\s*(?:-|\s)*(?:bed\s*rooms?|bedrooms?|slaapkamers?)\b",
    re.IGNORECASE,
)

# Aliases de ciudad hacia el slug oficial de Kamernet.
CITY_SLUG_ALIASES: dict[str, str] = {
    "the hague": "den-haag",
    "den haag": "den-haag",
    "delft": "delft",
    "rijswijk": "rijswijk",
    "schiedam": "schiedam",
}

# IDs de preferencias de inquilino en Kamernet (listingDetails).
GENDER_FEMALE_ONLY_ID = 2
LANGUAGE_DUTCH_ID = 1

DEFAULT_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,nl;q=0.8",
}


def city_to_slug(city: str) -> str:
    """Convierte el nombre de una ciudad al slug de URL de Kamernet."""
    normalized = city.strip().lower()
    if normalized in CITY_SLUG_ALIASES:
        return CITY_SLUG_ALIASES[normalized]
    return re.sub(r"\s+", "-", normalized)


def extract_next_data(html: str) -> dict[str, Any]:
    """Extrae y decodifica el bloque JSON __NEXT_DATA__ de una página Next.js."""
    match = NEXT_DATA_RE.search(html)
    if not match:
        raise ValueError("No se encontró el bloque <script id='__NEXT_DATA__'>.")
    data = json.loads(match.group(1))
    if not isinstance(data, dict):
        raise ValueError("El bloque __NEXT_DATA__ no contiene un objeto JSON válido.")
    return data


def _extract_iso_date(raw_date: Any) -> str | None:
    if not isinstance(raw_date, str) or len(raw_date) < 10:
        return None
    return raw_date[:10]


def _extract_published_at(raw_datetime: Any) -> str | None:
    """Formatea un timestamp ISO de Kamernet a 'YYYY-MM-DD HH:MM' (o 'YYYY-MM-DD')."""
    if not isinstance(raw_datetime, str) or len(raw_datetime) < 10:
        return None
    cleaned = raw_datetime.strip()
    if len(cleaned) >= 16 and cleaned[10] in ("T", " "):
        return f"{cleaned[:10]} {cleaned[11:16]}"
    return cleaned[:10]


KAMERNET_ID_RE = re.compile(r"^kamernet-(\d+)$")


def _build_listing_url(
    prop_type: PropertyType,
    city_slug: str,
    street_slug: str,
    listing_id: int,
) -> str:
    return (
        f"{KAMERNET_BASE_URL}/en/for-rent/"
        f"{prop_type}-{city_slug}/{street_slug}/{prop_type}-{listing_id}"
    )


def build_fallback_detail_url(listing_id: str) -> str | None:
    """Construye una URL de comprobación por ID numérico para entradas sin URL."""
    match = KAMERNET_ID_RE.match(listing_id.strip())
    if not match:
        return None
    numeric_id = match.group(1)
    return f"{KAMERNET_BASE_URL}/en/for-rent/room-nl/listing/room-{numeric_id}"


def parse_availability_response(
    status_code: int,
    html: str,
    *,
    fallback_url: str | None = None,
) -> AvailabilityResult:
    """Interpreta la respuesta HTTP/SSR de Kamernet para saber si sigue disponible."""
    if status_code in (404, 410):
        return AvailabilityResult(available=False)
    if status_code != 200:
        return AvailabilityResult(available=None)

    try:
        data = extract_next_data(html)
    except (ValueError, json.JSONDecodeError):
        return AvailabilityResult(available=None)

    page_props = data.get("props", {}).get("pageProps", {})
    if not isinstance(page_props, dict):
        return AvailabilityResult(available=None)
    if page_props.get("hasError404") is True:
        return AvailabilityResult(available=False)
    if page_props.get("hasError500") is True:
        return AvailabilityResult(available=None)

    target_props = page_props.get("targetPageProps")
    if not isinstance(target_props, dict) or "listingDetails" not in target_props:
        return AvailabilityResult(available=None)

    details = target_props.get("listingDetails")
    if details is None:
        return AvailabilityResult(available=False)
    if not isinstance(details, dict):
        return AvailabilityResult(available=None)

    if details.get("isActive") is False or details.get("isBlocked") is True:
        return AvailabilityResult(available=False)

    title = (
        details.get("englishTitle") or details.get("dutchTitle") or ""
    ).strip() or None
    city = (
        details.get("computedCityName") or details.get("city") or ""
    ).strip() or None
    price_raw = details.get("totalRentalPrice")
    price = float(price_raw) if isinstance(price_raw, (int, float)) else None
    listing_type_id = details.get("listingTypeId")
    prop_type = (
        LISTING_TYPE_MAP.get(listing_type_id)
        if isinstance(listing_type_id, int)
        else None
    )

    canonical_url = fallback_url
    raw_id = details.get("listingId")
    city_slug = (details.get("citySlug") or "").strip()
    street_slug = (details.get("streetSlug") or "").strip()
    if prop_type and isinstance(raw_id, int) and city_slug and street_slug:
        canonical_url = _build_listing_url(prop_type, city_slug, street_slug, raw_id)

    return AvailabilityResult(
        available=True,
        title=title,
        city=city,
        price=price,
        property_type=prop_type,
        url=canonical_url,
    )


def parse_search_page(html: str) -> tuple[list[dict[str, Any]], int]:
    """Extrae los resúmenes de anuncios y el total reportado en una página."""
    data = extract_next_data(html)
    target_props = data.get("props", {}).get("pageProps", {}).get("targetPageProps", {})
    response = target_props.get("findListingsResponse") or {}
    total = response.get("total")
    total_count = total if isinstance(total, int) else 0

    combined: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for bucket in ("listings", "topAdListings"):
        for item in response.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            listing_id = item.get("listingId")
            if isinstance(listing_id, int) and listing_id not in seen_ids:
                seen_ids.add(listing_id)
                combined.append(item)
    return combined, total_count


def parse_search_html(html: str) -> list[dict[str, Any]]:
    """Extrae los resúmenes de anuncios desde el HTML de una página de búsqueda."""
    items, _ = parse_search_page(html)
    return items


def parse_detail_html(html: str) -> dict[str, Any]:
    """Extrae el diccionario listingDetails del HTML de detalle de un anuncio."""
    data = extract_next_data(html)
    details = (
        data.get("props", {})
        .get("pageProps", {})
        .get("targetPageProps", {})
        .get("listingDetails")
    )
    if not isinstance(details, dict):
        raise ValueError("No se encontró 'listingDetails' en __NEXT_DATA__.")
    return details


def _build_description_from_details(details: dict[str, Any]) -> str:
    parts: list[str] = []
    en_desc = (details.get("englishDescription") or "").strip()
    nl_desc = (details.get("dutchDescription") or "").strip()
    if en_desc:
        parts.append(en_desc)
    if nl_desc and nl_desc != en_desc:
        parts.append(nl_desc)

    if details.get("candidateGenderId") == GENDER_FEMALE_ONLY_ID:
        parts.append("[Kamernet: female only]")

    desired_langs = details.get("desiredTenantLanguagesSpokenID")
    if isinstance(desired_langs, list) and desired_langs == [LANGUAGE_DUTCH_ID]:
        parts.append("[Kamernet: dutch only]")

    return "\n".join(parts)


def _extract_bedrooms(
    details: dict[str, Any] | None,
    title: str,
    description: str,
) -> int | None:
    if details is not None:
        raw_bedrooms = details.get("numOfBedrooms")
        if isinstance(raw_bedrooms, int) and raw_bedrooms > 0:
            return raw_bedrooms
    match = BEDROOMS_RE.search(f"{title} {description}")
    if match:
        parsed = int(match.group(1))
        if 1 <= parsed <= 10:
            return parsed
    return None


def _extract_furnished(
    summary: dict[str, Any] | None,
    details: dict[str, Any] | None,
) -> str | None:
    raw_id = None
    if details is not None:
        raw_id = details.get("furnishingId")
    if raw_id is None and summary is not None:
        raw_id = summary.get("furnishingId")
    if isinstance(raw_id, int):
        return FURNISHING_MAP.get(raw_id)
    return None


def summary_to_listing(
    summary: dict[str, Any],
    *,
    details: dict[str, Any] | None = None,
    source: str = "kamernet",
) -> Listing | None:
    """Convierte un resumen (y opcionalmente su detalle) en un objeto Listing."""
    listing_type_id = summary.get("listingType")
    if not isinstance(listing_type_id, int) or listing_type_id not in LISTING_TYPE_MAP:
        return None

    listing_id = summary.get("listingId")
    price_raw = summary.get("totalRentalPrice")
    city = (summary.get("city") or "").strip()
    city_slug = (summary.get("citySlug") or city_to_slug(city)).strip()
    street = (summary.get("street") or "").strip()
    street_slug = (summary.get("streetSlug") or "listing").strip()

    if not isinstance(listing_id, int) or price_raw is None or not city:
        return None

    prop_type = LISTING_TYPE_MAP[listing_type_id]
    url = _build_listing_url(prop_type, city_slug, street_slug, listing_id)
    available_from = _extract_iso_date(summary.get("availabilityStartDate"))
    available_until = _extract_iso_date(summary.get("availabilityEndDate"))

    fallback_title = f"{prop_type.capitalize()} in {city}"
    if street:
        fallback_title = f"{prop_type.capitalize()} - {street}, {city}"

    title = fallback_title
    description = ""
    registration: bool | None = None
    latitude: float | None = None
    longitude: float | None = None
    published_at: str | None = None
    bedrooms: int | None = None

    if details is not None:
        raw_title = (
            details.get("englishTitle") or details.get("dutchTitle") or ""
        ).strip()
        if raw_title:
            title = raw_title
        description = _build_description_from_details(details)
        raw_reg = details.get("isRegistrationAllowed")
        if isinstance(raw_reg, bool):
            registration = raw_reg
        detail_date = _extract_iso_date(details.get("availabilityStartDate"))
        if detail_date:
            available_from = detail_date
        detail_end = _extract_iso_date(details.get("availabilityEndDate"))
        if detail_end:
            available_until = detail_end
        raw_lat = details.get("postalCodeLat")
        raw_lon = details.get("postalCodeLong")
        if isinstance(raw_lat, (int, float)) and isinstance(raw_lon, (int, float)):
            if raw_lat != 0 and raw_lon != 0:
                latitude = float(raw_lat)
                longitude = float(raw_lon)
        published_at = _extract_published_at(
            details.get("publishDate") or details.get("createDate")
        )
        if prop_type == "apartment":
            bedrooms = _extract_bedrooms(details, title, description)

    furnished = _extract_furnished(summary, details)

    return Listing(
        id=f"kamernet-{listing_id}",
        title=title,
        price=float(price_raw),
        property_type=prop_type,
        city=city,
        url=url,
        source=source,
        available_from=available_from,
        available_until=available_until,
        registration=registration,
        description=description,
        latitude=latitude,
        longitude=longitude,
        published_at=published_at,
        bedrooms=bedrooms,
        furnished=furnished,
    )


class KamernetScraper(BaseScraper):
    """Scraper de Kamernet que consulta búsquedas por ciudad y enriquece candidatos."""

    name: str = "kamernet"

    def __init__(
        self,
        cities: list[str] | None = None,
        *,
        max_prices: dict[str, float] | None = None,
        fetch_details: bool = True,
        max_pages: int = 3,
        timeout: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.cities = cities or ["Delft", "Rijswijk", "Den Haag", "Schiedam"]
        self.allowed_cities = {c.strip().lower() for c in self.cities if c.strip()}
        self.city_slugs = list(dict.fromkeys(city_to_slug(c) for c in self.cities))
        self.max_prices = max_prices or {"room": 700.0, "studio": 1000.0}
        self.allowed_types: set[PropertyType] = {
            prop_type
            for prop_type in PROPERTY_TYPE_TO_CATEGORY
            if prop_type in self.max_prices
        } or {"room", "studio"}
        self.search_categories = ",".join(
            str(PROPERTY_TYPE_TO_CATEGORY[prop_type])
            for prop_type in sorted(
                self.allowed_types,
                key=lambda item: PROPERTY_TYPE_TO_CATEGORY[item],
            )
        )
        self.fetch_details = fetch_details
        self.max_pages = max(1, max_pages)
        self.timeout = timeout
        self._external_client = client

    def _is_detail_candidate(self, summary: dict[str, Any]) -> bool:
        """Evita pedir páginas de detalle para anuncios fuera de ciudad/tipo/precio."""
        listing_type_id = summary.get("listingType")
        if (
            not isinstance(listing_type_id, int)
            or listing_type_id not in LISTING_TYPE_MAP
        ):
            return False

        prop_type = LISTING_TYPE_MAP[listing_type_id]
        if prop_type not in self.allowed_types:
            return False

        city = (summary.get("city") or "").strip().lower()
        if self.allowed_cities and city not in self.allowed_cities:
            return False

        price_raw = summary.get("totalRentalPrice")
        max_price = self.max_prices.get(prop_type)
        if price_raw is None:
            return False
        return not (max_price is not None and float(price_raw) > max_price)

    def _fetch_detail(self, client: httpx.Client, url: str) -> dict[str, Any] | None:
        try:
            response = client.get(url, timeout=self.timeout)
            response.raise_for_status()
            return parse_detail_html(response.text)
        except Exception:
            logger.warning("No se pudo obtener el detalle de %s", url, exc_info=True)
            return None

    def fetch_listings(self) -> list[Listing]:
        """Consulta las páginas de búsqueda por ciudad y devuelve anuncios Listing."""
        owns_client = self._external_client is None
        client = (
            httpx.Client(
                headers=DEFAULT_HEADERS,
                follow_redirects=True,
                timeout=self.timeout,
            )
            if owns_client
            else self._external_client
        )

        summaries_by_id: dict[int, dict[str, Any]] = {}
        try:
            for slug in self.city_slugs:
                url = f"{KAMERNET_BASE_URL}/en/for-rent/properties-{slug}"
                seen_for_city = 0
                for page_no in range(1, self.max_pages + 1):
                    params = {
                        "radius": 1,
                        "searchCategories": self.search_categories,
                        "pageNo": page_no,
                    }
                    try:
                        response = client.get(url, params=params, timeout=self.timeout)
                        response.raise_for_status()
                        items, total = parse_search_page(response.text)
                    except Exception:
                        logger.warning(
                            "Error consultando Kamernet para '%s' (página %d).",
                            slug,
                            page_no,
                            exc_info=True,
                        )
                        break

                    if not items:
                        break

                    for item in items:
                        listing_id = item.get("listingId")
                        if isinstance(listing_id, int):
                            summaries_by_id.setdefault(listing_id, item)

                    seen_for_city += len(items)
                    if total <= 0 or seen_for_city >= total:
                        break

            listings: list[Listing] = []
            for summary in summaries_by_id.values():
                listing_type_id = summary.get("listingType")
                if (
                    not isinstance(listing_type_id, int)
                    or listing_type_id not in LISTING_TYPE_MAP
                    or LISTING_TYPE_MAP[listing_type_id] not in self.allowed_types
                ):
                    continue

                if not self._is_detail_candidate(summary):
                    base_listing = summary_to_listing(summary, source=self.name)
                    if base_listing is not None:
                        listings.append(base_listing)
                    continue

                base_listing = summary_to_listing(summary, source=self.name)
                if base_listing is None:
                    continue

                details = (
                    self._fetch_detail(client, base_listing.url)
                    if self.fetch_details
                    else None
                )
                enriched = summary_to_listing(
                    summary, details=details, source=self.name
                )
                if enriched is not None:
                    listings.append(enriched)

            return listings
        finally:
            if owns_client:
                client.close()

    def check_availability(
        self, items: dict[str, dict[str, Any]]
    ) -> dict[str, AvailabilityResult]:
        """Comprueba qué anuncios de Kamernet siguen activos (incl. IDs sin URL)."""
        targets: list[tuple[str, str]] = []
        prefix = f"{self.name}-"
        for listing_id, entry in items.items():
            if not listing_id.startswith(prefix):
                continue
            raw_url = entry.get("url")
            url = (
                raw_url.strip()
                if isinstance(raw_url, str) and raw_url.strip().startswith("http")
                else build_fallback_detail_url(listing_id)
            )
            if url:
                targets.append((listing_id, url))

        if not targets:
            return {}

        owns_client = self._external_client is None
        client = (
            httpx.Client(
                headers=DEFAULT_HEADERS,
                follow_redirects=True,
                timeout=self.timeout,
            )
            if owns_client
            else self._external_client
        )

        results: dict[str, AvailabilityResult] = {}
        try:
            for listing_id, url in targets:
                try:
                    response = client.get(url, timeout=self.timeout)
                    results[listing_id] = parse_availability_response(
                        response.status_code,
                        response.text,
                        fallback_url=url,
                    )
                except Exception:
                    logger.warning(
                        "No se pudo comprobar disponibilidad de %s (%s).",
                        listing_id,
                        url,
                        exc_info=True,
                    )
                    results[listing_id] = AvailabilityResult(available=None)
            return results
        finally:
            if owns_client:
                client.close()

    def fetch_detail_snapshots(
        self, items: dict[str, dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Descarga detalles completos de entradas activas para el reporte diario."""
        prefix = f"{self.name}-"
        targets: list[tuple[str, dict[str, Any], str]] = []
        for listing_id, entry in items.items():
            if not listing_id.startswith(prefix):
                continue
            raw_url = entry.get("url")
            url = (
                raw_url.strip()
                if isinstance(raw_url, str) and raw_url.strip().startswith("http")
                else build_fallback_detail_url(listing_id)
            )
            if url:
                targets.append((listing_id, entry, url))

        if not targets:
            return [], []

        owns_client = self._external_client is None
        client = (
            httpx.Client(
                headers=DEFAULT_HEADERS,
                follow_redirects=True,
                timeout=self.timeout,
            )
            if owns_client
            else self._external_client
        )

        snapshots: list[dict[str, Any]] = []
        unavailable_ids: list[str] = []
        try:
            for listing_id, entry, url in targets:
                try:
                    response = client.get(url, timeout=self.timeout)
                except Exception:
                    logger.warning(
                        "Error descargando detalle de %s (%s).",
                        listing_id,
                        url,
                        exc_info=True,
                    )
                    continue

                availability = parse_availability_response(
                    response.status_code,
                    response.text,
                    fallback_url=url,
                )
                if availability.available is False:
                    unavailable_ids.append(listing_id)
                    continue
                if availability.available is not True:
                    continue

                try:
                    details = parse_detail_html(response.text)
                except Exception:
                    continue

                title = (
                    availability.title or str(entry.get("title") or listing_id)
                ).strip()
                desc_en = (details.get("englishDescription") or "").strip()
                desc_nl = (details.get("dutchDescription") or "").strip()
                raw_lat = details.get("postalCodeLat")
                raw_lon = details.get("postalCodeLong")
                lat = (
                    float(raw_lat)
                    if isinstance(raw_lat, (int, float)) and raw_lat != 0
                    else None
                )
                lon = (
                    float(raw_lon)
                    if isinstance(raw_lon, (int, float)) and raw_lon != 0
                    else None
                )
                snapshots.append(
                    {
                        "id": listing_id,
                        "status": entry.get("status", "unreviewed"),
                        "title": title,
                        "property_type": (
                            availability.property_type
                            or entry.get("property_type")
                            or "room"
                        ),
                        "city": availability.city or entry.get("city"),
                        "price": (
                            availability.price
                            if availability.price is not None
                            else entry.get("price")
                        ),
                        "url": availability.url or url,
                        "bedrooms": _extract_bedrooms(
                            details, title, f"{desc_en} {desc_nl}"
                        ),
                        "surface_area": details.get("surfaceArea"),
                        "furnished": _extract_furnished(None, details),
                        "available_from": _extract_iso_date(
                            details.get("availabilityStartDate")
                        ),
                        "available_until": _extract_iso_date(
                            details.get("availabilityEndDate")
                        ),
                        "registration": details.get("isRegistrationAllowed"),
                        "published_at": _extract_published_at(
                            details.get("publishDate") or details.get("createDate")
                        ),
                        "latitude": lat,
                        "longitude": lon,
                        "landlord_name": details.get("landlordDisplayName"),
                        "is_student_house": details.get("isStudentHouseListing"),
                        "min_age": details.get("candidateMinAgeId"),
                        "max_age": details.get("candidateMaxAgeId"),
                        "gender_id": details.get("candidateGenderId"),
                        "languages_spoken_ids": details.get(
                            "desiredTenantLanguagesSpokenID"
                        ),
                        "description_en": desc_en,
                        "description_nl": desc_nl,
                    }
                )
            return snapshots, unavailable_ids
        finally:
            if owns_client:
                client.close()
