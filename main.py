"""
LinkedIn Sales Navigator MCP Tool — FastAPI application entry-point.
"""
from __future__ import annotations

import logging
import sys
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.routes.mcp_tool import router as mcp_router

# ── Logging ────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("linkedin_mcp")

# ── FastAPI app ────────────────────────────────────────────────────────────
app = FastAPI(
    title="LinkedIn Sales Navigator MCP Tool",
    description=(
        "Extract structured LinkedIn Sales Navigator data via Apify and "
        "enrich leads with email & phone via Apollo."
    ),
    version="1.0.0",
)

# CORS — allow all origins for development; lock down in production
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Logging middleware ─────────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000
    logger.info(
        "%s %s -> %d (%.1f ms)",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


# ── Register routers ──────────────────────────────────────────────────────
app.include_router(mcp_router)


# ── Convenience runner ────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
