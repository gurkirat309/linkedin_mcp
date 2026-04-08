"""
Pydantic schemas for request / response validation.
"""
from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class SearchRequest(BaseModel):
    """Input accepted by the /search endpoint and the MCP tool."""

    query: str = Field(
        ..., description="LinkedIn search query or Sales Navigator URL"
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Maximum number of leads to return",
    )


# ---------------------------------------------------------------------------
# Internal / intermediate models
# ---------------------------------------------------------------------------
class RawLead(BaseModel):
    """A lead as returned by the Apify scraper (before enrichment)."""

    name: str = ""
    title: str = ""
    company: str = ""
    linkedin_url: str = ""


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------
class EnrichedLead(BaseModel):
    """A fully enriched lead returned to the caller."""

    name: str = Field(default="", description="Full name")
    title: str = Field(default="", description="Job title / designation")
    company: str = Field(default="", description="Current organisation")
    linkedin_url: str = Field(default="", description="LinkedIn profile URL")
    email: Optional[str] = Field(default=None, description="Email (via Apollo)")
    phone: Optional[str] = Field(
        default=None, description="Phone number (via Apollo)"
    )


class SearchResponse(BaseModel):
    """Wrapper returned by the /search endpoint."""

    query: str
    total: int
    leads: list[EnrichedLead]


class HealthResponse(BaseModel):
    status: str = "ok"
