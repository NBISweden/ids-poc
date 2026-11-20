"""
In-memory store for the xlsx-backed adaptor.

The whole point of this adaptor is for a subunit that keeps its project
list in a spreadsheet instead of a real PMS. The workbook is parsed into
memory once, then re-parsed only when the file's mtime changes - so a
request right after someone edits and saves the sheet picks up the new
data, but a steady stream of requests doesn't re-parse the file every
time.
"""

import os
import threading
from pathlib import Path

from openpyxl import load_workbook

XLSX_PATH = os.environ.get("XLSX_PATH", "/data/projects.xlsx")
XLSX_SHEET = os.environ.get("XLSX_SHEET") or None  # None = the workbook's active sheet

REQUIRED_COLUMNS = ["local_id", "title", "description", "pi", "assignees", "status"]

_lock = threading.Lock()
_cache = {"mtime": None, "records": {}}


def _cell_text(row: tuple, col_index: dict, name: str) -> str | None:
    idx = col_index[name]
    value = row[idx] if idx < len(row) else None
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _load_from_disk() -> dict:
    path = Path(XLSX_PATH)
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook[XLSX_SHEET] if XLSX_SHEET else workbook.active
        rows = sheet.iter_rows(values_only=True)

        header_row = next(rows, None)
        if header_row is None:
            return {}
        header = [str(cell).strip().lower() if cell is not None else "" for cell in header_row]
        col_index = {name: header.index(name) for name in REQUIRED_COLUMNS if name in header}
        missing = [name for name in REQUIRED_COLUMNS if name not in col_index]
        if missing:
            raise ValueError(f"'{path.name}' is missing required column(s): {', '.join(missing)}")

        records: dict[str, dict] = {}
        for row in rows:
            if row is None or all(cell is None for cell in row):
                continue
            local_id = _cell_text(row, col_index, "local_id")
            if not local_id:
                continue

            assignees_raw = _cell_text(row, col_index, "assignees")
            assignees = [a.strip() for a in assignees_raw.split(",") if a.strip()] if assignees_raw else []

            records[local_id] = {
                "local_id": local_id,
                "title": _cell_text(row, col_index, "title"),
                "description": _cell_text(row, col_index, "description"),
                "pi": _cell_text(row, col_index, "pi"),
                "assignees": assignees,
                "status": _cell_text(row, col_index, "status"),
                "updated_at": None,
            }
        return records
    finally:
        workbook.close()


def ensure_fresh() -> None:
    """Reload the workbook if its mtime has changed since the last load."""
    mtime = Path(XLSX_PATH).stat().st_mtime
    with _lock:
        if _cache["mtime"] != mtime:
            _cache["records"] = _load_from_disk()
            _cache["mtime"] = mtime


def get_project(local_id: str) -> dict | None:
    ensure_fresh()
    with _lock:
        return _cache["records"].get(local_id)


def all_local_ids() -> list[str]:
    ensure_fresh()
    with _lock:
        return list(_cache["records"].keys())
