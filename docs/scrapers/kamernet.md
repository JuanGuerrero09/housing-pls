# `scrapers/kamernet.py`

## 1. Propósito

Implementa el scraper real de **Kamernet** siguiendo la política ligera de scraping: peticiones HTTP directas con `httpx` sin navegadores *headless* ni dependencias externas de parseo HTML, extrayendo el estado SSR embebido en `<script id="__NEXT_DATA__">`.

## 2. Flujo de datos

1. **Entrada:** Lista de ciudades objetivo (de `config.yaml`) y topes de precio por tipo (`room`, `studio`).
2. **Búsqueda por ciudad con filtros en servidor y paginación:** Realiza peticiones `GET` a `https://kamernet.nl/en/for-rent/properties-<slug>?radius=1&searchCategories=1,4&pageNo=<n>` (hasta `max_pages=3`, deteniéndose automáticamente cuando se alcanza `total`). Esto evita que el radio por defecto (5 km) y los apartamentos caros desplacen las habitaciones y estudios de la ciudad a páginas posteriores.
3. **Extracción de resúmenes:** `parse_search_page()` lee `props.pageProps.targetPageProps.findListingsResponse` (`listings`, `topAdListings` y `total`).
4. **Enriquecimiento selectivo:** Solo para candidatos que coincidan con ciudad, tipo (`room`/`studio`) y presupuesto máximo, `KamernetScraper` consulta la página de detalle del anuncio para obtener título completo, descripción, `isRegistrationAllowed`, coordenadas (`postalCodeLat`/`postalCodeLong`), fecha de publicación (`publishDate`/`createDate`), género requerido y lenguas requeridas.
5. **Salida:** `list[Listing]` normalizados con `id="kamernet-<listingId>"`, listos para `filters.py`.

## 3. Desglose de clases y funciones

- **`city_to_slug()`**: normaliza nombres de ciudad a slugs de Kamernet (ej. `"The Hague"` -> `"den-haag"`).
- **`extract_next_data()` / `parse_search_html()` / `parse_detail_html()`**: funciones puras que parsean el HTML recibido sin depender de la red, lo que permite testearlas directamente contra fixtures locales.
- **`LISTING_TYPE_MAP` (`{1: "room", 4: "studio"}`)**: descarta apartamentos completos (`2`) u otros tipos fuera del alcance del bot.
- **`_build_description_from_details()`**: combina descripciones en inglés/neerlandés y traduce restricciones estructuradas de Kamernet (`candidateGenderId == 2` -> `[Kamernet: female only]`, `desiredTenantLanguagesSpokenID == [1]` -> `[Kamernet: dutch only]`) para que `filters.py` las filtre automáticamente sin acoplarse a Kamernet.
- **`KamernetScraper(BaseScraper)`**:
  - `_is_detail_candidate()` evita hacer peticiones de detalle innecesarias sobre anuncios caros o de ciudades vecinas (Kamernet suele mezclar resultados de Rotterdam o Zoetermeer), respetando los servidores del portal.
  - Si falla una página de detalle concreta, registra un `warning` y conserva el resumen básico sin interrumpir el resto del lote.

## 4. Posibles puntos de fallo

- **Cambio en la estructura de `__NEXT_DATA__`**: si Kamernet migra a React Server Components (App Router) o renombra `findListingsResponse` / `listingDetails`, `extract_next_data()` o `parse_detail_html()` lanzarán `ValueError`. Para depurarlo, guardar un HTML real en scratch e inspeccionar las claves raíz del script JSON.
- **Cambio de códigos numéricos (`listingType`, `candidateGenderId`, `desiredTenantLanguagesSpokenID`)**: verificar contra un anuncio real en el navegador si los IDs cambian.
- **Bloqueos HTTP (`403` / `429`) o Cloudflare**: si en el futuro Kamernet activa un reto antibot, revisar los códigos de estado en los logs y evaluar con el usuario antes de añadir herramientas más pesadas.
