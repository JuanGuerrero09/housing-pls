# `tests/test_main.py`

## 1. Propósito

Valida de forma 100 % offline la orquestación completa en `main.py`: limpieza de anuncios no disponibles, ejecución cronológica de acciones de Telegram, respuesta a comandos (`/pendientes`, `/revisar`, `/limpiar`) y manejo seguro de `last_digest_date` ante fallos de envío.

## 2. Flujo de datos

- **Entrada:** Archivos temporales `config.yaml` y `seen.json` en `tmp_path`, un scraper de prueba (`_StubScraper`) y funciones de Telegram sustituidas con `monkeypatch`.
- **Transformación:** Ejecuta `prune_unavailable_items()` y `main.run()` simulando combinaciones de botones individuales, descarte masivo, anuncios caídos y errores de red.
- **Salida:** Aserciones sobre el `seen.json` final y los mensajes generados hacia Telegram.

## 3. Desglose de clases y funciones

- **`_StubScraper`**: implementación mínima de `BaseScraper` que registra qué IDs se comprobaron en `check_availability()`.
- **`test_prune_unavailable_items_skips_scraped_and_backfills_live`**: verifica que los anuncios ya presentes en el scrape actual no generan peticiones extra, que las entradas legadas vivas se rellenan y que las caídas pasan a `unavailable`.
- **`test_run_applies_actions_in_order_prunes_and_sends_interactive_digest`**: confirma que marcar `pending` y luego pulsar descarte masivo en la misma tanda conserva el `pending`, limpia caídos y envía el resumen con botones y `disable_web_page_preview=True`.
- **`test_run_review_and_cleanup_commands`**: prueba `/limpiar` y `/revisar` en conjunto.
- **`test_run_does_not_mark_digest_sent_when_telegram_fails`**: asegura que `last_digest_date` permanece en `None` si falla el envío del resumen diario para reintentarlo en la siguiente ejecución.
- **`test_run_deletes_message_on_read_button_and_skips_keyboard_edit`**: comprueba que `delete_message` llama a `delete_telegram_message()` y excluye ese `message_id` de `sync_telegram_keyboards()`.

## 4. Posibles puntos de fallo

- **Sustitución de funciones vía `monkeypatch`**: si `main.py` cambia el nombre de una función importada (`send_telegram_message`, `process_telegram_updates`, etc.), actualizar el objetivo del `monkeypatch` en este archivo.
