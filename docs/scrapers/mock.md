# `scrapers/mock.py`

## 1. Propósito

Proporciona un scraper determinista y sin acceso a red para validar de extremo a extremo el pipeline de la Fase 1 (carga de configuración, filtrado de doble presupuesto, deduplicación y formato de alertas en `--dry-run`).

## 2. Flujo de datos

- **Entrada:** Ninguna (datos embebidos en memoria).
- **Transformación:** Construye tres objetos `Listing` que representan los escenarios clave del bot.
- **Salida:** `list[Listing]` con 3 anuncios:
  1. `mock-room-001`: habitación válida en Delft (650 €, <= 700 €).
  2. `mock-studio-002`: estudio válido en Rijswijk (950 €, <= 1000 €, `registration=True`).
  3. `mock-filtered-003`: habitación en Delft que debe ser descartada (`registration=False`, `"Female only"`, `"no registration"`, `"Geen inschrijving"`).

## 3. Desglose de clases y funciones

- **`MockScraper(BaseScraper)`**: implementa el contrato de `BaseScraper` con `name = "mock"`.
- **`fetch_listings()`**: devuelve siempre la misma lista de 3 anuncios, permitiendo comprobar rápidamente que `filters.py` deja pasar exactamente 2 y descarta el tercero.

## 4. Posibles puntos de fallo

- **Desalineación con `config.yaml`**: si el usuario cambia la ventana de fechas `target_move_in` o las ciudades en `config.yaml`, los anuncios mock podrían quedar filtrados. Para depurarlo, revisar las fechas (`2027-02-01`, `2027-02-10`) y ciudades (`Delft`, `Rijswijk`) definidas en este archivo frente a `config.yaml`.
