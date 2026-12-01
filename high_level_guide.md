Vamos a construir un bot de monitoreo de habitaciones en Países Bajos (Delft, Rijswijk, sur de La Haya y Schiedam) que se ejecute como script _one-shot_ mediante GitHub Actions y envíe alertas por Telegram.

**Arquitectura requerida:**

- `config.yaml`: ciudades, presupuesto máximo, palabras clave de inclusión y exclusión (en inglés y neerlandés).
- `.env.example`: `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`.
- `scrapers/base.py`: modelo de datos estándar `Listing` (`id`, `title`, `price`, `city`, `url`, `source`, `available_from`, `registration`) y clase base abstracta `BaseScraper`.
- `filters.py`: lógica para filtrar por precio y descartar anuncios con palabras bloqueadas (ej. `no registration`, `geen inschrijving`, `female only`, `dutch only`).
- `storage.py`: lectura y escritura en `seen.json` para evitar notificaciones duplicadas.
- `notifier.py`: envío de mensajes a Telegram usando una petición HTTP `POST` directa al endpoint `sendMessage` (sin librerías pesadas de bots).
- `main.py`: orquestador que carga configuración, ejecuta scrapers, filtra, compara con `seen.json`, notifica y actualiza el historial.

**Tarea actual (Fase 1 — MVP):**

1. Crea esta estructura de archivos y un `.gitignore` adecuado.
2. Implementa `base.py`, `filters.py`, `storage.py`, `notifier.py` y `main.py` usando un scraper _dummy_ (`scrapers/mock.py`) que devuelva 2 anuncios de prueba (uno válido y uno que deba ser filtrado).
3. Añade un modo `--dry-run` en `main.py` que imprima los mensajes en consola sin enviarlos a Telegram ni modificar `seen.json`.
4. No implementes scrapers reales todavía ni el workflow de GitHub Actions hasta verificar que esta base funciona.
