"""
Generic subunit adaptor API.

This is the contract every SciLifeLab subunit is expected to implement so
that the SLLID portal can fetch a normalized view of a project from each
subunit's own PMS, without the portal ever needing to know the details of
that PMS (or holding its API key). Full reference: docs/ADAPTOR_API.md.

For this proof of concept, the adaptor just serves static data from
`data.py`. Later, a real subunit would swap the body of `get_project` for
calls into its actual PMS API, using whatever credentials it keeps local to
itself.

Endpoints:
    GET /health                 -> liveness/identity check, no auth
    GET /projects/{local_id}    -> normalized project record, requires X-API-Key

This app's own interactive docs (Swagger UI) are at GET /docs once running.
"""

import os
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .data import DATASETS

SUBUNIT_NAME = os.environ.get("SUBUNIT_NAME", "demo")
API_KEY = os.environ.get("ADAPTOR_API_KEY", "changeme")

app = FastAPI(
    title=f"{SUBUNIT_NAME} subunit adaptor",
    description="Stub PMS adaptor implementing the SLLID portal contract (see docs/ADAPTOR_API.md).",
    version="0.1.0",
)

PROJECTS = DATASETS.get(SUBUNIT_NAME, {})


class HealthResponse(BaseModel):
    status: str
    subunit: str
    known_projects: int


class AnalysisRun(BaseModel):
    run_name: str
    samples: list[dict[str, Any]] = Field(
        description="Sample records for this run - any keys at all, there is no fixed sample schema."
    )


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
    analyses: list[Analysis] | None = Field(
        default=None,
        description="Optional lab-work data (analysis type -> runs -> samples). Omit or leave null/empty if not applicable.",
    )


def _check_api_key(x_api_key: str | None) -> None:
    if not x_api_key or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["health"],
    summary="Liveness check",
    description="No authentication required. Confirms this adaptor is up and can read its own backing store.",
)
def health():
    return {"status": "ok", "subunit": SUBUNIT_NAME, "known_projects": len(PROJECTS)}


@app.get(
    "/projects/{local_id}",
    response_model=ProjectRecord,
    tags=["projects"],
    summary="Get a project's normalized record",
    description=(
        "Returns this subunit's view of one project, keyed by this subunit's own "
        "local id. Any field besides local_id may be null - the portal's priority "
        "merge treats null as 'no opinion here' and falls back to the next linked "
        "subunit, not as an error."
    ),
    responses={
        401: {"description": "missing or invalid X-API-Key"},
        404: {"description": "no record for this local_id at this subunit"},
    },
)
def get_project(local_id: str, x_api_key: str | None = Header(default=None)):
    _check_api_key(x_api_key)
    record = PROJECTS.get(local_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"no project '{local_id}' at subunit '{SUBUNIT_NAME}'")
    return record
