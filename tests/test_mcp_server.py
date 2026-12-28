"""
Tests for the MCP server, driven through a real in-process MCP client.
"""
from __future__ import annotations

import pytest
from mcp import Client

import mcp_server
from app.models.schemas import EnrichedLead, SearchResponse
from app.services.apify_service import ApifyError
from app.utils.config import settings

TOOL = "linkedin_salesnav_search"


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setattr(settings, "APIFY_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APOLLO_API_KEY", "test-key", raising=False)


@pytest.mark.asyncio
async def test_tool_is_listed_with_its_limits():
    async with Client(mcp_server.mcp) as client:
        tools = (await client.list_tools()).tools

    assert [tool.name for tool in tools] == [TOOL]
    schema = tools[0].input_schema
    assert schema["required"] == ["query"]
    assert schema["properties"]["limit"]["maximum"] == 100


@pytest.mark.asyncio
async def test_call_returns_structured_leads(monkeypatch):
    async def fake_pipeline(request):
        lead = EnrichedLead(name="Jane Doe", email="jane@acme.com")
        return SearchResponse(query=request.query, total=1, leads=[lead])

    monkeypatch.setattr(mcp_server, "search_and_enrich", fake_pipeline)
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(TOOL, {"query": "CTO fintech", "limit": 1})

    assert not result.is_error
    assert result.structured_content["leads"][0]["email"] == "jane@acme.com"


@pytest.mark.asyncio
async def test_pipeline_failure_is_reported_to_the_model(monkeypatch):
    async def failing_pipeline(_request):
        raise ApifyError("Could not start the Apify run: HTTP 401")

    monkeypatch.setattr(mcp_server, "search_and_enrich", failing_pipeline)
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(TOOL, {"query": "CTO"})

    assert result.is_error
    assert "HTTP 401" in result.content[0].text


@pytest.mark.asyncio
async def test_missing_credentials_are_named(monkeypatch):
    monkeypatch.setattr(settings, "APOLLO_API_KEY", "", raising=False)
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(TOOL, {"query": "CTO"})

    assert result.is_error
    assert "APOLLO_API_KEY" in result.content[0].text
