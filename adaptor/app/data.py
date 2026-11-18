"""
Static demo datasets for the subunit adaptor stub.

In a real deployment this module would be replaced by actual calls into the
subunit's own project management system (PMS). For this proof of concept
each subunit just returns canned data, keyed by its own local project id.

Fields are deliberately incomplete on some records (set to None) to
demonstrate the portal's priority-fallback merge logic: if the
highest-priority subunit doesn't have a value for a field, the portal
falls through to the next subunit in priority order.
"""

# subunit_name -> local_id -> record
DATASETS = {
    "ngi": {
        "P12345": {
            "local_id": "P12345",
            "title": "Whole genome sequencing of Nordic spruce populations",
            "description": None,  # NGI hasn't filled in a description for this one
            "pi": "Dr. Lena Svensson",
            "assignees": ["Lena Svensson", "Erik Johansson"],
            "status": "sequencing_in_progress",
            "updated_at": "2026-11-10T09:15:00Z",
        },
        "P12900": {
            "local_id": "P12900",
            "title": "Targeted panel sequencing, cohort B",
            "description": "Re-sequencing of a 48-gene panel across cohort B samples.",
            "pi": "Dr. Lena Svensson",
            "assignees": ["Lena Svensson"],
            "status": "completed",
            "updated_at": "2026-10-02T14:00:00Z",
        },
    },
    "nbis": {
        "NBIS-2024-033": {
            "local_id": "NBIS-2024-033",
            "title": "Spruce genome assembly & annotation support",
            "description": (
                "Bioinformatics support for de novo assembly and functional "
                "annotation of Nordic spruce whole genome sequencing data."
            ),
            "pi": "Prof. Martin Dahlo",
            "assignees": ["Martin Dahlo", "Workflow Team"],
            "status": "active",
            "updated_at": "2026-11-15T11:42:00Z",
        },
        "NBIS-2023-191": {
            "local_id": "NBIS-2023-191",
            "title": None,  # no title recorded locally; portal falls back elsewhere
            "description": "Variant calling pipeline support for panel re-sequencing.",
            "pi": None,
            "assignees": [],
            "status": "closed",
            "updated_at": "2026-09-20T08:30:00Z",
        },
    },
    "cg": {
        "CG-881": {
            "local_id": "CG-881",
            "title": "Spruce WGS - clinical QC & reporting",
            "description": "Quality control and reporting pipeline for spruce WGS data.",
            "pi": "Dr. Anna Berg",
            "assignees": ["Anna Berg"],
            "status": "in_review",
            "updated_at": "2026-11-05T16:20:00Z",
        },
    },
}
