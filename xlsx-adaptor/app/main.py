"""
Adaptor for a subunit whose "PMS" is just a shared xlsx file.

Implements the same read contract as every other adaptor (GET /health,
GET /projects/{local_id} - see docs/ADAPTOR_API.md), but the backing store
is a spreadsheet on disk rather than static data or a database - see
xlsx_store.py for the load/reload logic.

This app's own interactive docs (Swagger UI) are at GET /docs once running.
"""

import os
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from . import xlsx_store

API_KEY = os.environ.get("ADAPTOR_API_KEY", "changeme")

app = FastAPI(
    title="xlsx-backed subunit adaptor",
    description="Adaptor for a subunit that tracks projects in a spreadsheet instead of a PMS (see docs/ADAPTOR_API.md).",
    version="0.1.0",
)


class HealthResponse(BaseModel):
    status: str
    subunit: str
    known_projects: int


class AnalysisRun(BaseModel):
    run_name: str
    samples: list[dict[str, Any]]


class Analysis(BaseModel):
    analysis_type: str
    runs: list[AnalysisRun]


class ProjectRecord(BaseModel):
    local_id: str
    title: str | None = None
    description: str | None = None
    pi: str | None = None
    assignees: list[str] = Field(default_factory=list)
    status: str | None = None
    updated_at: str | None = None
    analyses: list[Analysis] | None = None


def _check_api_key(x_api_key: str | None) -> None:
    if not x_api_key or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


@app.on_event("startup")
def on_startup():
    # Fail loudly at startup if the configured file is missing or malformed,
    # rather than on the first real request.
    xlsx_store.ensure_fresh()


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["health"],
    summary="Liveness check",
    description="No authentication required. Re-reads the xlsx file if it changed, and reports how many rows it found.",
)
def health():
    try:
        count = len(xlsx_store.all_local_ids())
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"failed to read xlsx file: {exc}")
    return {"status": "ok", "subunit": "xlsx", "known_projects": count}


@app.get(
    "/projects/{local_id}",
    response_model=ProjectRecord,
    tags=["projects"],
    summary="Get a project's record from the spreadsheet",
    description=(
        "Re-reads the xlsx file first if its mtime has changed since the last "
        "read, so an edit saved just before this request is picked up."
    ),
    responses={
        401: {"description": "missing or invalid X-API-Key"},
        404: {"description": "no row for this local_id in the xlsx file"},
        500: {"description": "the xlsx file is missing or malformed"},
    },
)
def get_project(local_id: str, x_api_key: str | None = Header(default=None)):
    _check_api_key(x_api_key)
    try:
        record = xlsx_store.get_project(local_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"failed to read xlsx file: {exc}")
    if record is None:
        raise HTTPException(status_code=404, detail=f"no row for local_id '{local_id}' in the xlsx file")
    return record
