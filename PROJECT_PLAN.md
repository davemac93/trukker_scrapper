# OLX → AI Structuring → Trukker Job Posting (Project Plan)

## Goal
Build a small pipeline that:

- Takes an **OLX job-offer URL** from the user
- **Scrapes** all offer information from the page (including **phone number**, which appears only after clicking a button)
- Sends the scraped data to an **AI model via OpenRouter** to normalize/structure it into the exact format required by Trukker
- **Posts** the structured offer to `trukker.com.pl` using the posting code/schema in `job.py`
- Stores results locally to avoid duplicates and to keep an audit trail

## Inputs / Provided Artifacts
- `olxpage.html`: example OLX offer page HTML (note: OLX is a React app; real scraping should be done against the live page + network responses).
- `job.py`: Trukker job announcement request schema (the target structure we must produce).
- `database.json`: example local data format (currently a `profiles` row example; we’ll extend local storage for scraped offers + posting status).

## Output (What the pipeline produces)
- **Structured JSON** that matches `JobAnnouncementRequest` in `job.py`
- A **POST request** to Trukker’s endpoint (see `@router.post("/job-announcements")` in `job.py`)
- A **local record** of:
  - input URL
  - scrape timestamp
  - raw scraped fields
  - AI-produced structured payload
  - Trukker response (job id / errors)

---

## Target Trukker Payload (from `job.py`)
The AI output must be validated to match this shape (Pydantic-compatible):

- `title` (str)
- `description` (str)
- `requirements` (str | null)
- `salary_min` (int | null)
- `salary_max` (int | null)
- `salary_currency` (str, default `"PLN"`)
- `location` (str)
- `job_type` (str): `"full_time" | "part_time" | "contract" | "temporary"`
- `vehicle_type` (list[str])
- `license_required` (list[str])
- `experience_level` (str): `"entry" | "intermediate" | "senior" | "expert"`
- `benefits` (list[str] | null)
- `contact_email` (str | null)
- `contact_phone` (str | null)  ← must be revealed by click
- `expires_at` (str | null)
- `status` (str | null): `"pending" | "approved" | "rejected"`
- `working_system` (str | null): `"2_1" | "2_2" | "3_1" | "4_1" | "6_2" | "daily_return" | "flexible" | "other"`
- `marketing_option` (str | null): `"basic" | "standard" | "urgent" | null`
- `marketing_price` (float, default `0`)

### Field mapping strategy
Because OLX descriptions are free-form and OLX metadata varies by offer:

- **Scraper responsibilities (deterministic)**:
  - Extract what OLX gives explicitly (title, location, description text, employer/seller name when visible, price/salary if shown, phone after clicking).
  - Save a “raw snapshot” for traceability.
- **AI responsibilities (normalization/classification)**:
  - Convert raw text into Trukker enums (`job_type`, `experience_level`, `working_system`)
  - Extract/derive lists (`vehicle_type`, `license_required`, `benefits`)
  - Turn salary text into `salary_min` / `salary_max` (or null if unknown)

---

## Scraping Approach (OLX)
OLX is dynamic; parsing only static HTML is brittle. Plan uses browser automation.

### Tech choice
- **Playwright** (recommended) for rendering + clicking “show phone”.
- Optional: add stealth measures if OLX blocks automation (user-agent, realistic viewport, slow typing, etc.).

### Steps (high-level)
1. Launch Chromium (headful for debugging; headless for production).
2. Navigate to the OLX URL.
3. Handle cookie/consent popups if present.
4. Wait for the offer page to finish hydrating (main content visible).
5. Extract core fields:
   - Title
   - Location / region
   - Offer parameters (if present)
   - Description (expand “read more” if collapsed)
6. **Reveal phone number**:
   - Find and click the “Pokaż numer” / “Zadzwoń” style button.
   - Wait for phone number to appear (in button text, modal, or contact section).
   - Extract + normalize phone to E.164-like (best-effort for `+48...`).
