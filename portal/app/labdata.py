"""
Normalizes the optional, per-subunit "analyses" lab-data block into a shape
templates can render generically, without knowing what fields any
particular subunit's samples have.

Lab subunits are free to report this or not - a subunit's adaptor simply
omits the "analyses" key (or returns an empty list) if there's nothing to
show, and the portal only renders a "Lab data" section for a project if at
least one linked subunit actually provided some.

Unlike title/description/etc, analyses are NOT merged across subunits by
priority - there's no general way to reconcile two subunits' sample lists,
so each lab subunit's analyses/runs/samples are shown under its own name.

Expected shape from an adaptor (anything not matching this is just
skipped, not errored on - one subunit's malformed data shouldn't break the
page for every other subunit):

    "analyses": [
      {
        "analysis_type": "Whole genome sequencing",
        "runs": [
          {
            "run_name": "Run A (NovaSeq, 2026-10-12)",
            "samples": [
              {"sample_id": "S1", "reads_million": 412.3, "status": "pass"},
              ...
            ]
          }
        ]
      }
    ]

Sample dicts can have any keys at all - the table columns shown are just
the union of whatever keys actually appear, with a recognizable id column
(sample_id/id/name) pinned first.
"""

ID_KEYS = ("sample_id", "id", "name")


def _as_list(value) -> list:
    return value if isinstance(value, list) else []


def _run_columns(samples: list[dict]) -> list[str]:
    columns: list[str] = []
    for sample in samples:
        for key in sample.keys():
            if key not in columns:
                columns.append(key)
    for id_key in ID_KEYS:
        if id_key in columns:
            columns.remove(id_key)
            columns.insert(0, id_key)
            break
    return columns


def _normalize_run(run) -> dict | None:
    if not isinstance(run, dict):
        return None
    samples = [s for s in _as_list(run.get("samples")) if isinstance(s, dict) and s]
    if not samples:
        return None
    return {
        "run_name": str(run.get("run_name") or "Run"),
        "columns": _run_columns(samples),
        "samples": samples,
    }


def _normalize_analysis(analysis) -> dict | None:
    if not isinstance(analysis, dict):
        return None
    runs = [r for r in (_normalize_run(r) for r in _as_list(analysis.get("runs"))) if r]
    if not runs:
        return None
    return {
        "analysis_type": str(analysis.get("analysis_type") or "Analysis"),
        "runs": runs,
    }


def extract_lab_sections(snapshots) -> list[dict]:
    """snapshots: list of merge.SubunitSnapshot, already in priority order.

    Returns one entry per subunit that has at least one analysis with at
    least one run with at least one sample - an empty list means "nothing
    to show", which callers use to hide the whole section.
    """
    sections = []
    for snap in snapshots:
        if not snap.available:
            continue
        analyses = [a for a in (_normalize_analysis(a) for a in _as_list(snap.data.get("analyses"))) if a]
        if not analyses:
            continue
        sections.append(
            {
                "subunit_key": snap.subunit_key,
                "subunit_display_name": snap.subunit_display_name,
                "analyses": analyses,
            }
        )
    return sections
