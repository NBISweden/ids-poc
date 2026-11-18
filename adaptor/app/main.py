"""
Generic subunit adaptor API.

This is the contract every SciLifeLab subunit is expected to implement so
that the SLLID portal can fetch a normalized view of a project from each
subunit's own PMS, without the portal ever needing to know the details of
that PMS (or holding its API key).

For this proof of concept, the adaptor just serves static data from
`data.py`. Later, a real subunit would swap the body of `get_project` for
calls into its actual PMS API, using whatever credentials it keeps local to
itself.

Endpoints:
    GET /health                 -> liveness/identity check, no auth
    GET /projects/{local_id}    -> normalized project record, requires X-API-Key
"""

import os

from fastapi import FastAPI, Header, HTTPException

from .data import DATASETS

SUBUNIT_NAME = os.environ.get("SUBUNIT_NAME", "demo")
API_KEY = os.environ.get("ADAPTOR_API_KEY", "changeme")

app = FastAPI(
    title=f"{SUBUNIT_NAME} subunit adaptor",
    description="Stub PMS adaptor implementing the SLLID portal contract.",
    version="0.1.0",
)

PROJECTS = DATASETS.get(SUBUNIT_NAME, {})


def _check_api_key(x_api_key: str | None) -> None:
    if not x_api_key or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


@app.get("/health")
def health():
    return {"status": "ok", "subunit": SUBUNIT_NAME, "known_projects": len(PROJECTS)}


@app.get("/projects/{local_id}")
def get_project(local_id: str, x_api_key: str | None = Header(default=None)):
    """Return the normalized project record for this subunit's local id.

    Required fields in the response (any may be null if the subunit has no
    value for it): local_id, title, description, pi, assignees, status,
    updated_at.
    """
    _check_api_key(x_api_key)
    record = PROJECTS.get(local_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"no project '{local_id}' at subunit '{SUBUNIT_NAME}'")
    return record
