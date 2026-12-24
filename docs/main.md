# `main.py`

## 1. Propósito

Es el punto de entrada one-shot del bot. Coordina en secuencia la lectura de configuración y estado, la aplicación de acciones recibidas desde Telegram, el scraping y filtrado de anuncios nuevos, la limpieza de anuncios que dejaron de estar disponibles y el envío de resúmenes o tarjetas interactivas.

## 2. Flujo de datos

1. Carga `.env`, `config.yaml` y `seen.json` (`load_state()`).
2. Si no está en `--dry-run`, lee `process_telegram_updates()` y aplica `updates.actions` en orden cronológico (cambios de estado individuales, `bulk_dismiss_unreviewed` y borrado de mensajes con `delete_message`). De este modo, si el usuario marca un anuncio como `pending` y luego pulsa "Descartar todos sin revisar" en la misma tanda, el anuncio pendiente se conserva intacto, y los mensajes marcados con `✅ Leído (borrar)` se eliminan del chat.
3. Actualiza los teclados inline de los mensajes tocados (`sync_telegram_keyboards()`), confirma cualquier descarte masivo y responde a `/ayuda` si fue pedido.
4. Ejecuta los scrapers (`collect_listings()`), rellena gratis metadatos faltantes en `seen.json` usando los anuncios scrapeados, filtra y notifica los anuncios nuevos.
5. Cuando toca el resumen diario o el usuario envió `/pendientes`, `/revisar` o `/limpiar`, ejecuta `prune_unavailable_items()` sobre los anuncios activos que no aparecieron en el scrape actual (evitando peticiones extra en las ejecuciones normales cada 20 minutos).
6. Responde a `/limpiar`, envía el resumen interactivo en bloques (`build_digest_messages()`) marcando `last_digest_date` solo si el envío fue exitoso, y atiende `/revisar` enviando hasta 10 tarjetas individuales.
7. Persiste `seen.json` solo si hubo cambios.

## 3. Desglose de clases y funciones

- **`load_config(path)`**: carga y valida `config.yaml` como diccionario.
- **`get_scrapers(config, use_mock)`**: instancia `KamernetScraper` con ciudades y precios máximos, o `MockScraper` con `--mock`.
- **`collect_listings(scrapers)`**: aísla errores por scraper para que un portal caído no bloquee el resto.
- **`prune_unavailable_items(state, scrapers, active_scraped_ids)`**: evita peticiones HTTP para anuncios ya confirmados en el scrape actual, verifica el resto contra cada scraper, repara metadatos de entradas legadas aún vivas y pasa los caídos a `unavailable`.
- **`_send_review_cards(...)`**: envía en lotes controlados (`MAX_REVIEW_CARDS = 10`) las tarjetas individuales de anuncios `unreviewed` al recibir `/revisar`.
- **`run(...)`, `parse_args()` y `main()`**: orquestación desacoplada de la CLI (`--dry-run`, `--mock`, `--config`, `--seen-file`).

## 4. Posibles puntos de fallo

- **`config.yaml` ausente o mal formateado**: falla temprano con `FileNotFoundError`, `yaml.YAMLError` o `ValueError`.
- **Fallo puntual de Telegram al enviar el resumen diario**: `digest_sent_ok` queda en `False` y no se actualiza `last_digest_date`, de modo que el resumen se reintenta automáticamente en la siguiente ejecución.
- **Error temporal de Kamernet durante la limpieza**: `check_availability()` devuelve `available=None` ante `5xx` o timeouts, evitando eliminar anuncios que en realidad siguen activos.