7. Save screenshot + HTML (optional) for debugging.

### “Show phone” implementation details (robust strategy)
Because OLX markup/classes change often:

- Prefer selectors based on stable attributes (when available), e.g. `data-testid=...`.
- Fall back to text-based selectors:
  - button with text containing: `"Pokaż numer"`, `"Zadzwoń / SMS"`, `"Pokaż"` + `"numer"`
- After click, extract phone from:
  - visible contact area text
  - a tel link: `a[href^="tel:"]`

### Alternative (often more reliable): network interception
If OLX fetches phone via an API call after the click:

- Use Playwright request/response listeners to capture the response containing the phone number.
- Advantages:
  - less dependent on DOM details
  - phone can be extracted even if UI renders it as masked elements

---

## AI Structuring (OpenRouter)
After scraping, call OpenRouter chat completion to produce **JSON only** that matches `JobAnnouncementRequest`.

### Inputs to the model
- Raw fields (title, location, salary text, description text, phone, employer)
- Optional: the URL for reference (do not ask the model to browse)
- A strict JSON schema description (fields + allowed enums)

### Output contract
- Must return a single JSON object
- Must not invent phone/email if missing
- Must respect enums; if uncertain, choose conservative defaults:
  - `experience_level="intermediate"` or `"entry"` depending on text
  - `job_type="contract"` if it’s B2B/umowa-zlecenie style; otherwise `"full_time"`
  - `working_system="other"` if not clear

### Validation
Use Pydantic models locally to validate model output:
- If validation fails: retry once with a “fix JSON to match schema” prompt.
- If still failing: store failure and exit without posting.

---

## Posting to Trukker
`job.py` shows the endpoint and payload shape; the pipeline will act as an API client.

### Auth assumptions
`create_job_announcement` uses `Depends(get_current_user)` which implies a bearer token/session.

Planned approach:
- The user will provide:
  - Trukker credentials (email/password or API token)
  - any “job offer registration code” needed by Trukker’s flow (if it must be included in headers/body; we’ll add it once you provide details)

### Post flow
1. Acquire token (login endpoint or provided token).
2. POST `/job-announcements` with the structured JSON.
3. Store response:
   - created job id (if returned)
   - status code + error details on failure

---

## Local Storage / Database
Use a simple local JSON file (extend beyond the current `database.json` example) to track:

- `offers[]`:
  - `source`: `"olx"`
  - `source_url`
  - `source_id` (parsed from OLX URL when possible)
  - `scraped_at`
  - `raw`: raw scraped dict
  - `structured`: JSON sent to Trukker
  - `posted_at`
  - `trukker_job_id`
  - `status`: `"scraped" | "structured" | "posted" | "failed"`
  - `error`: error string / stack trace snippet

Also add deduplication: do not post the same `source_url` (or `source_id`) twice unless forced.

---

## Proposed Code Layout
Create a small, clear module structure:

- `src/olx_scraper/scrape_olx.py`
  - `scrape_offer(url) -> RawOffer`
  - Playwright logic + phone reveal
- `src/olx_scraper/ai_structure.py`
  - `structure_offer(raw_offer) -> JobAnnouncementRequestPayload`
  - OpenRouter call + schema validation + retry
- `src/olx_scraper/trukker_client.py`
  - `login()` / `get_token()` (depending on your API)
  - `post_job(payload) -> response`
- `src/olx_scraper/storage.py`
  - read/write local JSON, dedupe, status updates
- `src/olx_scraper/cli.py`
  - CLI entrypoint: `uv run python -m olx_scraper.cli --url ...`
- `src/olx_scraper/gui.py`
  - Tkinter GUI app for non-technical use
  - Collect URL + options, show progress logs, preview structured payload, run “Post to Trukker”

---

## Environment & Dependencies (uv)
We will use `uv` for virtualenv + dependency management.

### Initialization (planned commands)
- `uv init`
- `uv add playwright pydantic python-dotenv httpx tenacity`
- `uv run playwright install`

