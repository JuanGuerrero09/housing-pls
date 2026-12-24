# `tests/test_report_helper.py`

## 1. Propósito

Valida de forma 100 % offline la extracción de snapshots de detalle, el troceo seguro de HTML y el envío de tarjetas con botón de borrado en `report_helper.py`.

## 2. Flujo de datos

- **Entrada:** `config.yaml` y `seen.json` temporales en `tmp_path`, respuestas simuladas de Kamernet y Telegram mediante `httpx.MockTransport`.
- **Transformación:** Ejecuta `split_telegram_html()`, `fetch_active_report_payload()` y `send_report_messages()`.
- **Salida:** Aserciones sobre distancia a IHE Delft, descarte de anuncios `404`, división de mensajes largos y presencia de `delete:msg` en los teclados inline.

## 3. Desglose de clases y funciones

- **`test_split_telegram_html_respects_max_length`**: verifica que cada trozo respete `max_length`.
- **`test_fetch_active_report_payload_computes_distance_and_drops_404`**: comprueba el cálculo de distancia Haversine, `furnished`, separación de `404` en `unavailable_ids` y conservación de los activos.
- **`test_send_report_messages_attaches_delete_button`**: confirma que las tarjetas envían `disable_web_page_preview=True` y adjuntan `delete:msg` (junto con `status:dismissed` cuando hay `listing_id`).

## 4. Posibles puntos de fallo

- **Cambios en el esquema JSON de `send-telegram`**: cualquier cambio en las claves `text`, `listing_id` o `deletable` debe reflejarse en estos tests.
