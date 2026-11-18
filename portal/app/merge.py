"""
Priority-based merge of per-subunit project data into a single view.

For each ProjectLink on a Project (already ordered by ascending priority -
see ProjectLink.priority and Project.links' order_by), fetch that
subunit's record and then, for each displayed field, take the first
non-null value found when walking links in priority order.
"""

import asyncio
from dataclasses import dataclass, field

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
    data: dict = field(default_factory=dict)


@dataclass
class MergedProject:
    sllid: str
    fields: dict  # field_name -> (value, source_subunit_key_or_None)
    snapshots: list[SubunitSnapshot]


async def build_merged_project(project: Project) -> MergedProject:
    links = sorted(project.links, key=lambda link: link.priority)

    results = await asyncio.gather(
        *(fetch_subunit_project(link.subunit, link.local_id) for link in links)
    )

    snapshots: list[SubunitSnapshot] = []
    for link, data in zip(links, results):
        snapshots.append(
            SubunitSnapshot(
                link_id=link.id,
                subunit_key=link.subunit.key,
                subunit_display_name=link.subunit.display_name,
                local_id=link.local_id,
                priority=link.priority,
                available=data is not None,
                data=data or {},
            )
        )

    fields: dict[str, tuple] = {}
    for field_name in MERGED_FIELDS:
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
        fields[field_name] = (value, source)

    return MergedProject(sllid=project.sllid, fields=fields, snapshots=snapshots)
