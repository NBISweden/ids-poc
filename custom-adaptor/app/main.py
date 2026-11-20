"""
"Custom notes" adaptor.

Implements the exact same read contract as every other subunit adaptor
(GET /health, GET /projects/{local_id} - see docs/ADAPTOR_API.md), so the
portal can treat it as just another entry in a project's priority list and
per-field pinning. The difference is that this one is genuinely writable:
it also exposes a PUT endpoint the portal's employee-only "edit custom
text" form calls into, backed by its own small SQLite database rather
than a real PMS.

This app's own interactive docs (Swagger UI) are at GET /docs once running.
"""

import datetime
import os
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from . import db

API_KEY = os.environ.get("ADAPTOR_API_KEY", "changeme")

app = FastAPI(
    title="Custom notes adaptor",
    description="Writable adaptor backing the portal's per-project 'custom text' feature (see docs/ADAPTOR_API.md).",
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


class ProjectFieldsIn(BaseModel):
    """Request body for PUT /projects/{local_id} - a full replace of the
    stored entry's fields, not a merge with whatever was there before."""

    title: str | None = None
    description: str | None = None
    pi: str | None = None
    assignees: list[str] | None = None
    status: str | None = None


def _check_api_key(x_api_key: str | None) -> None:
    if not x_api_key or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


@app.on_event("startup")
def on_startup():
    db.init_db()


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["health"],
    summary="Liveness check",
    description="No authentication required. Confirms this adaptor is up and can read its own database.",
)
def health():
    return {"status": "ok", "subunit": "custom", "known_projects": db.count_entries()}


@app.get(
    "/projects/{local_id}",
    response_model=ProjectRecord,
    tags=["projects"],
    summary="Get a project's custom-text record",
    responses={
        401: {"description": "missing or invalid X-API-Key"},
        404: {"description": "no custom entry has been saved for this local_id yet"},
    },
)
def get_project(local_id: str, x_api_key: str | None = Header(default=None)):
    _check_api_key(x_api_key)
    entry = db.get_entry(local_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"no custom entry for '{local_id}'")
    return entry


@app.put(
    "/projects/{local_id}",
    response_model=ProjectRecord,
    tags=["projects"],
    summary="Save (replace) a project's custom-text record",
    description=(
        "Full replace, not a merge: whatever fields you send become the new "
        "stored record. Creates the entry if it doesn't exist yet."
    ),
    responses={401: {"description": "missing or invalid X-API-Key"}},
)
def put_project(
    local_id: str, payload: ProjectFieldsIn, x_api_key: str | None = Header(default=None)
):
    _check_api_key(x_api_key)
    now = datetime.datetime.utcnow().isoformat() + "Z"
    return db.put_entry(local_id, payload.model_dump(), now)
