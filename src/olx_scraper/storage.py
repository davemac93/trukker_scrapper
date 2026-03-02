"""Local JSON storage for scraped offers and posting status."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from olx_scraper.models import JobAnnouncementRequest, RawOffer


DB_PATH = Path("database.json")


def _load_db() -> dict:
    """Load database from JSON file."""
    if not DB_PATH.exists():
        return {"offers": [], "profiles": []}
    try:
        with open(DB_PATH, encoding="utf-8") as f:
            data = json.load(f)
            if "offers" not in data:
                data["offers"] = []
            return data
    except (json.JSONDecodeError, IOError):
        return {"offers": [], "profiles": []}


def _save_db(data: dict) -> None:
    """Save database to JSON file."""
    with open(DB_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def find_offer_by_url(source_url: str) -> Optional[dict]:
    """Find existing offer by source URL."""
    db = _load_db()
    for offer in db.get("offers", []):
        if offer.get("source_url") == source_url:
            return offer
    return None


def find_offer_by_source_id(source_id: str) -> Optional[dict]:
    """Find existing offer by OLX source ID."""
    db = _load_db()
    for offer in db.get("offers", []):
        if offer.get("source_id") == source_id:
            return offer
    return None


def is_duplicate(source_url: str, source_id: Optional[str] = None, force: bool = False) -> bool:
    """Check if offer was already processed. Returns True if duplicate (and not force)."""
    if force:
        return False
    if find_offer_by_url(source_url):
        return True
    if source_id and find_offer_by_source_id(source_id):
        return True
    return False


def add_offer(
    source: str = "olx",
    source_url: str = "",
    source_id: Optional[str] = None,
    raw: Optional[dict] = None,
    structured: Optional[dict] = None,
    status: str = "scraped",
    trukker_job_id: Optional[str] = None,
    error: Optional[str] = None,
) -> dict:
    """Add or update offer record."""
    db = _load_db()
    offers = db.get("offers", [])

    # Check for existing
    for i, o in enumerate(offers):
        if o.get("source_url") == source_url or (source_id and o.get("source_id") == source_id):
            entry = {
                "source": source,
                "source_url": source_url,
                "source_id": source_id,
                "scraped_at": o.get("scraped_at"),
                "raw": raw or o.get("raw"),
                "structured": structured or o.get("structured"),
                "posted_at": datetime.utcnow().isoformat() + "Z" if trukker_job_id else o.get("posted_at"),
                "trukker_job_id": trukker_job_id or o.get("trukker_job_id"),
                "status": status,
                "error": error or o.get("error"),
            }
            offers[i] = entry
            db["offers"] = offers
            _save_db(db)
            return entry

    scraped_at = datetime.utcnow().isoformat() + "Z"
    entry = {
        "source": source,
        "source_url": source_url,
        "source_id": source_id,
        "scraped_at": scraped_at,
        "raw": raw or {},
        "structured": structured,
        "posted_at": None,
        "trukker_job_id": trukker_job_id,
        "status": status,
        "error": error,
    }
    offers.append(entry)
    db["offers"] = offers
    _save_db(db)
    return entry


def update_offer_status(
    source_url: str,
    status: str,
    structured: Optional[dict] = None,
    trukker_job_id: Optional[str] = None,
    error: Optional[str] = None,
) -> bool:
    """Update status of existing offer."""
    db = _load_db()
    for i, o in enumerate(db.get("offers", [])):
        if o.get("source_url") == source_url:
            if structured is not None:
                db["offers"][i]["structured"] = structured
            if status:
                db["offers"][i]["status"] = status
            if trukker_job_id is not None:
                db["offers"][i]["trukker_job_id"] = trukker_job_id
                db["offers"][i]["posted_at"] = datetime.utcnow().isoformat() + "Z"
            if error is not None:
                db["offers"][i]["error"] = error
            _save_db(db)
            return True
    return False
