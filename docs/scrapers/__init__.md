# `scrapers/__init__.py`

## 1. Propósito

Expone la interfaz pública del paquete `scrapers` para que el resto del bot pueda importar `BaseScraper`, `Listing`, `PropertyType` y los scrapers concretos (`KamernetScraper` y `MockScraper`) de forma limpia y consistente.

## 2. Flujo de datos

No transforma datos en tiempo de ejecución; actúa únicamente como punto de reexportación (`__all__`) de los símbolos definidos en los submódulos de `scrapers/`.

## 3. Desglose de clases y funciones

- **`__all__`**: declara explícitamente qué clases y tipos forman parte de la API pública del paquete (`BaseScraper`, `KamernetScraper`, `Listing`, `MockScraper`, `PropertyType`), facilitando el autocompletado y evitando fugas de símbolos internos.

## 4. Posibles puntos de fallo

- **Importaciones circulares**: si en el futuro un scraper importa desde `scrapers` en lugar de `scrapers.base`, puede producirse un ciclo de importación. Para evitarlo, los submódulos deben importar siempre desde `scrapers.base`.
- **Dependencias opcionales**: si un scraper futuro introduce dependencias externas, importarlo directamente aquí podría fallar si faltan en el entorno. En ese caso conviene mantener la importación en `main.py` o gestionarla con cuidado.
