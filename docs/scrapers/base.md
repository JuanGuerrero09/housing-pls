# `scrapers/base.py`

## 1. Propósito

Define el contrato común entre cualquier portal inmobiliario y el núcleo del bot (`filters.py`, `storage.py`, `notifier.py` y `main.py`). Así se pueden añadir nuevos portales sin tocar la lógica de filtrado, persistencia ni notificación.

## 2. Flujo de datos

- **Entrada:** Datos crudos obtenidos por cada scraper concreto (HTML, JSON o mocks) y entradas activas de `seen.json` cuando se verifica disponibilidad.
- **Transformación:** Cada subclase de `BaseScraper` normaliza los anuncios en instancias inmutables de `Listing` y, opcionalmente, devuelve resultados `AvailabilityResult` para comprobar si siguen activos.
- **Salida:** `list[Listing]` listo para `filters.py` y `dict[str, AvailabilityResult]` para `main.py`.

## 3. Desglose de clases y funciones

- **`PropertyType` (`Literal["room", "studio"]`)**: restringe los tipos soportados para que las reglas de presupuesto diferenciadas (700 € para habitación frente a 1000 € con registro para estudio) sean explícitas.
- **`AvailabilityResult` (`@dataclass(frozen=True, slots=True)`)**: representa el resultado de comprobar si un anuncio ya guardado sigue activo en su portal. Usa `available: bool | None` (`True` activo, `False` retirado, `None` indeterminado por error temporal) y campos opcionales (`title`, `city`, `price`, `property_type`, `url`) para completar metadatos faltantes en entradas antiguas.
- **`Listing` (`@dataclass(frozen=True, slots=True)`)**: representación inmutable de un anuncio normalizado, con `registration: bool | None`, `description`, `latitude`/`longitude` y `published_at`.
- **`BaseScraper` (`ABC`)**:
  - Define el atributo `name` para identificar el portal en los logs y en el prefijo del ID.
  - Exige implementar `fetch_listings() -> list[Listing]`.
  - Ofrece `check_availability(items)` con implementación por defecto vacía (`{}`), para que cada scraper soporte verificación de disponibilidad solo cuando aplique.

## 4. Posibles puntos de fallo

- **IDs sin prefijo de portal**: si dos portales usan IDs numéricos simples, colisionan en `seen.json` y además `check_availability()` no puede distinguir a qué scraper pertenece cada entrada. Todos los scrapers deben prefijar el ID con `<name>-`.
- **Precios o fechas mal tipadas**: los scrapers deben convertir `price` a `float` y normalizar `available_from` a `YYYY-MM-DD` para que `filters.py` evalúe correctamente el presupuesto y la ventana de mudanza.
