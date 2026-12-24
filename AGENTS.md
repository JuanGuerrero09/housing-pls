# AGENTS.md: Delft Room Monitor Bot (Blueprint & Restoration Spec)

This file is both the working ruleset and a self-contained blueprint to rebuild the entire project from scratch if the repository is deleted.

## 1. Project Goal

A one-shot Python script that runs on a schedule in **GitHub Actions** and sends **Telegram** alerts when rooms or studios become available in **Delft, Rijswijk, Den Haag (The Hague), and Schiedam** for a target move-in window (default: early to mid February).

It supports:
- Lightweight scraping of **Kamernet** with `httpx` (no Playwright, no BeautifulSoup).
- Dual-budget filtering (`room` vs `studio` with mandatory municipal registration).
- Distance calculation from any configurable point of interest (`relevant_site`, e.g., IHE Delft).
- Publication timestamp display (`published_at`).
- Telegram inline buttons (`dismissed`, `pending`, `unreviewed`) synced via `getUpdates`, plus a daily digest and on-demand `/pendientes` command.
- Persistence in `seen.json` committed back by GitHub Actions.

---

## 2. Mandatory Stack & Tooling

- **Python:** `>=3.11`
- **Package & environment manager:** `uv` (always use `uv init`, `uv add`, `uv run`; never use `pip` directly).
- **Runtime dependencies:** `httpx`, `pyyaml`, `python-dotenv`.
- **Dev dependencies:** `ruff`, `pytest`.
- **Telegram integration:** Direct HTTP `POST` calls to the Telegram Bot API with `httpx` (`sendMessage`, `getUpdates`, `answerCallbackQuery`). Do not install bot frameworks (`python-telegram-bot`, `aiogram`, etc.).

Before finishing any task, run and verify all three commands pass with zero errors:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

Configure `pyproject.toml` with:
- `[tool.pytest.ini_options]`: `pythonpath = ["."]`, `testpaths = ["tests"]`.
- `[tool.ruff]`: `target-version = "py311"`, `line-length = 88`, `lint.select = ["E", "F", "I", "UP", "B"]`.

---

## 3. Repository Layout

```text
.
├── AGENTS.md
├── README.md
├── config.yaml
├── .env.example
├── .gitignore
├── pyproject.toml
├── main.py
├── filters.py
├── storage.py
├── notifier.py
├── seen.json                  # Runtime state (updated by bot / GitHub Actions)
├── scrapers/
│   ├── __init__.py
│   ├── base.py                # Listing dataclass + BaseScraper ABC
│   ├── mock.py                # Offline 3-listing mock scraper (--mock)
│   └── kamernet.py            # Real Kamernet SSR __NEXT_DATA__ scraper
├── .github/workflows/
│   └── monitor.yml            # Scheduled GitHub Actions workflow
├── tests/
│   ├── fixtures/
│   │   ├── listings.json
│   │   ├── kamernet_search.html
│   │   └── kamernet_detail.html
│   ├── test_filters.py
│   ├── test_storage.py
│   ├── test_kamernet.py
│   └── test_notifier.py
└── docs/                      # Mirror Spanish markdown docs for every .py file
```

---

## 4. Search & Filter Rules (`config.yaml` and `filters.py`)

Default criteria in `config.yaml`:
- **Cities:** `Delft`, `Rijswijk`, `Den Haag`, `The Hague`, `Schiedam` (matched case-insensitively).
- **Dual/tiered budget (`budgets`):**
  - `room`: `max_price: 700`, `require_registration: false` (still rejected if `registration is False`).
  - `studio`: `max_price: 1000`, `require_registration: true` (must have `registration is True`; both `False` and `None` are rejected so only *huurtoeslag*-eligible studios pass).
  - `apartment`: `max_price: 2400`, `require_registration: false`, `max_price_by_bedrooms: {2: 1700, 3: 2400}` (rejects 1BR or unknown bedroom counts; 4+BR uses the highest cap).
- **Target move-in window (`target_move_in`):** `earliest` and `latest` as ISO `YYYY-MM-DD` strings. If a listing's `available_from` is `None` or not valid ISO, do not reject it.
- **Exclusion keywords (`exclude_keywords`, matched case-insensitively against `title + " " + description`):**
  - Registration: `no registration`, `geen inschrijving`, `registration not possible`, `inschrijving niet mogelijk`.
  - Profile/language: `female only`, `girls only`, `alleen vrouwen`, `dutch only`, `dutch speaking`, `dutch speakers only`, `dutch speaker only`, `alleen nederlands`, `alleen nederlandstalig`.
- **Generic reference point (`relevant_site`):**
  - `name` (e.g., `"IHE Delft"`), `latitude` (`52.0086`), `longitude` (`4.3568`), optional `max_distance_km` (commented out by default).
  - Compute straight-line distance with stdlib `math` (Haversine, Earth radius `6371.0` km). Show distance in Telegram alerts when the listing has coordinates; reject in `filters.py` only if `max_distance_km` is set.
