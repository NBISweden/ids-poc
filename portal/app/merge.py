"""
Priority-based merge of per-subunit project data into a single view, with
optional per-field pinning to a specific subunit.

For each ProjectLink on a Project (already ordered by ascending priority -
see ProjectLink.priority and Project.links' order_by), fetch that
subunit's record. Then, for each displayed field:
  - if the field has been explicitly pinned to a subunit (via
    ProjectFieldSource) that is still linked to the project, use that
    subunit's value for the field, whether or not it's actually available.
  - otherwise walk links in priority order and take the first non-null
    value found (the "automatic" behaviour).
"""

import asyncio
import datetime
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from .models import Project
from .subunit_client import fetch_subunit_project

MERGED_FIELDS = ["title", "description", "pi", "assignees", "status"]


@dataclass
class SubunitSnapshot:
    link_id: int
    subunit_key: str
    subunit_display_name: str
    local_id: str
    priority: int
    available: bool
    stale: bool = False  # True if `data` is a cached copy, not a live response
    cached_at: datetime.datetime | None = None  # when this data was actually produced by the adaptor
    data: dict = field(default_factory=dict)


@dataclass
class FieldValue:
    value: object
    source: str | None  # subunit_key the value came from, or None if unavailable everywhere
    pinned: bool  # True if this field was explicitly pinned, rather than picked by priority


@dataclass
class MergedProject:
    sllid: str
    fields: dict[str, FieldValue]
    snapshots: list[SubunitSnapshot]


async def build_merged_project(
    project: Project, db: Session, field_sources: dict[str, str] | None = None
) -> MergedProject:
    field_sources = field_sources or {}
    links = sorted(project.links, key=lambda link: link.priority)

    results = await asyncio.gather(
        *(fetch_subunit_project(link.subunit, link.local_id, db) for link in links)
    )

    snapshots: list[SubunitSnapshot] = []
    for link, result in zip(links, results):
        snapshots.append(
            SubunitSnapshot(
                link_id=link.id,
                subunit_key=link.subunit.key,
                subunit_display_name=link.subunit.display_name,
                local_id=link.local_id,
                priority=link.priority,
                available=result.data is not None,
                stale=result.stale,
                cached_at=result.fetched_at,
                data=result.data or {},
            )
        )
    snapshot_by_key = {snap.subunit_key: snap for snap in snapshots}

    fields: dict[str, FieldValue] = {}
    for field_name in MERGED_FIELDS:
        pinned_key = field_sources.get(field_name)
        pinned_snap = snapshot_by_key.get(pinned_key) if pinned_key else None
        if pinned_snap is not None:
            value = pinned_snap.data.get(field_name) if pinned_snap.available else None
            fields[field_name] = FieldValue(value=value, source=pinned_snap.subunit_key, pinned=True)
            continue

        value = None
        source = None
        for snap in snapshots:
            if not snap.available:
                continue
            candidate = snap.data.get(field_name)
            # Treat empty lists/strings as "no value" too, so fallback kicks in.
            if candidate not in (None, "", []):
                value = candidate
                source = snap.subunit_key
                break
        fields[field_name] = FieldValue(value=value, source=source, pinned=False)

    return MergedProject(sllid=project.sllid, fields=fields, snapshots=snapshots)
