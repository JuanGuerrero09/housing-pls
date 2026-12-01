# `main.py`

## 1. Propósito

Es el punto de entrada *one-shot* del bot. Orquesta de forma secuencial la carga de variables de entorno y `config.yaml`, la ejecución de los scrapers registrados, el filtrado de anuncios, la deduplicación contra `seen.json`, el envío de alertas (o impresión en `--dry-run`) y la actualización del historial.

## 2. Flujo de datos

1. Carga `.env` (`load_dotenv()`), lee `config.yaml` (`load_config()`) y carga `SeenState` desde `seen.json` (`load_state()`).
2. Si no está en `--dry-run`, consulta `process_telegram_updates()` para aplicar clics de botones inline (`dismissed` / `pending` / `unreviewed`) y detectar `/pendientes`.
3. Construye `FilterConfig`, ejecuta los scrapers de `get_scrapers()`, filtra con `filter_listings()` y descarta los ya vistos con `filter_new_listings()`.
4. Envía solo los anuncios nuevos mediante `notify_listings()` (con botones inline) y los registra como `unreviewed`.
5. Si corresponde el resumen diario (`daily_digest.enabled` y hora UTC >= `hour_utc` una vez al día) o el usuario pidió `/pendientes`, envía un único resumen HTML.
6. Guarda `seen.json` con `save_state()` si hubo cambios.

## 3. Desglose de clases y funciones

- **`load_config(path)`**: usa `yaml.safe_load` y valida que el documento raíz sea un `dict`.
- **`get_scrapers(config, use_mock)`**: punto único de registro de scrapers activos. Por defecto instancia `KamernetScraper` con las ciudades y topes de precio de `config.yaml`; con `--mock` devuelve `[MockScraper()]` para pruebas offline.
- **`collect_listings(scrapers)`**: ejecuta cada scraper dentro de un `try/except` independiente para que el fallo de un portal no impida procesar los demás.
- **`run(config_path, seen_path, dry_run, use_mock)`**: contiene toda la lógica de orquestación desacoplada de `argparse`, lo que facilita probarla programáticamente.
- **`parse_args()` y `main()`**: configuran la interfaz CLI (`--dry-run`, `--mock`, `--config`, `--seen-file`) y el formato de logs.

## 4. Posibles puntos de fallo

- **`config.yaml` ausente o con sintaxis YAML inválida**: lanzará `FileNotFoundError`, `yaml.YAMLError` o `ValueError`. Verificar la ruta con `--config` y la indentación del archivo.
- **Fallo de red o credenciales al ejecutar sin `--dry-run`**: si faltan `TELEGRAM_BOT_TOKEN` o `TELEGRAM_CHAT_ID` y hay anuncios nuevos, `notify_listings()` lanzará `ValueError` y `seen.json` no se modificará para evitar perder alertas.
