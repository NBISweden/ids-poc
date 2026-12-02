"""
HTTP client for talking to subunit adaptor APIs.

The portal only ever knows a subunit's base_url and api_key (kept in the
Subunit table, loaded from subunits_config.json) - it never talks to the
subunit's real PMS directly. Every page load tries the adaptor live first;
if it's unreachable, errors, or doesn't know the local_id, we fall back to
the last successful response we cached for that subunit/local_id, so a
single subunit outage doesn't blank its data out of the portal. If we've
never successfully fetched that local_id before, it's simply unavailable.
"""

import datetime
from dataclasses import dataclass

import httpx
from sqlalchemy.orm import Session

from . import config
from .models import Subunit, SubunitDataCache


@dataclass
class SubunitFetchResult:
    data: dict | None
    stale: bool  # True if `data` came from cache because the live fetch failed
    fetched_at: datetime.datetime | None  # when this data was actually produced by the adaptor


def _load_cache(db: Session, subunit_id: int, local_id: str) -> SubunitDataCache | None:
    return (
        db.query(SubunitDataCache)
        .filter_by(subunit_id=subunit_id, local_id=local_id)
        .first()
    )


def _save_cache(db: Session, subunit_id: int, local_id: str, data: dict) -> None:
    row = _load_cache(db, subunit_id, local_id)
    now = datetime.datetime.utcnow()
    if row is None:
        db.add(SubunitDataCache(subunit_id=subunit_id, local_id=local_id, data=data, fetched_at=now))
    else:
        row.data = data
        row.fetched_at = now
    db.commit()


async def fetch_subunit_project(subunit: Subunit, local_id: str, db: Session) -> SubunitFetchResult:
    """Fetch the normalized project record for one subunit link.

    Always tries the adaptor live first. On success, caches the response
    for this subunit/local_id and returns it fresh (stale=False). On
    failure, falls back to the last cached response if one exists
    (stale=True) - callers should surface that to the user rather than
    treating it as current. Only returns data=None if we have never
    successfully fetched this local_id before.
    """
    url = f"{subunit.base_url.rstrip('/')}/projects/{local_id}"
    headers = {"X-API-Key": subunit.api_key}
    data = None
    try:
        async with httpx.AsyncClient(timeout=config.SUBUNIT_REQUEST_TIMEOUT_SECONDS) as client:
            response = await client.get(url, headers=headers)
        if response.status_code == 200:
            data = response.json()
    except httpx.HTTPError:
        data = None

    if data is not None:
        _save_cache(db, subunit.id, local_id, data)
        return SubunitFetchResult(data=data, stale=False, fetched_at=datetime.datetime.utcnow())

    cached = _load_cache(db, subunit.id, local_id)
    if cached is not None:
        return SubunitFetchResult(data=cached.data, stale=True, fetched_at=cached.fetched_at)
    return SubunitFetchResult(data=None, stale=False, fetched_at=None)


async def push_subunit_project(subunit: Subunit, local_id: str, fields: dict) -> dict | None:
    """Write fields to a subunit adaptor that supports it (currently only the
    "custom notes" adaptor, which is backed by its own writable database).

    Returns the adaptor's stored record on success, or None if the adaptor
    is unreachable or rejects the write - callers should treat that as a
    failed save, not silently succeed. Writes are never served from cache:
    if the adaptor is down there's nothing sensible to fall back to.
    """
    url = f"{subunit.base_url.rstrip('/')}/projects/{local_id}"
    headers = {"X-API-Key": subunit.api_key}
    try:
        async with httpx.AsyncClient(timeout=config.SUBUNIT_REQUEST_TIMEOUT_SECONDS) as client:
            response = await client.put(url, headers=headers, json=fields)
        if response.status_code == 200:
            return response.json()
        return None
    except httpx.HTTPError:
        return None
