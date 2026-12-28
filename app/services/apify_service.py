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


MAX_RETRIES = 3

# Statuses worth retrying for a read, which is always safe to repeat.
_RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})

# Starting a run costs money, so only retry when Apify cannot have started one:
# the request was rate limited, or the connection was never established. After a
# read timeout or a 5xx the run may already exist, and retrying would pay twice.
_RETRYABLE_START_STATUS = frozenset({429})
_RETRYABLE_START_ERRORS = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


class ApifyError(Exception):
    """Raised when an Apify run fails or times out."""


async def _request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    action: str,
    retry_status: frozenset[int] = _RETRYABLE_STATUS,
    retry_errors: tuple[type[httpx.RequestError], ...] = (httpx.RequestError,),
    **kwargs: Any,
) -> httpx.Response:
    """
    Send one request, retrying only failures that are safe to repeat.

    Every other failure is raised straight away as an ApifyError, so a bad token
    is reported immediately instead of after three attempts.
    """
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = await client.request(
                method, url, headers=_auth_headers(), **kwargs
            )
        except httpx.RequestError as exc:
            cause: Exception | None = exc
            reason = type(exc).__name__
            retryable = isinstance(exc, retry_errors)
        else:
            if response.is_success:
                return response
            cause = None
            reason = f"HTTP {response.status_code}"
            retryable = response.status_code in retry_status

        if not retryable:
            raise ApifyError(f"Could not {action}: {reason}") from cause
        if attempt == MAX_RETRIES:
            raise ApifyError(
                f"Could not {action} after {MAX_RETRIES} attempts: {reason}"
            ) from cause

        wait = 2**attempt
        logger.warning(
            "Could not %s (%s), attempt %d/%d. Retrying in %ds...",
            action,
            reason,
            attempt,
            MAX_RETRIES,
            wait,
        )
        await asyncio.sleep(wait)
    raise AssertionError("unreachable")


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
    response = await _request(
        client,
        "POST",
        url,
        action="start the Apify run",
        retry_status=_RETRYABLE_START_STATUS,
        retry_errors=_RETRYABLE_START_ERRORS,
        json=payload,
        timeout=30,
    )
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
        resp = await _request(
            client, "GET", url, action="check the Apify run", timeout=30
        )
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
    resp = await _request(
        client, "GET", url, action="download the Apify results", timeout=60
    )
    items: list[dict[str, Any]] = resp.json()
    logger.info("Fetched %d items from Apify dataset.", len(items))
    return items


def _normalise_item(item: dict[str, Any]) -> RawLead:
    """
    Map the actor's output fields to our internal RawLead schema.

    Different actors use different field names — we try common variants.
    """
    # Actors send null, not just a missing key, for fields they could not scrape
    first = (item.get("firstName") or "").strip()
    last = (item.get("lastName") or "").strip()
    name = (
        f"{first} {last}".strip()
        or (item.get("fullName") or "").strip()
        or (item.get("name") or "").strip()
    )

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

async def fetch_leads(query: str, limit: int = 10) -> list[RawLead]:
    """
    Run the Apify LinkedIn search actor and return normalised leads.

    Transient failures are retried per request, so a dropped status check
    resumes the run already in progress rather than starting another.
    """
    async with httpx.AsyncClient() as client:
        run_id = await _start_actor_run(client, query, limit)
        await _poll_run(client, run_id)
        raw_items = await _fetch_dataset(client, run_id)
    return [_normalise_item(item) for item in raw_items[:limit]]
