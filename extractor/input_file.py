"""A company list as rows of {column: text}, from a CSV (comma, semicolon or tab) or an Excel
workbook (.xlsx: the sheet named "Companies" if there is one, else the first sheet).

Column names keep their spelling; cells are text with the outer spaces removed ('' when empty).
Excel numbers that are whole come back without ".0" (an id typed as 123 reads "123").
"""
from __future__ import annotations

import csv
from pathlib import Path


def read_rows(path: Path) -> list[dict[str, str]]:
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        return _excel_rows(path)
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    if not lines:
        return []
    try:
        dialect = csv.Sniffer().sniff(lines[0], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items() if k is not None}
            for r in csv.DictReader(lines, dialect=dialect)]


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10]
    return str(v).strip()


def _excel_rows(path: Path) -> list[dict[str, str]]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb["Companies"] if "Companies" in wb.sheetnames else wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = [_cell(h) for h in next(it, ())]
        out = []
        for r in it:
            row = {h: _cell(v) for h, v in zip(head, r) if h}
            if any(row.values()):
                out.append(row)
        return out
    finally:
        wb.close()
