# `storage.py`

## 1. Propósito

Gestiona el estado persistido en `seen.json` para evitar alertas duplicadas entre ejecuciones de GitHub Actions, guardar el estado de revisión de cada anuncio, registrar el progreso de actualizaciones de Telegram (`last_update_id`) y controlar el envío diario del resumen (`last_digest_date`).

## 2. Flujo de datos

- **Entrada:** Ruta a `seen.json`, listas de `Listing` filtrados, cambios de estado recibidos de Telegram y resultados de disponibilidad de los scrapers.
- **Transformación:**
  - `load_state()` lee el JSON del disco (migrando listas legadas de IDs automáticamente).
  - `filter_new_listings()` excluye anuncios ya registrados o repetidos en el mismo lote.
  - Los métodos de `SeenState` actualizan estados individuales, descartan en bloque anuncios sin revisar, marcan anuncios caídos como `unavailable` y completan metadatos faltantes.
- **Salida:** `SeenState` actualizado y serializado de forma ordenada en `seen.json`.

## 3. Desglose de clases y funciones

- **Estados válidos (`ListingStatus`)**: `unreviewed`, `pending`, `dismissed` y `unavailable`. Los anuncios activos en el resumen son solo `unreviewed` y `pending` (`ACTIVE_STATUSES`). Marcar un anuncio retirado como `unavailable` (en lugar de borrar la clave) lo elimina de los resúmenes y a la vez evita volver a notificarlo si el portal tiene un parpadeo.
- **`SeenState`**:
  - `record_listings(listings)`: guarda anuncios nuevos como `unreviewed` junto con `title`, `city`, `price`, `property_type` y `url`.
  - `backfill_metadata(...)` y `backfill_from_listings(listings)`: rellenan campos vacíos en entradas antiguas (por ejemplo, migradas desde el formato de lista que aparecían como `(?, ?)`).
  - `set_status(listing_id, status)`: cambia el estado de un anuncio individual y devuelve `True` solo si hubo cambio.
  - `get_active_items()`: devuelve las entradas en estado `pending` o `unreviewed` para verificar disponibilidad.
  - `dismiss_all_unreviewed()`: cambia a `dismissed` todos los anuncios en `unreviewed` sin tocar los `pending`.
  - `mark_unavailable(listing_ids)`: pasa a `unavailable` los anuncios activos caídos y devuelve sus metadatos junto con `previous_status` para informar en Telegram si alguno estaba en `pending`.
- **`load_state()` / `save_state()`**: leen y escriben `seen.json` con claves ordenadas para producir diffs limpios en Git.
- **`load_seen()` / `save_seen()` / `filter_new_listings()`**: utilidades de compatibilidad y deduplicación en `O(1)`.

## 4. Posibles puntos de fallo

- **`seen.json` corrupto o conflicto de merge en Git**: `json.loads` lanzará `JSONDecodeError` o `load_state` lanzará `ValueError`. Como GitHub Actions modifica `seen.json` en remoto, conviene hacer `git pull` antes de subir cambios locales.
- **Permisos de escritura en CI**: si el workflow no tiene `contents: write`, el commit automático de `seen.json` fallará y los cambios de estado no persistirán.
