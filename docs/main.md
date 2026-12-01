# `main.py`

## 1. Propósito

Es el punto de entrada *one-shot* del bot. Orquesta de forma secuencial la carga de variables de entorno y `config.yaml`, la ejecución de los scrapers registrados, el filtrado de anuncios, la deduplicación contra `seen.json`, el envío de alertas (o impresión en `--dry-run`) y la actualización del historial.

## 2. Flujo de datos

1. Carga `.env` (`load_dotenv()`) y lee `config.yaml` (`load_config()`).
2. Construye `FilterConfig` y ejecuta todos los scrapers devueltos por `get_scrapers()`.
3. Filtra los anuncios obtenidos con `filter_listings()`.
4. Carga `seen.json` (`load_seen()`) y obtiene solo los nuevos con `filter_new_listings()`.
5. Llama a `notify_listings(..., dry_run=dry_run)`.
6. Si `dry_run=False` y hubo anuncios notificados con éxito, actualiza y guarda `seen.json`.

## 3. Desglose de clases y funciones

- **`load_config(path)`**: usa `yaml.safe_load` y valida que el documento raíz sea un `dict`.
- **`get_scrapers(config, use_mock)`**: punto único de registro de scrapers activos. Por defecto instancia `KamernetScraper` con las ciudades y topes de precio de `config.yaml`; con `--mock` devuelve `[MockScraper()]` para pruebas offline.
- **`collect_listings(scrapers)`**: ejecuta cada scraper dentro de un `try/except` independiente para que el fallo de un portal no impida procesar los demás.
- **`run(config_path, seen_path, dry_run, use_mock)`**: contiene toda la lógica de orquestación desacoplada de `argparse`, lo que facilita probarla programáticamente.
- **`parse_args()` y `main()`**: configuran la interfaz CLI (`--dry-run`, `--mock`, `--config`, `--seen-file`) y el formato de logs.

## 4. Posibles puntos de fallo

- **`config.yaml` ausente o con sintaxis YAML inválida**: lanzará `FileNotFoundError`, `yaml.YAMLError` o `ValueError`. Verificar la ruta con `--config` y la indentación del archivo.
- **Fallo de red o credenciales al ejecutar sin `--dry-run`**: si faltan `TELEGRAM_BOT_TOKEN` o `TELEGRAM_CHAT_ID` y hay anuncios nuevos, `notify_listings()` lanzará `ValueError` y `seen.json` no se modificará para evitar perder alertas.
