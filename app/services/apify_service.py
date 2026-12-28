"""
Apify integration service.

Triggers a community LinkedIn profile-search actor and polls until the run
completes, then returns a list of RawLead objects.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.models.schemas import RawLead
from app.utils.config import settings

logger = logging.getLogger(__name__)

APIFY_API_BASE = "https://api.apify.com/v2"


class ApifyError(Exception):
    """Raised when an Apify run fails or times out."""


def _auth_headers() -> dict[str, str]:
    """
    Authenticate with a header rather than a ``?token=`` query parameter.

    httpx logs every request URL at INFO and includes it in exception messages,
    so a token in the URL ends up in the application logs.
    """
    return {"Authorization": f"Bearer {settings.APIFY_TOKEN}"}


async def _start_actor_run(
    client: httpx.AsyncClient,
    query: str,
    limit: int,
) -> str:
    """Start an Apify actor run and return the run ID."""
    url = f"{APIFY_API_BASE}/acts/{settings.APIFY_ACTOR_ID}/runs"
    payload: dict[str, Any] = {
        "searchQuery": query,
        "maxItems": limit,
        "profileScraperMode": "Short",
    }
    response = await client.post(
        url,
        json=payload,
        headers=_auth_headers(),
        timeout=settings.APOLLO_TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    run_id: str = data["data"]["id"]
    logger.info("Apify run started: %s", run_id)
    return run_id


async def _poll_run(
    client: httpx.AsyncClient,
    run_id: str,
) -> None:
    """Poll until the run reaches a terminal state or the timeout expires."""
    url = f"{APIFY_API_BASE}/actor-runs/{run_id}"
    elapsed = 0
    while elapsed < settings.APIFY_TIMEOUT:
        resp = await client.get(url, headers=_auth_headers(), timeout=30)
        resp.raise_for_status()
        status = resp.json()["data"]["status"]
        if status == "SUCCEEDED":
            logger.info("Apify run %s succeeded.", run_id)
            return
        if status in ("FAILED", "ABORTED", "TIMED-OUT"):
            raise ApifyError(f"Apify run {run_id} ended with status: {status}")
        logger.debug("Apify run %s status: %s -- waiting...", run_id, status)
        await asyncio.sleep(settings.APIFY_POLL_INTERVAL)
        elapsed += settings.APIFY_POLL_INTERVAL
    raise ApifyError(f"Apify run {run_id} timed out after {elapsed}s")


async def _fetch_dataset(
    client: httpx.AsyncClient,
    run_id: str,
) -> list[dict[str, Any]]:
    """Download the dataset items from a completed run."""
    url = f"{APIFY_API_BASE}/actor-runs/{run_id}/dataset/items"
    resp = await client.get(url, headers=_auth_headers(), timeout=60)
    resp.raise_for_status()
    items: list[dict[str, Any]] = resp.json()
    logger.info("Fetched %d items from Apify dataset.", len(items))
    return items


def _normalise_item(item: dict[str, Any]) -> RawLead:
    """
    Map the actor's output fields to our internal RawLead schema.

    Different actors use different field names — we try common variants.
    """
    # Correctly combine first and last name
    first = item.get("firstName", "").strip()
    last = item.get("lastName", "").strip()
    name = f"{first} {last}".strip()

    # Title and Company from currentPositions list
    title = ""
    company = ""
    positions = item.get("currentPositions", [])
    if positions and isinstance(positions, list):
        pos = positions[0]
        if isinstance(pos, dict):
            title = pos.get("title") or ""
            company = pos.get("companyName") or ""

    # Fallbacks for Title/Company if positions are empty
    title = title or item.get("title") or item.get("jobTitle") or ""
    company = company or item.get("company") or item.get("companyName") or ""

    linkedin_url = (
        item.get("linkedinUrl")
        or item.get("profileUrl")
        or item.get("url")
        or ""
    )
    return RawLead(
        name=name,
        title=title,
        company=company,
        linkedin_url=linkedin_url,
    )


# ── public API ────────────────────────────────────────────────────────────
MAX_RETRIES = 3


async def fetch_leads(query: str, limit: int = 10) -> list[RawLead]:
    """
    Run the Apify LinkedIn search actor and return normalised leads.

    Includes a simple retry wrapper for transient HTTP errors.
    """
    last_exc: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient() as client:
                run_id = await _start_actor_run(client, query, limit)
                await _poll_run(client, run_id)
                raw_items = await _fetch_dataset(client, run_id)
                return [_normalise_item(item) for item in raw_items[:limit]]
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            last_exc = exc
            wait = 2**attempt
            logger.warning(
                "Apify attempt %d/%d failed (%s). Retrying in %ds...",
                attempt,
                MAX_RETRIES,
                exc,
                wait,
            )
            await asyncio.sleep(wait)
    raise ApifyError(f"Apify failed after {MAX_RETRIES} retries") from last_exc
