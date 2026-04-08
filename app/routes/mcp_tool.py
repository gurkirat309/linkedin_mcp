"""
MCP-compatible tool route and the data pipeline orchestrator.

Exposes:
  POST /search   — run the full pipeline (Apify → Apollo → enriched leads)
  GET  /health   — simple liveness probe
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.models.schemas import (
    EnrichedLead,
    HealthResponse,
    SearchRequest,
    SearchResponse,
)
from app.services.apify_service import ApifyError, fetch_leads
from app.services.apollo_service import enrich_leads
from app.utils.config import settings

logger = logging.getLogger(__name__)

router = APIRouter()


# ── MCP tool metadata (can be consumed by an MCP server wrapper) ──────────
MCP_TOOL_SCHEMA = {
    "name": "linkedin_salesnav_search",
    "description": (
        "Search LinkedIn (via Sales Navigator / Apify) for leads matching a "
        "query, then enrich each lead with email and phone via Apollo."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "LinkedIn search query or Sales Navigator URL",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of leads (1–100, default 10)",
                "default": 10,
            },
        },
        "required": ["query"],
    },
}


# ── Endpoints ──────────────────────────────────────────────────────────────

@router.post("/search", response_model=SearchResponse)
async def search_leads(request: SearchRequest) -> SearchResponse:
    """
    Full data pipeline:
      1. Validate API credentials are present
      2. Fetch leads from Apify
      3. Enrich each lead via Apollo
      4. Return structured JSON
    """
    try:
        settings.validate()
    except EnvironmentError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    try:
        raw_leads = await fetch_leads(query=request.query, limit=request.limit)
    except ApifyError as exc:
        logger.error("Apify pipeline failed: %s", exc)
        raise HTTPException(
            status_code=502, detail=f"Apify error: {exc}"
        ) from exc

    enriched: list[EnrichedLead] = await enrich_leads(raw_leads)

    return SearchResponse(
        query=request.query,
        total=len(enriched),
        leads=enriched,
    )


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Simple liveness check."""
    return HealthResponse(status="ok")


@router.get("/mcp/tool-schema")
async def mcp_tool_schema() -> dict:
    """Return the MCP tool schema so an MCP server wrapper can register it."""
    return MCP_TOOL_SCHEMA
