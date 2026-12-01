# AGENTS.md — Delft Room Monitor Bot

## 1. Objetivo del proyecto

Script _one-shot_ en Python diseñado para ejecutarse de forma periódica en **GitHub Actions** y enviar alertas por **Telegram** cuando aparezcan habitaciones o estudios disponibles en **Delft, Rijswijk, sur de La Haya (Den Haag) y Schiedam** para mudanza a inicios/mediados de **febrero**.

---

## 2. Stack y herramientas obligatorias

- **Gestor de entorno y paquetes:** `uv` (usar siempre `uv add`, `uv run`, etc.). No usar `pip` directamente.
- **Linter y formateador:** `ruff`.
- **Testing:** `pytest`.
- **Notificaciones:** Petición HTTP `POST` directa a la API de Telegram (`sendMessage`). Prohibido instalar frameworks pesados de bots (`python-telegram-bot`, `aiogram`, etc.).

Antes de dar cualquier tarea por terminada, el agente DEBE ejecutar y verificar que pasen sin errores:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

---

## 3. Criterios de búsqueda (valores por defecto en `config.yaml`)

El módulo `filters.py` debe soportar **dos reglas de presupuesto según el tipo de alojamiento**:

- **Habitación individual (`room`):** Máximo **700 €/mes** (gastos incluidos o estimados).
- **Estudio independiente (`studio`):** Máximo **900–1000 €/mes** (configurar `1000` como tope superior), **solo si permite registro municipal** para optar al subsidio (_huurtoeslag_).
- **Fecha objetivo:** Inicios o mediados de febrero.
- **Palabras clave de exclusión obligatorias (inglés y neerlandés):**
  - Sin registro: `no registration`, `geen inschrijving`, `registration not possible`, `inschrijving niet mogelijk`.
  - Restricciones de perfil: `female only`, `girls only`, `alleen vrouwen`, `dutch only`, `dutch speaking`, `alleen nederlands`.

---

## 4. Arquitectura y orden de portales

- **Portal prioritario:** Empezar directamente por **Kamernet** (`scrapers/kamernet.py`) una vez validado el MVP con el scraper _mock_.
- **Escalabilidad:** Todo scraper debe heredar de `BaseScraper` (`scrapers/base.py`) y devolver objetos estandarizados `Listing` (`id`, `title`, `price`, `property_type`, `city`, `url`, `source`, `available_from`, `registration`). Esto garantiza que añadir Holland2Stay, Pararius o agencias locales en el futuro no requiera modificar `main.py`, `filters.py` ni `notifier.py`.
- **Persistencia:** Historial simple en `seen.json` para evitar notificaciones duplicadas.
- **Modo seguro:** `main.py` debe soportar `--dry-run` (imprime alertas en consola sin enviar a Telegram ni modificar `seen.json`).

---

## 5. Política de scraping (REGLA ESTRICTA)

1. **Siempre lo más sencillo primero:** Priorizar peticiones HTTP ligeras (`httpx` o `curl_cffi`) + `BeautifulSoup` o consumo directo de endpoints JSON/GraphQL internos del portal.
2. **Prohibido usar Playwright sin autorización:** Si Kamernet (u otro portal) bloquea las peticiones con Cloudflare o requiere renderizado JS pesado, **detente, explica exactamente el error técnico encontrado y pide autorización al usuario** antes de añadir `playwright` o navegadores _headless_.
3. **Respeto a los servidores:** No hacer scraping masivo ni bucles agresivos durante el desarrollo.

---

## 6. Reglas de testing (`pytest`)

- Todos los tests de scrapers y filtros deben ejecutarse contra **archivos locales (fixtures)** guardados en `tests/fixtures/` (HTML o JSON de ejemplo).
- Los tests unitarios **nunca** deben hacer peticiones reales a internet ni enviar mensajes reales a Telegram (usar mocks).

---

## 7. Documentación obligatoria por archivo (Aprendizaje)

Por cada archivo de código Python creado o modificado en el proyecto, el agente DEBE crear o actualizar un archivo Markdown explicativo en la carpeta `docs/` replicando la misma estructura de carpetas (por ejemplo: `scrapers/kamernet.py` -> `docs/scrapers/kamernet.md`).

Cada archivo `.md` debe explicar en español y con claridad técnica:

1. **Propósito:** Qué problema resuelve este módulo dentro del bot.
2. **Flujo de datos:** Qué entra, cómo se transforma y qué sale.
3. **Desglose de clases y funciones:** Explicación de las decisiones de diseño clave (no solo repetir el código).
4. **Posibles puntos de fallo:** Qué podría romperse (ej. cambios en selectores HTML o códigos HTTP) y cómo depurarlo.

---

## 8. Seguridad y control de versiones

- Nunca escribir ni commitear tokens reales (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`). Usar `.env` (ignorado en `.gitignore`) y mantener `.env.example` actualizado.
- Preguntar antes de instalar dependencias nuevas que no estén justificadas por la tarea actual.
