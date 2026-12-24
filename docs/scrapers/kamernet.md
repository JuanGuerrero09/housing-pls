# `scrapers/kamernet.py`

## 1. Propósito

Implementa el scraper de Kamernet con peticiones HTTP directas mediante `httpx`, sin navegadores headless ni dependencias externas de parseo HTML. Extrae el JSON SSR embebido en `<script id="__NEXT_DATA__">` tanto para descubrir anuncios nuevos como para comprobar si los anuncios ya guardados siguen disponibles.

## 2. Flujo de datos

1. **Entrada:** Lista de ciudades objetivo (de `config.yaml`) y precios máximos por tipo (`room`, `studio`), o un diccionario de entradas activas de `seen.json` para `check_availability()`.
2. **Búsqueda por ciudad con paginación:** Envía peticiones `GET` a `https://kamernet.nl/en/for-rent/properties-<slug>?radius=1&searchCategories=1,4&pageNo=<n>` (hasta `max_pages=3`, parando al alcanzar `total`).
3. **Extracción y enriquecimiento selectivo:** `parse_search_page()` lee `findListingsResponse` (`listings`, `topAdListings` y `total`). Solo para candidatos que cumplen ciudad, tipo y precio se descarga la página de detalle para leer título, descripción, `isRegistrationAllowed`, coordenadas, fecha de publicación y restricciones de género o idioma.
4. **Verificación de disponibilidad:** `check_availability()` consulta la URL guardada del anuncio (o una URL de respaldo construida por ID numérico cuando la entrada es legada y no tiene URL) y analiza el código HTTP y `__NEXT_DATA__`.
5. **Salida:** `list[Listing]` normalizados con `id="kamernet-<listingId>"` o `dict[str, AvailabilityResult]`.

## 3. Desglose de clases y funciones

- **`city_to_slug()`**: normaliza nombres de ciudad al slug de Kamernet (`"The Hague"` -> `"den-haag"`).
- **`build_fallback_detail_url(listing_id)`**: construye `https://kamernet.nl/en/for-rent/room-nl/listing/room-<id>` a partir de `kamernet-<id>`. Kamernet resuelve el anuncio por su ID numérico aunque no se conozcan la ciudad ni la calle, lo que permite comprobar y limpiar entradas antiguas sin URL.
- **`extract_next_data()` / `parse_search_html()` / `parse_detail_html()`**: funciones puras de parseo HTML/JSON probables offline con fixtures.
- **`parse_availability_response(status_code, html, fallback_url)`**: marca `available=False` ante HTTP `404`/`410`, `hasError404=True`, `listingDetails=None`, `isActive=False` o `isBlocked=True`. Ante `5xx`, errores de red o HTML sin `__NEXT_DATA__`, devuelve `available=None` para no borrar anuncios válidos por un fallo temporal. Si sigue activo, devuelve también título, ciudad, precio, tipo y URL canónica para completar entradas incompletas.
- **`_build_description_from_details()`**: traduce `candidateGenderId == 2` a `[Kamernet: female only]` y `desiredTenantLanguagesSpokenID == [1]` a `[Kamernet: dutch only]` para que `filters.py` los filtre.
- **`KamernetScraper(BaseScraper)`**: gestiona `fetch_listings()`, `check_availability()` y `fetch_detail_snapshots()` reutilizando una única sesión `httpx.Client` (o un cliente inyectado en tests). Calcula `searchCategories` dinámicamente según los tipos presentes en `max_prices` (`1,4` o `1,2,4` cuando se habilita `apartment`), extrae dormitorios desde `numOfBedrooms` o el título/descripción, y mapea `furnishingId` y `availabilityEndDate`.

## 4. Posibles puntos de fallo

- **Cambio en la estructura de `__NEXT_DATA__`**: si Kamernet renombra `findListingsResponse` o `listingDetails`, los parsers devolverán error o `available=None`. En ese caso conviene guardar un HTML real en scratch e inspeccionar las claves raíz.
- **Cambio de códigos numéricos (`listingType`, `candidateGenderId`, `desiredTenantLanguagesSpokenID`)**: revisar un anuncio real si algún filtro deja de dispararse.
- **Bloqueos HTTP (`403` / `429`) o reto antibot**: `check_availability()` trata estos códigos como `available=None` (sin falsos positivos) y deja el rastro en logs.
