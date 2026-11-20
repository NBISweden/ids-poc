"""
Static demo datasets for the subunit adaptor stub.

In a real deployment this module would be replaced by actual calls into the
subunit's own project management system (PMS). For this proof of concept
each subunit just returns canned data, keyed by its own local project id.

Fields are deliberately incomplete on some records (set to None) to
demonstrate the portal's priority-fallback merge logic: if the
highest-priority subunit doesn't have a value for a field, the portal
falls through to the next subunit in priority order.

Some records also carry an optional "analyses" block - lab-work data
(analysis type -> runs -> samples) that the portal displays generically,
per subunit, without merging it. NGI and CG (both of which do lab work)
use it with completely different sample fields, on purpose, to show the
portal doesn't assume any particular shape. NBIS (bioinformatics support,
no lab work) and NGI's other project omit it entirely, to show the "Lab
data" section only appears when there's actually something to show.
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
            "analyses": [
                {
                    "analysis_type": "Whole genome sequencing",
                    "runs": [
                        {
                            "run_name": "Run A (NovaSeq, 2026-10-12)",
                            "samples": [
                                {"sample_id": "NGI-S1", "lane": 1, "reads_million": 412.3, "percent_q30": 92.1, "status": "pass"},
                                {"sample_id": "NGI-S2", "lane": 1, "reads_million": 389.7, "percent_q30": 91.8, "status": "pass"},
                                {"sample_id": "NGI-S3", "lane": 2, "reads_million": 55.2, "percent_q30": 85.0, "status": "fail"},
                            ],
                        },
                        {
                            "run_name": "Run B (NovaSeq, 2026-11-02)",
                            "samples": [
                                {"sample_id": "NGI-S3", "lane": 1, "reads_million": 401.9, "percent_q30": 93.4, "status": "pass"},
                            ],
                        },
                    ],
                }
            ],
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
            "analyses": [
                {
                    "analysis_type": "Sample QC & reporting",
                    "runs": [
                        {
                            "run_name": "Batch 2026-11-05",
                            "samples": [
                                {"sample_id": "CG-001", "concentration_ng_ul": 45.2, "qc_status": "approved", "reviewer": "Anna Berg"},
                                {"sample_id": "CG-002", "concentration_ng_ul": 12.1, "qc_status": "flagged", "reviewer": "Anna Berg"},
                            ],
                        }
                    ],
                }
            ],
        },
    },
}
