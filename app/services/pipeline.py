"""
The search-and-enrich pipeline, shared by the HTTP API and the MCP server.
"""
from __future__ import annotations

from app.models.schemas import SearchRequest, SearchResponse
from app.services.apify_service import fetch_leads
from app.services.apollo_service import enrich_leads


async def search_and_enrich(request: SearchRequest) -> SearchResponse:
    """Fetch leads from Apify, then enrich each one via Apollo."""
    raw_leads = await fetch_leads(query=request.query, limit=request.limit)
    leads = await enrich_leads(raw_leads)
    return SearchResponse(query=request.query, total=len(leads), leads=leads)
