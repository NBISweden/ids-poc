"""
"Custom notes" adaptor.

Implements the exact same read contract as every other subunit adaptor
(GET /health, GET /projects/{local_id}), so the portal can treat it as just
another entry in a project's priority list and per-field pinning. The
difference is that this one is genuinely writable: it also exposes a PUT
endpoint the portal's employee-only "edit custom text" form calls into,
backed by its own small SQLite database rather than a real PMS.
"""

import datetime
import os

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from . import db

API_KEY = os.environ.get("ADAPTOR_API_KEY", "changeme")

app = FastAPI(title="Custom notes adaptor", version="0.1.0")


class ProjectFieldsIn(BaseModel):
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


@app.get("/health")
def health():
    return {"status": "ok", "subunit": "custom"}


@app.get("/projects/{local_id}")
def get_project(local_id: str, x_api_key: str | None = Header(default=None)):
    _check_api_key(x_api_key)
    entry = db.get_entry(local_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"no custom entry for '{local_id}'")
    return entry


@app.put("/projects/{local_id}")
def put_project(
    local_id: str, payload: ProjectFieldsIn, x_api_key: str | None = Header(default=None)
):
    _check_api_key(x_api_key)
    now = datetime.datetime.utcnow().isoformat() + "Z"
    return db.put_entry(local_id, payload.model_dump(), now)
