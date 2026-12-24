# `tests/test_storage.py`

## 1. Propósito

Verifica la persistencia y manipulación de estado en `storage.py` usando rutas aisladas de `tmp_path` en `pytest`, sin modificar el `seen.json` real del repositorio.

## 2. Flujo de datos

- **Entrada:** Archivos temporales en `tmp_path` y objetos `Listing` creados con `_make_listing()`.
- **Transformación:** Prueba carga de archivos ausentes/vacíos/inválidos, migración de listas legadas, cambios de estado, marcado como `unavailable`, descarte masivo y relleno de metadatos.
- **Salida:** Aserciones sobre el estado en memoria y la serialización ordenada en disco.

## 3. Desglose de clases y funciones

- **`_make_listing(listing_id)`**: factoría mínima para construir anuncios válidos de prueba.
- **`test_load_seen_returns_empty_set_when_file_missing` y `..._when_file_empty`**: comprueban arranque limpio sin archivo o con archivo vacío.
- **`test_load_seen_raises_on_invalid_structure`**: verifica error `ValueError` ante JSON inválido.
- **`test_save_and_load_seen_roundtrip_is_sorted`**: valida escritura ordenada y creación de carpetas padre.
- **`test_filter_new_listings_excludes_seen_and_deduplicates_batch`**: verifica deduplicación contra `seen_ids` y dentro del mismo lote.
- **`test_load_state_migrates_legacy_list_format`**: comprueba la migración automática de `list[str]` a `SeenState`.
- **`test_seen_state_records_updates_and_persists_statuses`**: prueba persistencia de `pending`, `dismissed`, `last_update_id` y `last_digest_date`.
- **`test_seen_state_marks_unavailable_and_excludes_from_active`**: valida que `mark_unavailable()` pasa solo anuncios activos a `unavailable`, conserva `dismissed` y mantiene los IDs en `seen_ids`.
- **`test_seen_state_dismiss_all_unreviewed_preserves_pending`**: comprueba que el descarte masivo no toca anuncios `pending`.
- **`test_seen_state_backfill_metadata_repairs_legacy_entries`**: verifica el completado de metadatos faltantes sin repetir cambios innecesarios.

## 4. Posibles puntos de fallo

- **Nuevos estados en `ListingStatus`**: si se añade un estado adicional a `VALID_STATUSES`, conviene comprobar también si debe incluirse o excluirse de `ACTIVE_STATUSES`.
