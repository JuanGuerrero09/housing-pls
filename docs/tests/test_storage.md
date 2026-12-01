# `tests/test_storage.py`

## 1. Propósito

Verifica la persistencia de IDs vistos en `storage.py` (`load_seen`, `save_seen` y `filter_new_listings`) usando directorios temporales aislados (`tmp_path` de `pytest`) sin tocar el `seen.json` real del repositorio.

## 2. Flujo de datos

- **Entrada:** Rutas temporales creadas por `tmp_path` y anuncios sintetizados en memoria mediante `_make_listing()`.
- **Transformación:** Simula lectura de archivos inexistentes, vacíos, corruptos, escritura ordenada y deduplicación de lotes.
- **Salida:** Aserciones sobre el contenido del archivo JSON generado y las listas filtradas devueltas.

## 3. Desglose de clases y funciones

- **`_make_listing(listing_id)`**: factoría mínima para crear objetos `Listing` válidos variando únicamente el `id`.
- **`test_load_seen_returns_empty_set_when_file_missing` y `..._when_file_empty`**: aseguran arranque limpio en la primera ejecución o ante archivos vacíos.
- **`test_load_seen_raises_on_invalid_structure`**: verifica que un JSON que no sea lista de strings falle explícitamente con `ValueError`.
- **`test_save_and_load_seen_roundtrip_is_sorted`**: confirma la creación automática de carpetas padre, el orden alfabético en disco y la lectura equivalente.
- **`test_filter_new_listings_excludes_seen_and_deduplicates_batch`**: valida que se excluyen tanto los IDs ya vistos como los duplicados dentro del mismo lote.

## 4. Posibles puntos de fallo

- **Cambios en el formato de `seen.json`**: si en el futuro `seen.json` evoluciona de lista simple a un objeto JSON con metadatos (ej. fecha de detección), habrá que actualizar `load_seen`, `save_seen` y estos tests en conjunto.
