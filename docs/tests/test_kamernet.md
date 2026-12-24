# `tests/test_kamernet.py`

## 1. Propósito

Valida de forma 100 % offline la extracción, normalización, enriquecimiento selectivo y verificación de disponibilidad en `scrapers/kamernet.py`, usando fixtures HTML locales y `httpx.MockTransport`.

## 2. Flujo de datos

- **Entrada:** `tests/fixtures/kamernet_search.html`, `tests/fixtures/kamernet_detail.html` y respuestas HTTP/SSR simuladas (activas, `404`, `410`, `503`, `listingDetails: null`, `isActive: false`).
- **Transformación:** Ejecuta los parsers puros y los métodos `fetch_listings()` y `check_availability()` de `KamernetScraper` sobre un cliente `httpx.MockTransport`.
- **Salida:** Aserciones sobre slugs, URLs, filtrado por candidatos, tolerancia a errores HTTP y detección de anuncios retirados (incluyendo IDs legados sin URL).

## 3. Desglose de clases y funciones

- **`test_city_to_slug_normalizes_aliases_and_spaces`**: comprueba mapeos de ciudad como `The Hague` -> `den-haag`.
- **`test_parse_search_html_merges_listings_and_top_ads`**: asegura la lectura combinada de `listings` y `topAdListings`.
- **`test_summary_to_listing_maps_room_apartment_and_studio`**: verifica el mapeo de `room`, `apartment` y `studio` con sus URLs.
- **`test_apartment_bedrooms_extracted_from_details_or_title`**: comprueba la extracción de dormitorios desde `numOfBedrooms` o texto del título, además de `furnished` y `available_until`.
- **`test_kamernet_scraper_enables_apartments_in_search_categories`**: verifica que `searchCategories` cambia a `1,2,4` cuando se configura `apartment`.
- **`test_detail_enrichment_injects_gender_and_language_tags_for_filters`**: prueba la integración entre el detalle de Kamernet, el formateo de alertas y `filters.evaluate_listing()`.
- **`test_kamernet_scraper_fetches_details_only_for_candidates`**: comprueba el enriquecimiento selectivo y la caída al resumen ante un HTTP `500`.
- **`test_build_fallback_detail_url_extracts_numeric_id`**: valida la URL de respaldo para entradas antiguas sin URL.
- **`test_parse_availability_response_handles_active_inactive_and_errors`**: verifica respuestas `404`/`410`, `500`, HTML sin `__NEXT_DATA__`, `listingDetails: null`, `isActive: false` y extracción de metadatos en anuncios activos.
- **`test_kamernet_scraper_check_availability_legacy_and_errors`**: prueba `check_availability()` en lote con entradas legadas, errores `503` e IDs de otros portales.

## 4. Posibles puntos de fallo

- **Desfase entre fixtures y Kamernet real**: si Kamernet cambia el esquema de `__NEXT_DATA__` en producción, estos tests seguirán pasando hasta actualizar los fixtures con HTML real.
