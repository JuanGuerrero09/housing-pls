# `tests/test_filters.py`

## 1. Propósito

Valida de forma determinista y sin acceso a internet todas las reglas de negocio implementadas en `filters.py` usando el fixture local `tests/fixtures/listings.json` y el archivo `config.yaml` del proyecto.

## 2. Flujo de datos

- **Entrada:** `config.yaml` (cargado como `FilterConfig`) y `tests/fixtures/listings.json` (deserializado a un diccionario de `Listing`).
- **Transformación:** Ejecuta `filter_listings()`, `matches_filters()` y `evaluate_listing()` sobre cada caso límite.
- **Salida:** Aserciones verificando tanto el resultado booleano como el código de motivo de descarte.

## 3. Desglose de clases y funciones

- **`filter_config` y `fixture_listings` (fixtures de pytest)**: cargan configuración y datos locales una vez por test, manteniendo el código de prueba conciso y sin dependencias de red.
- **`test_filter_listings_selects_only_valid_entries`**: prueba integral del lote completo verificando que solo pasan los 3 anuncios válidos.
- **`test_room_budget_boundary`**: comprueba el límite exacto de 700 € para `room` y el rechazo por encima de 700 €.
- **`test_studio_requires_registration_and_respects_1000_cap`**: verifica que un `studio` <= 1000 € solo se acepta si `registration=True`, rechazando `False`, `None` y precios > 1000 €.
- **`test_city_filtering`**: verifica el descarte de ciudades fuera de la zona configurada (ej. Utrecht).
- **`test_exclusion_keywords_english_and_dutch`**: test parametrizado que valida palabras bloqueadas en inglés y neerlandés tanto en título como en descripción.
- **`test_move_in_date_window`**: verifica el descarte de anuncios disponibles fuera de la ventana de febrero.
- **`test_apartment_budget_by_bedrooms_rules`**: valida los topes de 1700 € (2 dormitorios) y 2400 € (3+ dormitorios), además del rechazo de 1 dormitorio o sin dato de dormitorios.

## 4. Posibles puntos de fallo

- **Cambios en `config.yaml`**: como el fixture `filter_config` lee el `config.yaml` real del repositorio, modificar presupuestos, ciudades o fechas en `config.yaml` puede hacer fallar estos tests intencionadamente si contradicen las expectativas del fixture. Si cambian los criterios del usuario, actualizar tanto `tests/fixtures/listings.json` como las aserciones correspondientes.
