# OLX → Trukker Pipeline

Pipeline that scrapes OLX job offers, structures them with AI (OpenRouter), and posts to Trukker.

## Setup

1. **Install dependencies** (requires [uv](https://docs.astral.sh/uv/)):

   ```bash
   uv sync
   uv run playwright install chromium
   ```

   If `uv sync` fails (e.g. on OneDrive), try:
   ```bash
   set UV_LINK_MODE=copy
   uv sync
   ```

2. **Configure environment** – copy `.env.example` to `.env` and fill in:

   - `OPENROUTER_API_KEY` – from [OpenRouter](https://openrouter.ai/)
   - `OPENROUTER_MODEL` – e.g. `anthropic/claude-3.5-sonnet`
   - `TRUKKER_BASE_URL`, `TRUKKER_EMAIL`, `TRUKKER_PASSWORD` (or `TRUKKER_API_TOKEN`)

## Usage

### CLI

```bash
# Full pipeline (scrape → structure → post)
uv run python -m olx_scraper.cli --url "https://www.olx.pl/oferta/..."

# Dry-run (scrape + structure only, no post)
uv run python -m olx_scraper.cli --url "..." --dry-run

# Show browser, save HTML for debugging
uv run python -m olx_scraper.cli --url "..." --headful --save-html

# Force reprocess (ignore deduplication)
uv run python -m olx_scraper.cli --url "..." --force
```

### GUI

```bash
uv run python -m olx_scraper.gui
```

- Enter OLX URL
- Use **Scrape**, **Structure with AI**, **Post to Trukker** step-by-step, or **Run full pipeline**
- Options: Dry-run, Headful browser, Force

## Project structure

```
src/olx_scraper/
  scrape_olx.py   # Playwright scraper + phone reveal
  ai_structure.py # OpenRouter → JobAnnouncementRequest
  trukker_client.py # Trukker API client
  storage.py      # Local JSON storage + dedupe
  cli.py          # CLI entrypoint
  gui.py          # Tkinter GUI
  models.py       # Pydantic schemas
```

## Build EXE (Windows)

```powershell
.\scripts\build_exe.ps1
```

Output: `dist/olx_trukker.exe`. Playwright browsers must be installed on the target machine (`playwright install`).

## Local storage

Results are stored in `database.json`:

- `offers[]`: source_url, raw scraped data, structured payload, Trukker job id, status
- Deduplication by `source_url` / `source_id`
