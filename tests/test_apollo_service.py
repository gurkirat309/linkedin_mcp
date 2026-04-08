"""
Unit tests for the Apollo enrichment service.

Uses ``respx`` to mock Apollo HTTP responses.
"""
from __future__ import annotations

import pytest
import respx

from app.models.schemas import EnrichedLead, RawLead
from app.services.apollo_service import enrich_leads
from app.utils.config import settings

# Ensure credentials are set for testing
settings.APOLLO_API_KEY = "test-apollo-key"


MOCK_APOLLO_RESPONSE_FULL = {
    "person": {
        "email": "jane@acme.com",
        "phone_number": "+1-555-0100",
    }
}

MOCK_APOLLO_RESPONSE_PARTIAL = {
    "person": {
        "email": "john@techco.com",
        # no phone
    }
}

MOCK_APOLLO_RESPONSE_EMPTY: dict = {
    "person": None,
}


@pytest.mark.asyncio
async def test_enrich_leads_full():
    """Both email and phone are returned."""
    leads = [
        RawLead(
            name="Jane Doe",
            title="PM",
            company="Acme Corp",
            linkedin_url="https://linkedin.com/in/janedoe",
        )
    ]

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://api.apollo.io/api/v1/people/match").respond(
            200, json=MOCK_APOLLO_RESPONSE_FULL
        )
        enriched = await enrich_leads(leads)

    assert len(enriched) == 1
    assert isinstance(enriched[0], EnrichedLead)
    assert enriched[0].email == "jane@acme.com"
    assert enriched[0].phone == "+1-555-0100"


@pytest.mark.asyncio
async def test_enrich_leads_partial():
    """Only email is returned — phone should be None."""
    leads = [
        RawLead(name="John Smith", title="CTO", company="TechCo", linkedin_url="")
    ]

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://api.apollo.io/api/v1/people/match").respond(
            200, json=MOCK_APOLLO_RESPONSE_PARTIAL
        )
        enriched = await enrich_leads(leads)

    assert enriched[0].email == "john@techco.com"
    assert enriched[0].phone is None


@pytest.mark.asyncio
async def test_enrich_leads_no_person():
    """Apollo returns person=None — enrichment should fall back gracefully."""
    leads = [
        RawLead(name="Unknown", title="", company="", linkedin_url="")
    ]

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://api.apollo.io/api/v1/people/match").respond(
            200, json=MOCK_APOLLO_RESPONSE_EMPTY
        )
        enriched = await enrich_leads(leads)

    assert enriched[0].name == "Unknown"
    assert enriched[0].email is None
    assert enriched[0].phone is None


@pytest.mark.asyncio
async def test_enrich_leads_api_error():
    """Apollo returns 500 — enrichment should NOT crash, just return empty."""
    leads = [
        RawLead(name="Error Person", title="Eng", company="X", linkedin_url="")
    ]

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://api.apollo.io/api/v1/people/match").respond(500)
        enriched = await enrich_leads(leads)

    assert len(enriched) == 1
    assert enriched[0].name == "Error Person"
    assert enriched[0].email is None
    assert enriched[0].phone is None
