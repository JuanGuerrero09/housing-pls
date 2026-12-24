# Delft Room Monitor Bot

One-shot Python bot that monitors Kamernet for rooms and studios around Delft (Delft, Rijswijk, Den Haag, Schiedam) and sends filtered alerts to Telegram via GitHub Actions.

## How to Restore This Project From Scratch

If you delete this repository and want to rebuild it later, keep a copy of these two files:
1. `AGENTS.md` (complete technical blueprint, Kamernet scraping contract, Telegram protocol, and tests/docs spec).
2. `config.yaml` (your cities, budgets, dates, keywords, and `relevant_site` coordinates).

To rebuild from scratch:
1. Create a new empty directory and copy `AGENTS.md` (and optionally `config.yaml`) into it.
2. Ask your coding agent: *"Read `AGENTS.md` and rebuild the full project (all modules, Kamernet scraper, Telegram state/digest, GitHub Actions workflow, offline tests, and `docs/`), then verify with `uv run ruff check .`, `uv run ruff format --check .`, and `uv run pytest`."*

## Local Setup

1. Install dependencies with `uv`:
   ```bash
   uv sync
   ```
2. Copy `.env.example` to `.env` and set your Telegram credentials:
   ```env
   TELEGRAM_BOT_TOKEN=your_bot_token_from_botfather
   TELEGRAM_CHAT_ID=your_numeric_chat_id
   ```
   - Create a bot via `@BotFather` (`/newbot`) to get `TELEGRAM_BOT_TOKEN`.
   - Open your bot in Telegram, press **Start**, send `hi`, and fetch `https://api.telegram.org/bot<TOKEN>/getUpdates` (or message `@getmyid_bot`) to get `TELEGRAM_CHAT_ID`.
3. Test locally without sending messages or modifying `seen.json`:
   ```bash
   uv run python main.py --dry-run
   uv run python main.py --mock --dry-run
   ```
4. Run for real:
   ```bash
   uv run python main.py
   ```

## GitHub Actions Setup (Free Automated Runs)

1. Push the repository to GitHub (make sure `.env` is ignored and not committed).
2. Go to **Settings -> Secrets and variables -> Actions** and add:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. Go to **Settings -> Actions -> General -> Workflow permissions** and select **Read and write permissions** (needed to commit `seen.json`).
4. Go to **Actions -> Delft Room Monitor Bot -> Run workflow** to test immediately.

The default schedule (`*/20 6-22 * * *`, every 20 minutes from 07:00 to 23:59 CET) stays under the 2,000 min/month free tier on private repositories. If your repository is public, you can change it to `*/15 * * * *` at zero cost.

## Telegram Controls

- Every new listing includes 3 inline buttons: **Descartar**, **Pendiente**, and **Revisar luego**.
- Button clicks are processed on the next scheduled run, saved in `seen.json`, and reflected visually on the original Telegram message buttons.
- Report cards sent via `report_helper.py` include a **✅ Leído (borrar)** button (`delete:msg`) that removes the message via `deleteMessage` on the next run (or collapses it to `✅ Leído` if older than 48 hours).
- Budgets in `config.yaml` support `room`, `studio` (with mandatory registration), and `apartment` with per-bedroom caps (`max_price_by_bedrooms`, e.g., 2BR <= €1700, 3+BR <= €2400).
- Before sending a summary or running `/pendientes`, `/revisar`, or `/limpiar`, the bot checks Kamernet for active listings not seen in the current scrape, marks removed/404 ones as `unavailable` (so they stop appearing), and repairs missing metadata on older entries.
- The daily summary (sent after `daily_digest.hour_utc`, default `18` UTC) and `/pendientes` split listings into compact chunks with individual inline buttons per item plus a **Descartar todos sin revisar** button.
- Available bot commands:
  - `/pendientes`: clean unavailable listings and send the interactive summary.
  - `/revisar`: send up to 10 individual cards for `unreviewed` listings with full 3-button controls.
  - `/limpiar`: check availability on Kamernet and prune dead listings immediately.
  - `/descartar_sin_revisar`: mark all currently `unreviewed` listings as `dismissed` (keeps `pending` untouched).
  - `/ayuda`: show command help in Telegram.
