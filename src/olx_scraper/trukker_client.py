"""Trukker API client for posting job announcements."""

import os
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from tenacity import retry, stop_after_attempt, wait_exponential

from olx_scraper.models import JobAnnouncementRequest

load_dotenv()

TRUKKER_BASE_URL = os.getenv("TRUKKER_BASE_URL", "https://trukker.com.pl").rstrip("/")
TRUKKER_EMAIL = os.getenv("TRUKKER_EMAIL", "")
TRUKKER_PASSWORD = os.getenv("TRUKKER_PASSWORD", "")
TRUKKER_API_TOKEN = os.getenv("TRUKKER_API_TOKEN", "")  # Alternative: bearer token


def get_token() -> str:
    """
    Acquire Trukker API token via login.
    Uses email/password or TRUKKER_API_TOKEN if set.
    """
    if TRUKKER_API_TOKEN:
        return TRUKKER_API_TOKEN

    if not TRUKKER_EMAIL or not TRUKKER_PASSWORD:
        raise ValueError("TRUKKER_EMAIL and TRUKKER_PASSWORD (or TRUKKER_API_TOKEN) must be set")

    # Trukker likely uses Supabase Auth - common endpoints:
    # POST /auth/v1/token?grant_type=password
    # or similar. Adjust when you have the actual API docs.
    login_url = f"{TRUKKER_BASE_URL}/api/auth/login"
    fallback_url = f"{TRUKKER_BASE_URL}/auth/v1/token"

    with httpx.Client(timeout=30) as client:
        for url in [login_url, fallback_url]:
            try:
                resp = client.post(
                    url,
                    json={"email": TRUKKER_EMAIL, "password": TRUKKER_PASSWORD},
                    headers={"Content-Type": "application/json"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    token = data.get("access_token") or data.get("token") or data.get("session", {}).get("access_token")
                    if token:
                        return token
            except Exception:
                continue

    raise ValueError(
        "Could not obtain Trukker token. Check TRUKKER_BASE_URL, TRUKKER_EMAIL, TRUKKER_PASSWORD. "
        "Or set TRUKKER_API_TOKEN if you have a bearer token."
    )


@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=2, max=10))
def post_job(payload: JobAnnouncementRequest, token: Optional[str] = None) -> dict[str, Any]:
    """
    POST job announcement to Trukker API.
    Returns response dict with job id or error details.
    """
    tok = token or get_token()
    url = f"{TRUKKER_BASE_URL}/api/job-announcements"
    # Some APIs use /job-announcements without /api prefix
    alt_url = f"{TRUKKER_BASE_URL}/job-announcements"

    body = payload.model_dump(exclude_none=True)
    headers = {
        "Authorization": f"Bearer {tok}",
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=30) as client:
        for target_url in [url, alt_url]:
            try:
                resp = client.post(target_url, json=body, headers=headers)
                if resp.status_code in (200, 201):
                    return {"success": True, "data": resp.json(), "status_code": resp.status_code}
                return {
                    "success": False,
                    "status_code": resp.status_code,
                    "error": resp.text,
                    "detail": resp.json() if "application/json" in resp.headers.get("content-type", "") else None,
                }
            except httpx.ConnectError:
                continue

    return {"success": False, "error": "Could not connect to Trukker API"}