- **Daily digest (`daily_digest`):** `enabled: true`, `hour_utc: 18` (19:00 CET).

---

## 5. Data Model & Scraper Architecture (`scrapers/base.py`)

All scrapers inherit from `BaseScraper` (`name: str`, `fetch_listings() -> list[Listing]`) and return frozen `Listing` dataclasses:

- `id: str` (prefixed with source, e.g., `kamernet-2422302`)
- `title: str`
- `price: float`
- `property_type: Literal["room", "studio"]`
- `city: str`
- `url: str`
- `source: str`
- `available_from: str | None = None` (`YYYY-MM-DD`)
- `registration: bool | None = None`
- `description: str = ""`
- `latitude: float | None = None`
- `longitude: float | None = None`
- `published_at: str | None = None` (`YYYY-MM-DD HH:MM`)

`MockScraper` (`scrapers/mock.py`) returns 3 deterministic listings (1 valid room <= 700, 1 valid studio <= 1000 with registration, 1 listing that fails exclusion filters) and is selectable via `main.py --mock`.

---

## 6. Kamernet Scraping Specification (`scrapers/kamernet.py`)

### Scraping Policy (Strict)
1. Always use lightweight HTTP requests (`httpx`) first.
2. Never add `playwright` or headless browsers without explicit user authorization. If a portal adds Cloudflare or heavy JS rendering, stop and report the exact error first.
3. Respect portal servers: avoid aggressive loops or unnecessary detail fetches.

### Verified Kamernet SSR Contract (as of Dec 2026)
Kamernet renders Next.js SSR HTML with `<script id="__NEXT_DATA__" type="application/json">` and returns `200 OK` directly to `httpx` with standard browser `User-Agent` / `Accept-Language` headers (no Cloudflare).

1. **Search endpoint:**
   - `GET https://kamernet.nl/en/for-rent/properties-{city_slug}?radius=1&searchCategories=1,4&pageNo={n}`
   - City slug mapping: `"The Hague"` and `"Den Haag"` both map to `"den-haag"` (deduplicate slugs).
   - `radius=1` restricts results to the city itself (default `radius=5` mixes Rotterdam/Zoetermeer).
   - `searchCategories` is derived dynamically from configured `budgets` (`1,4` for rooms/studios, `1,2,4` when `apartment` is enabled).
   - `LISTING_TYPE_MAP` maps `1 -> "room"`, `2 -> "apartment"`, `4 -> "studio"`. For apartments, extract `bedrooms` from `listingDetails.numOfBedrooms` (with regex fallback on title/description). Also extract `available_until` (`availabilityEndDate`) and `furnished` (`furnishingId`: `1=unfurnished`, `2=upholstered`, `4=furnished`).
   - Paginate `pageNo` from `1` to `max_pages=3` (17 listings per page), stopping early once `seen_for_city >= total` or a page is empty.
   - JSON path: `props.pageProps.targetPageProps.findListingsResponse` containing `listings`, `topAdListings`, and `total`.
   - Summary fields: `listingId`, `listingType` (`1 -> "room"`, `4 -> "studio"`), `street`, `streetSlug`, `city`, `citySlug`, `totalRentalPrice`, `availabilityStartDate`.
   - Listing URL format: `https://kamernet.nl/en/for-rent/{type}-{citySlug}/{streetSlug}/{type}-{listingId}`.
2. **Selective detail enrichment:**
   - Only fetch the listing detail page for candidates matching allowed city, supported `listingType`, and `totalRentalPrice <= max_price[type]`.
   - If a detail page returns HTTP `500` or times out, log a warning and fall back to the search summary without failing the run.
   - JSON path: `props.pageProps.targetPageProps.listingDetails`.
   - Detail fields:
     - `englishTitle` / `dutchTitle`, `englishDescription` / `dutchDescription`.
     - `isRegistrationAllowed` (`bool | None` -> `Listing.registration`).
     - `candidateGenderId`: `2` means female only (append `"[Kamernet: female only]"` to `description` so `filters.py` rejects it).
     - `desiredTenantLanguagesSpokenID`: `[1]` means Dutch only (append `"[Kamernet: dutch only]"` to `description`).
     - `postalCodeLat`, `postalCodeLong` -> `latitude`, `longitude` (ignore `0`).
     - `publishDate` (fallback `createDate`) -> `published_at` formatted as `YYYY-MM-DD HH:MM`.
