# LinkedIn Sales Navigator MCP Tool

Extract structured lead data from LinkedIn Sales Navigator via **Apify** and enrich it with email & phone contact info using the **Apollo** API. Built with FastAPI, async Python, and packaged with `uv`.

## Architecture

```
Client  ─►  POST /search  ─►  Apify (LinkedIn scraper)
                                    │
                                    ▼
                              Apollo (enrichment)
                                    │
                                    ▼
                              Enriched leads JSON
```

### Directory Structure

```
linkedin-mcp-tool/
├── app/
│   ├── routes/
│   │   └── mcp_tool.py         # FastAPI endpoints + MCP tool schema
│   ├── services/
│   │   ├── apify_service.py    # Apify HTTP client (retries, polling)
│   │   ├── apollo_service.py   # Apollo enrichment (batched async)
│   │   └── pipeline.py         # Search + enrich, shared by the API and MCP server
│   ├── models/
│   │   └── schemas.py          # Pydantic schemas for I/O validation
│   └── utils/
│       └── config.py           # Env var parsing and config
├── tests/
│   ├── test_apify_service.py   # Mocked Apify tests
│   ├── test_apollo_service.py  # Mocked Apollo tests
│   └── test_mcp_server.py      # MCP tool, through an in-process client
├── main.py                     # FastAPI application entry-point
├── mcp_server.py               # MCP server entry-point (stdio)
├── .env                        # API keys (not committed)
├── Dockerfile                  # Container definition
└── pyproject.toml              # Project metadata & dependencies
```

## Prerequisites

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)** (fast Python package manager)
- **Apify API Token** — [Get one here](https://console.apify.com/account/integrations)
- **Apollo API Key** — [Get one here](https://app.apollo.io/#/settings/integrations/api)

## Quick Start

### 1. Clone & Install

```bash
git clone <repo-url>
cd linkedin-mcp-tool
uv sync
```

### 2. Configure Environment Variables

Create a `.env` file in the project root:

```env
APIFY_TOKEN=your_apify_token_here
APOLLO_API_KEY=your_apollo_api_key_here

# Optional overrides
# APIFY_ACTOR_ID=harvestapi/linkedin-profile-search
# APIFY_TIMEOUT=300
# APIFY_POLL_INTERVAL=5
# APOLLO_TIMEOUT=30
# APOLLO_BATCH_SIZE=5
```

### 3. Run the Server

```bash
uv run uvicorn main:app --reload --port 8000
```

The API will be available at `http://localhost:8000`.

## Use It from an MCP Client

`mcp_server.py` serves the search as an MCP tool over stdio. For Claude Desktop,
add this to `claude_desktop_config.json`, using the absolute path to your clone:

```json
{
  "mcpServers": {
    "linkedin-leads": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/linkedin_mcp", "run", "python", "mcp_server.py"],
      "env": {
        "APIFY_TOKEN": "your_apify_token_here",
        "APOLLO_API_KEY": "your_apollo_key_here"
      }
    }
  }
}
```

Each call spends Apify and Apollo credits.

## API Endpoints

### `POST /search`

Search for LinkedIn leads and enrich them with Apollo contact data.

**Request:**

```json
{
  "query": "CTO fintech San Francisco",
  "limit": 5
}
```

**Response:**

```json
{
  "query": "CTO fintech San Francisco",
  "total": 5,
  "leads": [
    {
      "name": "Jane Doe",
      "title": "Chief Technology Officer",
      "company": "FinCorp",
      "linkedin_url": "https://linkedin.com/in/janedoe",
      "email": "jane@fincorp.com",
      "phone": "+1-555-0100"
    }
  ]
}
```

### `GET /health`

Liveness probe.

```json
{ "status": "ok" }
```

### `GET /mcp/tool-schema`

Returns the MCP tool schema for registering this tool with MCP-compatible AI clients.

## MCP Tool Schema

The tool exposes the following MCP-compatible schema:

| Field   | Type    | Required | Description                                  |
| ------- | ------- | -------- | -------------------------------------------- |
| `query` | string  | ✅       | LinkedIn search query or Sales Navigator URL |
| `limit` | integer | ❌       | Max leads to return (1–100, default 10)      |

## Testing

Run the full test suite with mocked external calls:

```bash
uv run pytest tests/ -v
```

## Docker

### Build

```bash
docker build -t linkedin-mcp-tool .
```

## RUN

```bash
docker run -p 8000:8000 \
  -e APIFY_TOKEN=your_token \
  -e APOLLO_API_KEY=your_key \
  linkedin-mcp-tool
```

## Configuration Reference

| Variable             | Default                              | Description                        |
| -------------------- | ------------------------------------ | ---------------------------------- |
| `APIFY_TOKEN`        | *(required)*                         | Apify API token                    |
| `APOLLO_API_KEY`     | *(required)*                         | Apollo API key                     |
| `APIFY_ACTOR_ID`     | `harvestapi/linkedin-profile-search` | Apify actor to use                 |
| `APIFY_TIMEOUT`      | `300`                                | Max seconds to wait for Apify run  |
| `APIFY_POLL_INTERVAL`| `5`                                  | Seconds between Apify status polls |
| `APOLLO_TIMEOUT`     | `30`                                 | Timeout for Apollo API calls       |
| `APOLLO_BATCH_SIZE`  | `5`                                  | Concurrent Apollo enrichment calls |
