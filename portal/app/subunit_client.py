"""
HTTP client for talking to subunit adaptor APIs.

The portal only ever knows a subunit's base_url and api_key (kept in the
Subunit table, loaded from subunits_config.json) - it never talks to the
subunit's real PMS directly. If a subunit's adaptor is unreachable or
returns an error, we treat that subunit's data as simply unavailable
rather than failing the whole page.
"""

import httpx

from . import config
from .models import Subunit


async def fetch_subunit_project(subunit: Subunit, local_id: str) -> dict | None:
    """Fetch the normalized project record for one subunit link.

    Returns None if the subunit adaptor is unreachable, errors, or doesn't
    know about this local_id - callers should treat that as "data
    unavailable from this subunit right now", not as a fatal error.
    """
    url = f"{subunit.base_url.rstrip('/')}/projects/{local_id}"
    headers = {"X-API-Key": subunit.api_key}
    try:
        async with httpx.AsyncClient(timeout=config.SUBUNIT_REQUEST_TIMEOUT_SECONDS) as client:
            response = await client.get(url, headers=headers)
        if response.status_code == 200:
            return response.json()
        return None
    except httpx.HTTPError:
        return None


async def push_subunit_project(subunit: Subunit, local_id: str, fields: dict) -> dict | None:
    """Write fields to a subunit adaptor that supports it (currently only the
    "custom notes" adaptor, which is backed by its own writable database).

    Returns the adaptor's stored record on success, or None if the adaptor
    is unreachable or rejects the write - callers should treat that as a
    failed save, not silently succeed.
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
