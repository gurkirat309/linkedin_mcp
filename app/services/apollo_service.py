"""
Apollo.io enrichment service.

Takes a RawLead (name + company) and returns email / phone via the
Apollo ``/v1/people/match`` endpoint.  Supports batched enrichment
through ``asyncio.gather``.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

import httpx

from app.models.schemas import EnrichedLead, RawLead
from app.utils.config import settings

logger = logging.getLogger(__name__)

APOLLO_MATCH_URL = "https://api.apollo.io/api/v1/people/match"


async def _enrich_single(
    client: httpx.AsyncClient,
    lead: RawLead,
) -> EnrichedLead:
    """
    Call Apollo's people/match endpoint for one lead.

    Gracefully returns the original lead data even when enrichment fails.
    """
    email: Optional[str] = None
    phone: Optional[str] = None

    try:
        # Split name into first / last for a better match
        parts = lead.name.strip().split(None, 1)
        first_name = parts[0] if parts else ""
        last_name = parts[1] if len(parts) > 1 else ""

        payload: dict = {
            "first_name": first_name,
            "last_name": last_name,
            "organization_name": lead.company,
            "reveal_personal_emails": True,
            "reveal_phone_number": True,
        }

        # If we have a LinkedIn URL, prefer it for higher match confidence
        if lead.linkedin_url:
            payload["linkedin_url"] = lead.linkedin_url

        headers = {
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
            "x-api-key": settings.APOLLO_API_KEY,
        }

        resp = await client.post(
            APOLLO_MATCH_URL,
            json=payload,
            headers=headers,
            timeout=settings.APOLLO_TIMEOUT,
        )
        resp.raise_for_status()

        person = resp.json().get("person") or {}
        email = person.get("email")
        phone = (
            person.get("phone_number")
            or person.get("sanitized_phone")
            or _extract_first_phone(person)
        )
    except (httpx.HTTPStatusError, httpx.RequestError, KeyError) as exc:
        logger.warning("Apollo enrichment failed for %s: %s", lead.name, exc)
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "Unexpected error enriching %s: %s", lead.name, exc, exc_info=True
        )

    return EnrichedLead(
        name=lead.name,
        title=lead.title,
        company=lead.company,
        linkedin_url=lead.linkedin_url,
        email=email,
        phone=phone,
    )


def _extract_first_phone(person: dict) -> Optional[str]:
    """Try to pull a phone number from the nested phone_numbers list."""
    phones = person.get("phone_numbers") or []
    if phones and isinstance(phones, list):
        first = phones[0]
        if isinstance(first, dict):
            return first.get("sanitized_number") or first.get("raw_number")
        return str(first)
    return None


# ── public API ────────────────────────────────────────────────────────────

async def enrich_leads(leads: list[RawLead]) -> list[EnrichedLead]:
    """
    Enrich a list of leads via Apollo in batches using ``asyncio.gather``.

    Batch size is controlled by ``settings.APOLLO_BATCH_SIZE``.
    """
    enriched: list[EnrichedLead] = []
    batch_size = settings.APOLLO_BATCH_SIZE

    async with httpx.AsyncClient() as client:
        for i in range(0, len(leads), batch_size):
            batch = leads[i : i + batch_size]
            results = await asyncio.gather(
                *[_enrich_single(client, lead) for lead in batch],
                return_exceptions=False,
            )
            enriched.extend(results)
            # Small courtesy delay between batches to stay rate-limit safe
            if i + batch_size < len(leads):
                await asyncio.sleep(0.5)

    logger.info("Enriched %d / %d leads via Apollo.", len(enriched), len(leads))
    return enriched
