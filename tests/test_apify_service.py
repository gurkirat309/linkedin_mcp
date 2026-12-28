"""
Unit tests for the Apify service.

Uses ``respx`` (httpx mock) to simulate the Apify REST API without making
real network calls.
"""
from __future__ import annotations

import httpx
import pytest
import respx
from httpx import Response

from app.models.schemas import RawLead
from app.services import apify_service
from app.services.apify_service import ApifyError, fetch_leads
from app.utils.config import settings

# Ensure credentials are set for testing
settings.APIFY_TOKEN = "test-token"
settings.APIFY_ACTOR_ID = "harvestapi~linkedin-profile-search"


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    """Skip the real sleeps between retries and polls."""

    async def instant(_seconds):
        return None

    monkeypatch.setattr(apify_service.asyncio, "sleep", instant)


MOCK_RUN_RESPONSE = {
    "data": {
        "id": "run-123",
        "status": "READY",
    }
}

MOCK_STATUS_SUCCEEDED = {
    "data": {
        "id": "run-123",
        "status": "SUCCEEDED",
    }
}

MOCK_DATASET_ITEMS = [
    {
        "firstName": "Jane",
        "lastName": "Doe",
        "currentPositions": [
            {"title": "Product Manager", "companyName": "Acme Corp"}
        ],
        "linkedinUrl": "https://linkedin.com/in/janedoe",
    },
    {
        "firstName": "John",
        "lastName": "Smith",
        "currentPositions": [
            {"title": "CTO", "companyName": "TechCo"}
        ],
        "linkedinUrl": "https://linkedin.com/in/johnsmith",
    },
]


@pytest.mark.asyncio
async def test_fetch_leads_happy_path():
    """Apify run succeeds and returns normalised leads."""
    with respx.mock(assert_all_called=False) as mock:
        # Start run
        mock.post(url__regex=r".*/acts/.*/runs.*").respond(
            200, json=MOCK_RUN_RESPONSE
        )
        # Poll status
        mock.get(url__regex=r".*/actor-runs/run-123$").respond(
            200, json=MOCK_STATUS_SUCCEEDED
        )
        # Fetch dataset
        mock.get(url__regex=r".*/actor-runs/run-123/dataset/items.*").respond(
            200, json=MOCK_DATASET_ITEMS
        )

        leads = await fetch_leads("product manager", limit=10)

    assert len(leads) == 2
    assert isinstance(leads[0], RawLead)
    assert leads[0].name == "Jane Doe"
    assert leads[0].company == "Acme Corp"
    assert leads[1].title == "CTO"
    assert leads[1].linkedin_url == "https://linkedin.com/in/johnsmith"


@pytest.mark.asyncio
async def test_fetch_leads_actor_fails():
    """Apify run ends with FAILED status — should raise ApifyError."""
    failed_status = {"data": {"id": "run-456", "status": "FAILED"}}
    start_resp = {"data": {"id": "run-456", "status": "READY"}}

    with respx.mock(assert_all_called=False) as mock:
        mock.post(url__regex=r".*/acts/.*/runs.*").respond(200, json=start_resp)
        mock.get(url__regex=r".*/actor-runs/run-456$").respond(
            200, json=failed_status
        )

        with pytest.raises(ApifyError, match="FAILED"):
            await fetch_leads("test query", limit=5)


@pytest.mark.asyncio
async def test_token_is_sent_as_header_and_never_logged(caplog):
    """The token must not appear in request URLs, which httpx logs at INFO."""
    with caplog.at_level("INFO"), respx.mock() as mock:
        mock.post(url__regex=r".*/acts/.*/runs$").respond(200, json=MOCK_RUN_RESPONSE)
        mock.get(url__regex=r".*/actor-runs/run-123$").respond(
            200, json=MOCK_STATUS_SUCCEEDED
        )
        mock.get(url__regex=r".*/run-123/dataset/items$").respond(200, json=[])

        await fetch_leads("query", limit=1)

        requests = [call.request for call in mock.calls]

    assert len(requests) == 3
    for request in requests:
        assert request.headers["Authorization"] == "Bearer test-token"
        assert "test-token" not in str(request.url)
    assert "HTTP Request" in caplog.text  # httpx really did log the URLs
    assert "test-token" not in caplog.text


@pytest.mark.asyncio
async def test_failed_status_check_resumes_the_same_run():
    """A dropped poll must not start, and pay for, a second actor run."""
    with respx.mock() as mock:
        start = mock.post(url__regex=r".*/runs$").respond(200, json=MOCK_RUN_RESPONSE)
        poll = mock.get(url__regex=r".*/actor-runs/run-123$").mock(
            side_effect=[
                httpx.ReadTimeout("slow"),
                Response(503),
                Response(200, json=MOCK_STATUS_SUCCEEDED),
            ]
        )
        mock.get(url__regex=r".*/dataset/items$").respond(200, json=MOCK_DATASET_ITEMS)

        leads = await fetch_leads("query")

    assert len(leads) == 2
    assert start.call_count == 1
    assert poll.call_count == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [Response(401), Response(500), httpx.ReadTimeout("slow")]
)
async def test_run_start_is_not_retried_when_a_run_may_exist(failure):
    with respx.mock() as mock:
        start = mock.post(url__regex=r".*/runs$").mock(side_effect=[failure])
        with pytest.raises(ApifyError, match="start the Apify run"):
            await fetch_leads("query")

    assert start.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [Response(429), httpx.ConnectError("refused")])
async def test_run_start_is_retried_when_no_run_was_created(failure):
    with respx.mock() as mock:
        start = mock.post(url__regex=r".*/runs$").mock(
            side_effect=[failure, Response(200, json=MOCK_RUN_RESPONSE)]
        )
        mock.get(url__regex=r".*/actor-runs/run-123$").respond(
            200, json=MOCK_STATUS_SUCCEEDED
        )
        mock.get(url__regex=r".*/dataset/items$").respond(200, json=[])
        assert await fetch_leads("query") == []

    assert start.call_count == 2


@pytest.mark.asyncio
async def test_gives_up_after_max_retries():
    with respx.mock() as mock:
        mock.post(url__regex=r".*/runs$").respond(200, json=MOCK_RUN_RESPONSE)
        poll = mock.get(url__regex=r".*/actor-runs/run-123$").respond(503)
        with pytest.raises(ApifyError, match="after 3 attempts: HTTP 503"):
            await fetch_leads("query")

    assert poll.call_count == 3


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ({"firstName": "Jane", "lastName": None}, "Jane"),
        ({"firstName": None, "lastName": None, "fullName": "Jane Doe"}, "Jane Doe"),
        ({"name": " Jane Doe "}, "Jane Doe"),
        ({}, ""),
    ],
)
def test_normalise_item_handles_null_and_alternative_names(item, expected):
    assert apify_service._normalise_item(item).name == expected
