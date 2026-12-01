# `storage.py`

## 1. Propósito

Gestiona el historial persistente de anuncios ya notificados en `seen.json` para garantizar que el bot *one-shot* no envíe alertas duplicadas en ejecuciones sucesivas (por ejemplo, cada 15 minutos en GitHub Actions).

## 2. Flujo de datos

- **Entrada:** Ruta al archivo JSON (`seen.json`), lista de `Listing` filtrados y conjunto de IDs vistos (`set[str]`).
- **Transformación:**
  - `load_seen()` lee el JSON del disco y lo convierte en un `set[str]` para búsquedas en O(1).
  - `filter_new_listings()` descarta anuncios cuyo `id` ya está en `seen_ids` o repetido dentro del mismo lote.
  - `save_seen()` serializa el conjunto actualizado como lista JSON ordenada alfabéticamente.
- **Salida:** Lista de anuncios genuinamente nuevos (`list[Listing]`) y archivo `seen.json` actualizado en disco.

## 3. Desglose de clases y funciones

- **`SeenState` (`load_state` / `save_state`)**: almacena en `seen.json` un objeto JSON con `last_update_id`, `last_digest_date` y un diccionario `items` donde cada anuncio guarda su estado (`unreviewed`, `pending` o `dismissed`) y metadatos básicos (`title`, `city`, `price`, `url`) para el resumen diario. Si detecta el formato legado (lista simple de IDs), lo migra automáticamente en memoria.
- **`load_seen(path)`**: envoltorio sobre `load_state(path).seen_ids` para obtener el conjunto de IDs ya vistos en O(1).
- **`save_seen(seen_ids, path)`**: crea directorios padre si no existen y ordena los IDs (`sorted(seen_ids)`) con indentación y salto de línea final. Ordenar la salida produce diffs limpios y predecibles en Git.
- **`filter_new_listings(listings, seen_ids)`**: además de consultar `seen_ids`, mantiene un `batch_ids` temporal para deduplicar si un mismo portal devuelve dos veces el mismo anuncio en la misma ejecución.

## 4. Posibles puntos de fallo

- **`seen.json` corrupto manualmente o tras un conflicto de merge en Git**: `json.loads` lanzará `JSONDecodeError` o `load_seen` lanzará `ValueError`. Para depurar, inspeccionar `seen.json` y verificar que sea un array JSON válido de strings (`["id-1", "id-2"]`).
- **Permisos de escritura en CI**: si el entorno no tiene permisos sobre la ruta indicada con `--seen-file`, `save_seen()` fallará con `PermissionError`.