Recommended extras:
- `uv add beautifulsoup4 lxml` (only if we parse static HTML snippets)
- `uv add rich` (nice CLI logging)

### Env vars (planned)
Create `.env` (do **not** commit secrets):

- `OPENROUTER_API_KEY=...`
- `OPENROUTER_MODEL=...` (e.g. a JSON-strong model)
- `TRUKKER_BASE_URL=https://trukker.com.pl` (or API base)
- `TRUKKER_EMAIL=...` (if needed)
- `TRUKKER_PASSWORD=...` (if needed)

---

## CLI UX (What you’ll run)
Planned usage:

- Scrape + structure + post:
  - `uv run python -m olx_scraper.cli --url "<olx offer url>"`

Options:
- `--dry-run` (scrape + structure, but don’t post)
- `--headful` (show browser)
- `--force` (ignore dedupe)
- `--save-html` (store snapshot for debugging)

---

## GUI App (Tkinter)
In addition to CLI, create a small desktop GUI so you can later package it into a Windows `.exe`.

### GUI requirements
- **Inputs**
  - OLX offer URL (text box)
  - Checkboxes: `Dry-run`, `Headful browser`, `Force (no dedupe)`
  - (Optional) dropdown: OpenRouter model override
- **Actions**
  - `Scrape` (scrape only, show raw summary)
  - `Structure with AI` (produces validated Trukker JSON, shows preview)
  - `Post to Trukker` (posts payload, shows result/job id)
- **Output**
  - Progress log console in the UI
  - JSON preview pane (structured payload)
  - Status banner (Success/Failed + error)

### Architecture note
Keep the core logic **separate from UI**:
- GUI calls the same functions used by CLI (`scrape_offer`, `structure_offer`, `post_job`).
- Run long tasks in a background thread so Tkinter stays responsive.

---

## Packaging to Windows EXE
Use **PyInstaller** to create a single-folder or single-file `.exe`.

### Planned dependency
- Add: `uv add pyinstaller`

### Build plan
- Provide a build script, e.g. `scripts/build_exe.ps1` that runs:
  - `uv run pyinstaller --noconsole --onefile -n "olx_trukker" -m olx_scraper.gui`

### Playwright note (important)
Playwright needs browser binaries. Two options:
- **Option A (simplest)**: after install, run `playwright install` on the target machine (not fully “portable”).
- **Option B (bundle browsers)**: bundle the Playwright browsers with the exe build (larger artifact; requires careful PyInstaller spec).

We’ll start with Option A, then upgrade to Option B if you need a fully offline portable `.exe`.

## Error Handling & Reliability
- **Retries**:
  - page navigation timeouts
  - OpenRouter request failures
  - Trukker API transient errors
- **Debug artifacts** on failure:
  - screenshot
  - html snapshot (optional)
  - structured JSON (if AI succeeded)
- **Rate limiting**: small delays between requests; single-offer pipeline by default.

---

## Testing Plan
- **Unit tests**:
  - salary parsing (text → min/max)
  - phone normalization
  - AI-output JSON validation (schema)
- **Integration**:
  - Playwright run against a real OLX offer URL (manual, headful first)
  - “dry-run” posting to a staging endpoint (if available)

---

## Open Questions (to be resolved when you provide credentials/details)
- Trukker authentication method (login endpoint vs token)
- Where exactly the “job offer registration code” is used (header/body/query param)
- Any required Trukker fields not present in `JobAnnouncementRequest` (server-side defaults?)
- Which OpenRouter model you want to use (balance cost vs JSON reliability)

---

## Milestones
- **M1**: Playwright scraper returns reliable raw offer dict + phone number.
- **M2**: OpenRouter structuring produces valid `JobAnnouncementRequest` JSON (validated locally).
- **M3**: Successful POST to Trukker and local persistence of results.
- **M4**: CLI polish + dedupe + error artifacts.

