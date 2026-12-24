# `report_helper.py`

## 1. Propósito

Provee una interfaz CLI ligera para la Automation diaria de Antigravity: extrae detalles frescos desde Kamernet para los anuncios activos en `seen.json` (sin modificar `seen.json` para evitar conflictos con GitHub Actions) y envía a Telegram las tarjetas de análisis y borradores personalizados con el botón `✅ Leído (borrar)`.

## 2. Flujo de datos

- **Subcomando `fetch-active`:** lee `config.yaml` y `seen.json`, consulta `KamernetScraper.fetch_detail_snapshots()` sobre los anuncios `unreviewed` (y `pending` con `--include-pending`), calcula la distancia al `relevant_site` y emite JSON estructurado con descripciones completas y lista de `unavailable_ids`.
- **Subcomando `send-telegram`:** lee un JSON con tarjetas `{text, listing_id?, deletable?}`, trocea automáticamente textos largos (`split_telegram_html()`), adjunta `build_report_card_keyboard()` y los envía por `send_telegram_message()` (o los imprime en consola con `--dry-run`).

## 3. Desglose de clases y funciones

- **`split_telegram_html(text, max_length=3800)`**: divide textos largos por párrafos manteniendo cada mensaje bajo el límite de 4096 caracteres de Telegram.
- **`fetch_active_report_payload(...)`**: selecciona los anuncios activos más recientes, descarga sus detalles completos en Kamernet y añade `distance_km`.
- **`send_report_messages(...)`**: prepara y envía las tarjetas con `disable_web_page_preview=True`, botón `✅ Leído (borrar)` y botones `❌ Descartar` / `⏳ Pendiente` cuando incluyen `listing_id`.
- **`parse_args()` y `main()`**: definen la CLI (`fetch-active` y `send-telegram`).

## 4. Posibles puntos de fallo

- **Credenciales ausentes en `.env`:** `send-telegram` sin `--dry-run` lanzará `ValueError` si faltan `TELEGRAM_BOT_TOKEN` o `TELEGRAM_CHAT_ID`.
- **HTML mal cerrado generado en una tarjeta:** si el JSON del reporte contiene etiquetas HTML sin cerrar, Telegram devolverá HTTP 400; validar siempre el formato HTML simple (`<b>`, `<i>`, `<code>`, `<a href="...">`).
