"""
Adaptor for a subunit whose "PMS" is just a shared xlsx file.

Implements the same read contract as every other adaptor (GET /health,
GET /projects/{local_id}), but the backing store is a spreadsheet on disk
rather than static data or a database - see xlsx_store.py for the
load/reload logic.
"""

import os

from fastapi import FastAPI, Header, HTTPException

from . import xlsx_store

API_KEY = os.environ.get("ADAPTOR_API_KEY", "changeme")

app = FastAPI(title="xlsx-backed subunit adaptor", version="0.1.0")


def _check_api_key(x_api_key: str | None) -> None:
    if not x_api_key or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


@app.on_event("startup")
def on_startup():
    # Fail loudly at startup if the configured file is missing or malformed,
    # rather than on the first real request.
    xlsx_store.ensure_fresh()


@app.get("/health")
def health():
    try:
        count = len(xlsx_store.all_local_ids())
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"failed to read xlsx file: {exc}")
    return {"status": "ok", "subunit": "xlsx", "known_projects": count}


@app.get("/projects/{local_id}")
def get_project(local_id: str, x_api_key: str | None = Header(default=None)):
    _check_api_key(x_api_key)
    try:
        record = xlsx_store.get_project(local_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"failed to read xlsx file: {exc}")
    if record is None:
        raise HTTPException(status_code=404, detail=f"no row for local_id '{local_id}' in the xlsx file")
    return record
