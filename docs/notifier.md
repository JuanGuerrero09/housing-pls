# `notifier.py`

## 1. Propósito

Gestiona toda la comunicación con la API HTTP de Telegram mediante `httpx` (sin frameworks de bots): formateo de alertas, resúmenes interactivos paginados con botones individuales, tarjetas para `/revisar`, lectura paginada de `getUpdates` y actualización en sitio de teclados inline con `editMessageReplyMarkup`.

## 2. Flujo de datos

- **Entrada:** Anuncios `Listing` nuevos, listas de entradas guardadas en `seen.json`, credenciales de Telegram (`TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`) y actualizaciones pendientes en la cola del bot.
- **Transformación:**
  - `process_telegram_updates()` drena todas las páginas de `POST /getUpdates`, filtra estrictamente por `chat_id`, extrae clics de botones y comandos en orden cronológico y confirma los callbacks con `answerCallbackQuery`.
  - `build_updated_keyboard()` y `sync_telegram_keyboards()` actualizan los botones de los mensajes ya enviados en Telegram mediante `POST /editMessageReplyMarkup` para dar confirmación visual permanente incluso cuando el bot corre cada 20 minutos.
  - `build_digest_messages()` agrupa los anuncios `pending` y `unreviewed` en bloques seguros (máximo 8 anuncios y por debajo del límite de 4096 caracteres de Telegram), con botones individuales por fila y un botón de descarte masivo al final de `Sin revisar`.
- **Salida:** Mensajes HTML enviados a Telegram (o salida por consola en `--dry-run`) y resultados estructurados (`TelegramUpdatesResult`).

## 3. Desglose de clases y funciones

- **`DigestMessage` y `build_digest_messages(...)`**: reemplaza el muro de texto plano único por bloques numerados con `disable_web_page_preview=True`. Cada anuncio lleva su propia fila de botones (`❌ #N Ciudad €Precio` y `⏳ #N Pendiente` o `🔁 #N Sin revisar`), además de un aviso si se limpiaron anuncios no disponibles (destacando aparte los que estaban en `pending`).
- **`build_listing_keyboard(listing_id, current_status=None)`**: genera los 3 botones de estado para alertas y tarjetas de `/revisar`, marcando con `✓` el estado actual cuando se actualiza un mensaje.
- **`build_report_card_keyboard(listing_id=None)` y `delete_telegram_message(...)`**: añaden el botón `✅ Leído (borrar)` (`delete:msg`) en los mensajes detallados del reporte diario. Al pulsarlo, el bot llama a `POST /deleteMessage` y, si el mensaje supera el límite de 48 horas de Telegram, cae automáticamente a `editMessageText` reduciéndolo a `✅ Leído`.
- **`format_stored_listing_card(entry)` y `format_help_message()`**: construyen las tarjetas individuales para `/revisar` y el texto de `/ayuda`.
- **`format_daily_digest(...)`**: mantenido por compatibilidad para generar un resumen en texto plano.
- **`process_telegram_updates(...)`**: pagina `getUpdates` en lotes de hasta 100 eventos y reconoce callbacks `status:<estado>:<id>`, `bulk:dismiss_unreviewed`, `delete:msg`, `noop` y los comandos `/pendientes`, `/revisar`, `/limpiar`, `/descartar_sin_revisar` y `/ayuda` (`/help`).
- **`build_updated_keyboard(...)` y `sync_telegram_keyboards(...)`**: reflejan los cambios en los botones del mensaje original (por ejemplo `✓ #1 Descartado` + `↩️ #1 Restaurar`, o `✓ #2 Pendiente`), permitiendo incluso deshacer un descarte accidental.
- **`notify_listings(...)`**: envía alertas nuevas o las imprime en `--dry-run`.

## 4. Posibles puntos de fallo

- **Credenciales con saltos de línea o ausentes (HTTP 401 / 404)**: todas las funciones aplican `.strip()` sobre token y `chat_id` para tolerar saltos de línea en GitHub Secrets.
- **Límite de 4096 caracteres y 64 bytes de `callback_data`**: `build_digest_messages()` trocea automáticamente por cantidad y longitud (`MAX_TELEGRAM_TEXT_LENGTH = 3800`), y los `callback_data` usan formatos cortos (`status:<estado>:<id>` y `bulk:dismiss_unreviewed`).
- **Expiración de `answerCallbackQuery` en ejecuciones cada 20 min**: Telegram caduca el toast del callback tras unos segundos; por eso `editMessageReplyMarkup` actúa como confirmación visual real y los fallos de `answerCallbackQuery` o `editMessageReplyMarkup` (`message is not modified`) se ignoran de forma segura.
