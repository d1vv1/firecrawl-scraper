"""Review rows for companies a local report run could not process."""

from __future__ import annotations

import csv
import argparse
from pathlib import Path

import openpyxl

REVIEW_COLUMNS = ["company_id", "name", "country", "mode", "reason", "report_file"]


def write_csv(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=REVIEW_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def write_combined(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Not run review"
    ws.append(REVIEW_COLUMNS)
    seen = set()
    for row in rows:
        key = tuple(str(row.get(c, "") or "") for c in REVIEW_COLUMNS)
        if key in seen:
            continue
        seen.add(key)
        ws.append([row.get(c, "") for c in REVIEW_COLUMNS])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)
    return path


def from_status(company_id: str, name: str, country: str, mode: str,
                status: str, note: str = "", report_file: str = "") -> dict | None:
    """Map a runner's stable skip statuses to the shared review-file schema."""
    if status in ("no_report", "no_local_report"):
        reason = "no remuneration report" if mode == "pay" else "no annual report"
    elif status == "no_md":
        reason = note or f"no .md for {report_file}"
    else:
        return None
    return {"company_id": company_id, "name": name, "country": country, "mode": mode,
            "reason": reason, "report_file": report_file}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Combine local-run review CSVs into one workbook.")
    parser.add_argument("--combine", type=Path, default=Path("output"),
                        help="output folder (default: output)")
    args = parser.parse_args(argv)
    root = args.combine
    rows = []
    for source in root.rglob("not_run_review.csv"):
        with source.open(encoding="utf-8-sig", newline="") as fh:
            rows.extend(csv.DictReader(fh))
    rows = list({tuple(str(row.get(c, "") or "") for c in REVIEW_COLUMNS): row
                 for row in rows}.values())
    out = root / "not_run_review.xlsx"
    write_combined(out, rows)
    print(f"Combined review: {out} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
