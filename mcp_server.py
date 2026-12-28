"""
MCP server exposing the lead search as a tool over stdio.

Run it from an MCP client such as Claude Desktop, or by hand with:

    uv run python mcp_server.py
"""
from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from app.models.schemas import SearchRequest, SearchResponse
from app.services.apify_service import ApifyError
from app.services.pipeline import search_and_enrich
from app.utils.config import settings

mcp = MCPServer("linkedin-leads")


@mcp.tool(
    name="linkedin_salesnav_search",
    description=(
        "Search LinkedIn (via Apify) for leads matching a query, then enrich "
        "each lead with email and phone via Apollo. Every call uses paid Apify "
        "and Apollo credits, so keep the limit as low as the task allows."
    ),
)
async def linkedin_salesnav_search(
    query: Annotated[
        str,
        Field(min_length=1, description="LinkedIn search query or Sales Navigator URL"),
    ],
    limit: Annotated[
        int, Field(ge=1, le=100, description="Maximum number of leads to return")
    ] = 10,
) -> SearchResponse:
    # ToolError messages are shown to the model, so it can explain the failure.
    try:
        settings.validate()
        return await search_and_enrich(SearchRequest(query=query, limit=limit))
    except (EnvironmentError, ApifyError) as exc:
        raise ToolError(str(exc)) from exc


if __name__ == "__main__":
    mcp.run()
