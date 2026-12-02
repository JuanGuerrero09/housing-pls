# `notifier.py`

## 1. Propósito

Encapsula el formateo y el envío de alertas de nuevos anuncios a Telegram mediante peticiones HTTP `POST` directas al endpoint `sendMessage`, sin depender de frameworks pesados de bots. También implementa la salida por consola del modo `--dry-run`.

## 2. Flujo de datos

- **Entrada:** Lista de `Listing` nuevos y el flag `dry_run` (además de `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` cuando `dry_run=False`).
- **Transformación:**
  - `format_listing_message()` convierte cada `Listing` en un mensaje HTML seguro escapando todos los campos con `html.escape()`.
  - En modo normal, `send_telegram_message()` envía un `POST` JSON a `https://api.telegram.org/bot<TOKEN>/sendMessage` usando `httpx`.
- **Salida:** Lista de `Listing` notificados con éxito (`list[Listing]`), para que `main.py` solo marque en `seen.json` los anuncios efectivamente enviados.

## 3. Desglose de clases y funciones

- **`format_listing_message(listing, relevant_site=None)`**: elige `parse_mode="HTML"` en lugar de MarkdownV2 porque MarkdownV2 exige escapar numerosos caracteres (`_`, `-`, `.`, `(`, `)`, etc.) frecuentes en títulos y URLs; `html.escape()` hace el formateo más robusto y simple. Incluye la fecha de publicación (`published_at`) y, si se proporciona `relevant_site` y el anuncio incluye `latitude`/`longitude`, añade automáticamente la línea `📏 Distancia a <nombre>: X.X km`.
- **`send_telegram_message(...)`**: realiza la petición `POST` directa, valida el código HTTP con `response.raise_for_status()` y comprueba `body.get("ok")` en la respuesta JSON de Telegram. Permite inyectar un `httpx.Client` para reutilizar conexiones o facilitar mocks en tests.
- **`build_listing_keyboard(listing_id)`**: adjunta 3 botones inline (`❌ Descartar`, `⏳ Pendiente`, `🔁 Revisar luego`) en cada alerta nueva usando `callback_data` compacto (`status:<estado>:<id>`).
- **`process_telegram_updates(...)`**: consulta `POST /getUpdates` con `timeout=0` al inicio de cada ejecución, filtra estrictamente por el `chat_id` configurado, aplica cambios de estado de botones pulsados confirmándolos con `answerCallbackQuery`, y detecta el comando `/pendientes`.
- **`format_daily_digest(...)`**: agrupa en un único mensaje HTML los anuncios `pending` y `unreviewed` para el resumen diario o bajo demanda.
- **`notify_listings(...)`**:
  - En `dry_run=True` imprime las alertas en consola sin exigir credenciales de Telegram ni abrir sockets de red.
  - En modo real valida credenciales antes de enviar, reutiliza una sola instancia de `httpx.Client` para todo el lote y captura errores por anuncio para que un fallo puntual no bloquee el resto de alertas.

## 4. Posibles puntos de fallo

- **Credenciales ausentes, con saltos de línea o inválidas (HTTP 401 / 404)**: `resolve_telegram_credentials()`, `send_telegram_message()` y `process_telegram_updates()` aplican `.strip()` para tolerar saltos de línea accidentales en *GitHub Secrets*. Si faltan credenciales se lanza `ValueError`; si el token es erróneo, Telegram devuelve 401/404.
- **Chat no iniciado o `chat_id` incorrecto (HTTP 400)**: el usuario debe haber pulsado `/start` en el bot antes de que este pueda enviarle mensajes.
- **Límite de frecuencia de Telegram (HTTP 429)**: si un lote contiene decenas de anuncios simultáneos, Telegram puede aplicar *rate limiting*. Para depurar, revisar el cuerpo de error logueado por `logger.exception`.
