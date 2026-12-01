# `tests/test_notifier.py`

## 1. Propósito

Verifica de forma 100 % offline la generación de botones inline, el formateo del resumen diario y el procesamiento de actualizaciones de Telegram (`getUpdates` + `answerCallbackQuery`) en `notifier.py`.

## 2. Flujo de datos

- **Entrada:** Respuestas simuladas de la API de Telegram mediante `httpx.MockTransport` y listas sintéticas de anuncios pendientes/sin revisar.
- **Transformación:** Invoca `build_listing_keyboard()`, `format_daily_digest()` y `process_telegram_updates()`.
- **Salida:** Aserciones verificando `callback_data`, agrupación por estado, seguridad por `chat_id` y detección del comando `/pendientes`.

## 3. Desglose de clases y funciones

- **`test_build_listing_keyboard_has_three_status_buttons`**: comprueba que se generen exactamente las acciones `dismissed`, `pending` y `unreviewed`.
- **`test_format_daily_digest_groups_pending_and_unreviewed`**: valida el caso vacío (`None` vs. mensaje explícito cuando se pide con `/pendientes`) y el formato HTML con enlaces.
- **`test_process_telegram_updates_handles_callbacks_and_command`**: confirma que el `offset` avanza a `102`, que se ignoran clics provenientes de otro `chat_id`, que se responde `answerCallbackQuery` y que `/pendientes` activa `digest_requested`.

## 4. Posibles puntos de fallo

- **Cambios en el formato de `callback_data`**: si se cambia el prefijo `status:<estado>:<id>`, actualizar tanto `notifier.py` como este test.
