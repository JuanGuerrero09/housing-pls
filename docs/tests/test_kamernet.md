# `tests/test_kamernet.py`

## 1. Propósito

Valida de forma 100 % offline la lógica de extracción, normalización y enriquecimiento selectivo de `scrapers/kamernet.py`, usando fixtures HTML locales y `httpx.MockTransport`.

## 2. Flujo de datos

- **Entrada:**
  - `tests/fixtures/kamernet_search.html` (página de búsqueda SSR simulada con `listings` y `topAdListings`).
  - `tests/fixtures/kamernet_detail.html` (página de detalle SSR simulada con `isRegistrationAllowed`, `candidateGenderId=2` y `desiredTenantLanguagesSpokenID=[1]`).
- **Transformación:** Ejecuta los parsers puros y `KamernetScraper.fetch_listings()` contra un `httpx.Client` respaldado por `httpx.MockTransport`.
- **Salida:** Aserciones verificando slugs, URLs construidas, descarte de apartamentos, inyección de etiquetas de género/idioma compatibles con `filters.py`, y tolerancia a errores HTTP 500 en páginas de detalle.

## 3. Desglose de clases y funciones

- **`test_city_to_slug_normalizes_aliases_and_spaces`**: comprueba mapeo de `The Hague` -> `den-haag` y ciudades con espacios.
- **`test_parse_search_html_merges_listings_and_top_ads`**: asegura que se lean tanto `listings` como `topAdListings`.
- **`test_summary_to_listing_skips_apartments_and_maps_room_and_studio`**: comprueba el descarte de `listingType == 2` y el formato de URL de `room` y `studio`.
- **`test_detail_enrichment_injects_gender_and_language_tags_for_filters`**: prueba la integración directa entre `KamernetScraper` y `filters.evaluate_listing()`.
- **`test_kamernet_scraper_fetches_details_only_for_candidates`**: verifica que solo se solicitan detalles para anuncios en ciudad y presupuesto válidos, y que un error HTTP `500` en un detalle no rompe la ejecución.

## 4. Posibles puntos de fallo

- **Desfase entre fixtures y Kamernet real**: si Kamernet cambia su esquema JSON en producción, estos tests seguirán pasando hasta que se actualicen los fixtures locales con una muestra real actualizada.
