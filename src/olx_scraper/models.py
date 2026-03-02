"""Pydantic models for Trukker job announcement payload."""

from typing import Any, List, Optional

from pydantic import BaseModel, Field


class JobAnnouncementRequest(BaseModel):
    """Target schema for Trukker job announcement POST."""

    title: str
    description: str
    requirements: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    salary_currency: str = "PLN"
    location: str
    job_type: str  # "full_time" | "part_time" | "contract" | "temporary"
    vehicle_type: List[str] = Field(default_factory=list)
    license_required: List[str] = Field(default_factory=list)
    experience_level: str  # "entry" | "intermediate" | "senior" | "expert"
    benefits: Optional[List[str]] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    expires_at: Optional[str] = None
    status: Optional[str] = None  # "pending" | "approved" | "rejected"
    working_system: Optional[str] = None  # "2_1" | "2_2" | "3_1" | "4_1" | "6_2" | "daily_return" | "flexible" | "other"
    marketing_option: Optional[str] = None  # "basic" | "standard" | "urgent" | null
    marketing_price: float = 0.0

    def to_api_payload(self) -> dict[str, Any]:
        """Convert to dict for API POST, excluding None values where appropriate."""
        return self.model_dump(exclude_none=False)


class RawOffer(BaseModel):
    """Raw scraped data from OLX offer page."""

    source_url: str
    source_id: Optional[str] = None
    title: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = None
    salary_text: Optional[str] = None
    employer: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    scraped_at: Optional[str] = None
