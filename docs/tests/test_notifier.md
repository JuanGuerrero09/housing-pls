# `tests/test_notifier.py`

## 1. Propósito

Verifica de forma 100 % offline los botones inline, los resúmenes interactivos paginados, las tarjetas de `/revisar`, el procesamiento de `getUpdates` y la actualización en sitio de teclados (`editMessageReplyMarkup`) en `notifier.py`.

## 2. Flujo de datos

- **Entrada:** Respuestas simuladas de la API de Telegram vía `httpx.MockTransport` y listas sintéticas de anuncios `pending`, `unreviewed` y `removed_unavailable`.
- **Transformación:** Invoca `build_listing_keyboard()`, `format_daily_digest()`, `build_digest_messages()`, `build_updated_keyboard()`, `sync_telegram_keyboards()`, `format_stored_listing_card()` y `process_telegram_updates()`.
- **Salida:** Aserciones sobre `callback_data`, troceo en bloques, botón de descarte masivo, orden de acciones, filtrado por `chat_id` y peticiones a `editMessageReplyMarkup`.

## 3. Desglose de clases y funciones

- **`test_build_listing_keyboard_has_three_status_buttons`**: comprueba los 3 botones de estado en alertas individuales.
- **`test_format_daily_digest_groups_pending_and_unreviewed`**: valida el resumen de texto clásico y el aviso vacío opcional.
- **`test_process_telegram_updates_handles_callbacks_and_command`**: verifica avance de `offset`, rechazo de otro `chat_id`, `answerCallbackQuery` y detección de `/pendientes`.
- **`test_build_digest_messages_chunks_and_attaches_individual_buttons`**: comprueba división en bloques, botones individuales por fila, botón `bulk:dismiss_unreviewed` en el último bloque y aviso de pendientes desaparecidos.
- **`test_process_telegram_updates_parses_bulk_and_new_commands`**: valida orden cronológico de `actions` y comandos `/revisar@Bot`, `/limpiar` y `/ayuda`.
- **`test_build_updated_keyboard_and_sync_telegram_keyboards`**: comprueba la transformación de filas tras descartar o pasar a pendiente y la llamada HTTP a `/editMessageReplyMarkup`.
- **`test_format_stored_listing_card_handles_complete_and_minimal_entries`**: asegura que `/revisar` formatea tanto entradas completas como legadas mínimas.
- **`test_report_card_keyboard_and_delete_message_callback_and_fallback`**: verifica el botón `delete:msg`, `deleteMessage` y el fallback `editMessageText` tras 48h.
- **`test_format_listing_message_shows_bedrooms_furnished_and_end_date`**: comprueba dormitorios, mobiliario y fecha de fin en alertas.

## 4. Posibles puntos de fallo

- **Cambios en prefijos de `callback_data`**: cualquier cambio en `status:<estado>:<id>` o `bulk:dismiss_unreviewed` debe reflejarse en `notifier.py` y en estos tests.
