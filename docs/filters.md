# `filters.py`

## 1. Propósito

Implementa el motor de reglas de negocio del bot. Decide qué anuncios merecen una alerta en Telegram aplicando ciudad permitida, doble presupuesto según tipo (`room` vs. `studio`), requisito de registro municipal, palabras clave de exclusión en inglés/neerlandés y ventana de fecha de entrada.

## 2. Flujo de datos

- **Entrada:** Una lista de `Listing` y la configuración (`FilterConfig` o diccionario proveniente de `config.yaml`).
- **Transformación:** Cada anuncio pasa por `evaluate_listing()`, que verifica secuencialmente ciudad, tipo y presupuesto, registro municipal, palabras prohibidas en título + descripción, y fecha disponible.
- **Salida:** Subconjunto de `list[Listing]` que cumple todas las reglas (o una tupla `(bool, motivo)` cuando se invoca `evaluate_listing()` directamente).

## 3. Desglose de clases y funciones

- **`BudgetRule`**: encapsula `(max_price, require_registration, max_price_by_bedrooms)` por tipo de alojamiento. Además de 700 € para `room` y 1000 € con registro obligatorio para `studio`, `resolve_max_price(bedrooms)` permite fijar topes por número de dormitorios en `apartment` (por ejemplo 1700 € para 2 dormitorios y 2400 € para 3 o más, rechazando apartamentos de 1 dormitorio o sin dato de dormitorios).
- **`RelevantSite` y `haversine_km()`**: modelan el bloque genérico `relevant_site` de `config.yaml` (`name`, `latitude`, `longitude`, y `max_distance_km` opcional) y calculan la distancia en línea recta (fórmula de Haversine con `math` estándar) sin dependencias externas. Si `max_distance_km` está definido y el anuncio trae coordenadas, `evaluate_listing()` descarta los que superen ese radio.
- **`FilterConfig` y `FilterConfig.from_dict()`**: transforma el YAML no tipado en una estructura inmutable normalizada (ciudades y palabras clave en minúsculas, fechas parseadas a `datetime.date`), evitando repetir normalizaciones en cada anuncio.
- **`evaluate_listing(listing, config)`**: devuelve `(True, None)` o `(False, "motivo")`. Separar el motivo de descarte facilita los tests unitarios y la depuración cuando un anuncio esperado no dispara alerta.
  - **Decisión clave de registro**: si `listing.registration is False`, se descarta siempre (incluso en `room`). Si `budget_rule.require_registration` es `True` (caso `studio`), se exige `listing.registration is True`, descartando también los `None` (no especificado) para no alertar sobre estudios sin *huurtoeslag* confirmado.
  - **Decisión clave de fechas**: si `available_from` es `None` o no tiene formato ISO `YYYY-MM-DD`, no se descarta automáticamente para evitar falsos negativos cuando un portal usa texto libre como `"Immediately"`.
- **`matches_filters()` y `filter_listings()`**: envoltorios ergonómicos sobre `evaluate_listing()` para uso directo desde `main.py` o tests.

## 4. Posibles puntos de fallo

- **Variantes de nombres de ciudad**: algunos portales usan `"The Hague"` y otros `"Den Haag"` o añaden códigos postales (`"Delft (Centrum)"`). Actualmente se compara coincidencia exacta en minúsculas; si un portal devuelve sufijos, el scraper debe normalizar `city` antes de crear el `Listing`.
- **Fechas en formato no ISO**: si un scraper devuelve `"01-02-2027"` en lugar de `"2027-02-01"`, `_parse_iso_date()` devolverá `None` y el filtro de fechas se omitirá silenciosamente. Verificar siempre la normalización de fechas en los scrapers.
- **Falsos positivos en keywords**: la búsqueda por subcadena (`keyword in searchable_text`) es rápida y sencilla, pero frases como `"registration not possible"` frente a `"registration possible"` funcionan bien porque la negativa es más específica; evitar añadir palabras demasiado cortas o ambiguas en `config.yaml`.
