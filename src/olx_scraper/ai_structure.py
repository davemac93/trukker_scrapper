"""AI structuring of raw OLX data into Trukker JobAnnouncementRequest via OpenRouter."""

import json
import os
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from pydantic import ValidationError
from tenacity import retry, stop_after_attempt, wait_exponential

from olx_scraper.models import JobAnnouncementRequest, RawOffer

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash")
OPENROUTER_BASE = "https://openrouter.ai/api/v1"


SCHEMA_DESC = """
Return a single JSON object matching this schema (no markdown, no extra text):

{
  "title": "string (required)",
  "description": "string (required)",
  "requirements": "string | null",
  "salary_min": "int | null",
  "salary_max": "int | null",
  "salary_currency": "string, default PLN",
  "location": "string (required)",
  "job_type": "full_time | part_time | contract | temporary",
  "vehicle_type": ["string"],
  "license_required": ["string"],
  "experience_level": "entry | intermediate | senior | expert",
  "benefits": ["string"] | null,
  "contact_email": "string | null",
  "contact_phone": "string | null",
  "expires_at": "string | null (ISO date)",
  "status": "pending | approved | rejected | null",
  "working_system": "2_1 | 2_2 | 3_1 | 4_1 | 6_2 | daily_return | flexible | other | null",
  "marketing_option": "basic | standard | urgent | null",
  "marketing_price": 0
}

Rules:
- Do NOT invent phone/email if missing; use null.
- job_type: use "contract" for B2B/umowa-zlecenie; "full_time" for etat.
- experience_level: "intermediate" or "entry" if uncertain.
- working_system: "other" if not clear from text.
- vehicle_type: e.g. ["tir", "kontener"] from description.
- license_required: e.g. ["C", "CE"] from description.
"""


def _build_prompt(raw: RawOffer) -> str:
    """Build the system + user prompt for the model."""
    raw_dict = raw.model_dump()
    raw_json = json.dumps(raw_dict, ensure_ascii=False, indent=2)
    return f"""You are a structured data extractor. Convert the raw OLX job offer into the exact JSON schema below.

{SCHEMA_DESC}

Raw offer data:
{raw_json}

Return ONLY the JSON object, no markdown code block, no explanation."""


def _parse_json_response(text: str) -> Optional[dict]:
    """Extract JSON from model response (handle markdown code blocks)."""
    text = text.strip()
    # Remove markdown code block if present
    if text.startswith("```"):
        lines = text.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=2, max=10))
def structure_offer(raw: RawOffer, model_override: Optional[str] = None) -> JobAnnouncementRequest:
    """
    Call OpenRouter to structure raw OLX data into JobAnnouncementRequest.
    Validates with Pydantic; retries once on validation failure with fix prompt.
    """
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY not set in environment")

    model = model_override or OPENROUTER_MODEL
    prompt = _build_prompt(raw)

    with httpx.Client(timeout=60) as client:
        resp = client.post(
            f"{OPENROUTER_BASE}/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        if not content:
            raise ValueError("Empty response from OpenRouter")

    parsed = _parse_json_response(content)
    if not parsed:
        raise ValueError(f"Could not parse JSON from response: {content[:500]}")

    try:
        return JobAnnouncementRequest.model_validate(parsed)
    except ValidationError as e:
        # Retry with fix prompt
        fix_prompt = f"""The previous JSON had validation errors. Fix them and return ONLY valid JSON.

Errors: {e}

Previous JSON:
{json.dumps(parsed, ensure_ascii=False, indent=2)}

Schema reminder:
{SCHEMA_DESC}

Return ONLY the corrected JSON object."""

        with httpx.Client(timeout=60) as client:
            resp = client.post(
                f"{OPENROUTER_BASE}/chat/completions",
                headers={
                    "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": fix_prompt}],
                    "temperature": 0.1,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            parsed = _parse_json_response(content)
            if not parsed:
                raise ValueError(f"Retry produced invalid JSON: {content[:500]}") from e
            return JobAnnouncementRequest.model_validate(parsed)