3. **Availability verification and legacy backfill:**
   - Before sending the daily digest or handling `/pendientes`, `/revisar`, or `/limpiar`, check active (`pending`/`unreviewed`) Kamernet items not already present in the current run's scraped results.
   - Entries missing a URL (legacy IDs) can be checked via `https://kamernet.nl/en/for-rent/room-nl/listing/room-{id}`, because Kamernet resolves detail pages by numeric ID for both rooms and studios.
   - Mark as unavailable (`available=False`) on HTTP `404`/`410`, `hasError404=true`, `listingDetails=null`, `isActive=false`, or `isBlocked=true`. Treat `5xx`, `429`, timeouts, or missing `__NEXT_DATA__` as unknown (`available=None`) so transient failures never remove valid listings.
   - When an active entry lacks metadata, backfill `title`, `city` (`computedCityName`), `price`, `property_type`, and canonical `url` from `listingDetails`.

---

## 7. State Persistence & Telegram Workflow (`storage.py`, `notifier.py`, `main.py`)

### `seen.json` Schema (`SeenState`)
```json
{
  "last_update_id": 123456789,
  "last_digest_date": "2026-12-01",
  "items": {
    "kamernet-2422327": {
      "status": "unreviewed",
      "title": "...",
      "city": "Den Haag",
      "price": 660.0,
      "property_type": "room",
      "url": "https://kamernet.nl/..."
    }
  }
}
```
- Valid statuses: `unreviewed`, `pending`, `dismissed`, `unavailable`. Only `unreviewed` and `pending` appear in digests and availability checks (`unavailable` stays in `seen_ids` to prevent duplicate alerts).
- `load_state()` must migrate legacy `list[str]` files automatically.

### Telegram Integration (`notifier.py`)
- Always `.strip()` `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (GitHub Secrets frequently include a trailing `\n`, which otherwise causes `httpx.InvalidURL`).
- Format messages with `parse_mode="HTML"` and `html.escape()`. Include title, price, type, city, distance to `relevant_site` (if coordinates exist), `available_from`, `published_at`, registration status, source, and link.
- Attach a 3-button inline keyboard to every new alert:
  - `❌ Descartar` (`status:dismissed:{id}`)
  - `⏳ Pendiente` (`status:pending:{id}`)
  - `🔁 Revisar luego` (`status:unreviewed:{id}`)
- At the start of each non-dry-run execution, paginate `POST /getUpdates` (`timeout=0`, `limit=100`, `offset=last_update_id+1`), ignore any `chat_id` that does not match `TELEGRAM_CHAT_ID`, apply callbacks and commands in chronological order (including `delete:msg` via `POST /deleteMessage` with 48h `editMessageText` fallback), call `POST /answerCallbackQuery`, and update touched non-deleted messages via `POST /editMessageReplyMarkup` for persistent visual confirmation.
- `report_helper.py` provides `fetch-active` (reads fresh Kamernet details without mutating `seen.json`) and `send-telegram` (sends formatted daily report cards with `✅ Leído (borrar)` buttons) for the Antigravity scheduled automation, paired with local gitignored `profile.md`.
- Supported commands: `/pendientes`, `/revisar` (up to 10 individual cards), `/limpiar`, `/descartar_sin_revisar`, and `/ayuda` (`/help`).
- Send chunked interactive HTML digests (`build_digest_messages`, up to 8 items per message, `disable_web_page_preview=True`) with per-item inline buttons and a `bulk:dismiss_unreviewed` button on the last `unreviewed` chunk, once `now_utc.hour >= daily_digest.hour_utc` (once per UTC day via `last_digest_date`, only updated on successful delivery) or on demand via `/pendientes`.

### CLI (`main.py`)
Supports `--dry-run` (prints alerts without calling Telegram or writing `seen.json`), `--mock`, `--config`, and `--seen-file`.

---

## 8. GitHub Actions (`.github/workflows/monitor.yml`)

- Trigger: `schedule: - cron: "*/20 6-22 * * *"` (~1,530 min/month, fits within the 2,000 min/month free tier on private repos; change to `"*/15 * * * *"` if the repo is public) plus `workflow_dispatch`.
- `permissions: contents: write` and `concurrency: { group: housing-monitor, cancel-in-progress: false }`.
- Steps: `actions/checkout@v4`, `astral-sh/setup-uv@v5` (`enable-cache: true`), `uv sync --locked`, `uv run python main.py` with `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` from Secrets, then auto-commit and push `seen.json` (`chore: update seen.json [skip ci]`) only if modified.

---

## 9. Testing & Documentation Rules

- **Offline tests only (`pytest`):** All tests must use local fixtures in `tests/fixtures/` and `httpx.MockTransport` (zero live internet or Telegram calls).
- **Mirror docs (`docs/`):** For every Python file created or modified, create or update a matching Spanish Markdown file under `docs/` explaining: (1) Purpose, (2) Data flow, (3) Classes/functions and design choices, (4) Failure modes and debugging.
- **Security:** Never commit `.env` or real tokens. Keep `.env` in `.gitignore` and maintain `.env.example`.
