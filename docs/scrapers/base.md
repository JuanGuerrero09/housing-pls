# `scrapers/base.py`

## 1. Propósito

Define el contrato común entre cualquier portal inmobiliario y el núcleo del bot (`filters.py`, `storage.py`, `notifier.py` y `main.py`). Gracias a este módulo, añadir nuevos portales (Kamernet, Holland2Stay, Pararius, etc.) no requiere modificar la lógica de filtrado ni de notificación.

## 2. Flujo de datos

- **Entrada:** Datos crudos obtenidos por cada scraper concreto (HTML, JSON o mocks).
- **Transformación:** Cada subclase de `BaseScraper` normaliza la información del portal en instancias inmutables de `Listing`.
- **Salida:** `list[Listing]` con un esquema uniforme listo para pasar a `filters.py`.

## 3. Desglose de clases y funciones

- **`PropertyType` (`Literal["room", "studio"]`)**: restringe los tipos de alojamiento soportados para que las reglas de presupuesto diferenciadas (700 € vs. 1000 € con registro) sean explícitas y verificables por herramientas de tipado.
- **`Listing` (`@dataclass(frozen=True, slots=True)`)**:
  - Se define como `frozen=True` para garantizar inmutabilidad una vez creado el anuncio, evitando mutaciones accidentales entre etapas del pipeline.
  - Se usa `slots=True` para reducir huella de memoria y evitar atributos mal escritos.
  - Incluye `registration: bool | None = None` (tres estados: `True` confirmado, `False` prohibido, `None` no especificado) para distinguir entre "no permite registro" y "no lo menciona", algo crítico en estudios para optar al *huurtoeslag*.
  - Incluye `description: str = ""` opcional para permitir búsqueda de palabras clave de exclusión fuera del título sin romper constructores mínimos.
  - Incluye `latitude: float | None = None` y `longitude: float | None = None` opcionales para calcular la distancia al `relevant_site` configurado en `config.yaml`.
  - Incluye `published_at: str | None = None` opcional para mostrar la fecha/hora de publicación del anuncio en la alerta.
- **`BaseScraper` (`ABC`)**:
  - Define el atributo `name` para identificar el origen en logs y en el campo `source`.
  - Obliga a implementar `fetch_listings() -> list[Listing]` mediante `@abstractmethod`.

## 4. Posibles puntos de fallo

- **IDs no únicos entre portales**: si dos portales usan IDs numéricos simples (por ejemplo `"12345"`), colisionarían en `seen.json`. Cada scraper real debe prefijar el `id` con su nombre de portal (ej. `kamernet-12345`).
- **Precios o fechas mal tipadas**: los scrapers deben convertir `price` a `float` (en euros mensuales) y normalizar `available_from` a formato ISO `YYYY-MM-DD` cuando esté disponible; de lo contrario, el filtrado por fecha no podrá evaluar la ventana objetivo.
