"""
Regenerates the demo projects.xlsx committed alongside this script.

Run with: python3 make_demo_xlsx.py
(requires openpyxl - see ../requirements.txt)

This is just here so the demo spreadsheet is reproducible and easy to
extend; it's not part of the running adaptor.
"""

from pathlib import Path

from openpyxl import Workbook

OUTPUT_PATH = Path(__file__).parent / "projects.xlsx"

HEADER = ["local_id", "title", "description", "pi", "assignees", "status"]

ROWS = [
    [
        "XLSX-1001",
        "Spruce WGS - sample prep & QC",
        "Sample intake, extraction and QC tracking for the spruce WGS project.",
        "Karin Astrom",
        "Karin Astrom, Oskar Lindgren",
        "in_progress",
    ],
    [
        "XLSX-1002",
        "Pilot sequencing batch",
        None,  # deliberately blank, to exercise the merge fallback logic
        "Karin Astrom",
        "Karin Astrom",
        "completed",
    ],
]


def main() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "projects"
    sheet.append(HEADER)
    for row in ROWS:
        sheet.append(row)
    workbook.save(OUTPUT_PATH)
    print(f"wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
