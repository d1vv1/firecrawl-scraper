"""Spot-check sheet for the DELIVERED workbook (CDP_data_<date>.xlsx): what the client receives.

    python docs/handoff_divyanshu/tools/delivered_spot_check.py output/cdp/CDP_data_20261129.xlsx
        [--rows Companies=40,Financials=80,Ownership=80,Pay=120] [--seed 1] [--out sheet.xlsx]

One line per delivered value (not per row), so a reviewer marks each figure on its own.
Rows are drawn per sheet, country by country in turn so countries are mixed (as
extractor/spot_check.py does). For Pay, a third of the rows come from the companies with the
fewest pay lines, where errors are most likely. The same seed gives the same sample.

The reviewer opens `source` (it opens the document at the page), and fills `result`:
Correct / Wrong / Missing / Not in source, plus `expected` and `comment` for a wrong value.
Then run spot_check_rate.py on the filled sheet.
"""
import argparse
import random
from collections import defaultdict
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

FIELDS = {   # the delivered fields a reviewer can check against the source document
    "Companies": ["lei", "isin", "business_id", "website", "hq_city", "exchange_primary", "ticker"],
    "Financials": ["fiscal_year", "currency", "revenue_m", "total_assets_m", "employees"],
    "Ownership": ["controlling_owner", "owner_name", "voting_pct", "has_pe_stake"],
    "Pay": ["role_title_internal", "currency_code", "comp_base_salary", "comp_sti_actual",
            "comp_lti_actual", "lti_grant_value", "benefits_value_total", "pension_contribution",
            "comp_sti_target", "comp_sti_max", "comp_lti_target", "comp_lti_max", "aggregate_headcount"],
}
DEFAULT_ROWS = {"Companies": 40, "Financials": 80, "Ownership": 80, "Pay": 120}
RESULTS = ["Correct", "Wrong", "Missing", "Not in source"]


def country_of(sheets: dict[str, pd.DataFrame]) -> dict[str, str]:
    c = sheets["Companies"]
    return dict(zip(c["company_name"].astype(str), c["country_code"].astype(str)))


def draw(df: pd.DataFrame, n: int, countries: dict[str, str], rng: random.Random,
         weak_third: bool = False) -> pd.DataFrame:
    """n rows, country by country in turn; optionally a third from the thinnest companies."""
    df = df[df["source"].notna()].copy()
    df["_country"] = df.get("location_country", df["company_name"].astype(str).map(countries)).fillna("?")
    picked: list[int] = []
    if weak_third:
        size = df.groupby("company_name").size()
        thin = size[size <= size.quantile(0.25)].index.tolist()
        rng.shuffle(thin)
        for name in thin[: n // 3]:
            picked.append(rng.choice(df.index[df["company_name"] == name].tolist()))
    by_country = defaultdict(list)
    for i in df.index:
        if i not in picked:
            by_country[df.at[i, "_country"]].append(i)
    for v in by_country.values():
        rng.shuffle(v)
    order = sorted(by_country)
    while len(picked) < min(n, len(df)) and any(by_country.values()):
        for c in order:
            if by_country[c] and len(picked) < n:
                picked.append(by_country[c].pop())
    return df.loc[picked]


def lines(sheet: str, rows: pd.DataFrame) -> list[dict]:
    out = []
    for i, r in rows.iterrows():
        for f in FIELDS[sheet]:
            if f not in r or pd.isna(r[f]) or str(r[f]).strip() == "":
                continue
            out.append({"sheet": sheet, "row": int(i) + 2, "company": r["company_name"],
                        "country": r["_country"], "role": r.get("role_title_internal", ""),
                        "field": f, "value": r[f],
                        "unit": r.get("currency_code", r.get("currency", r.get("units", ""))),
                        "source": r["source"], "result": "", "expected": "", "comment": ""})
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workbook", type=Path)
    ap.add_argument("--rows", default="", help="Sheet=N,... (default " +
                    ",".join(f"{k}={v}" for k, v in DEFAULT_ROWS.items()) + ")")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    rows = dict(DEFAULT_ROWS)
    for part in filter(None, a.rows.split(",")):
        k, v = part.split("=")
        rows[k.strip()] = int(v)
    sheets = {s: pd.read_excel(a.workbook, s) for s in FIELDS}
    countries = country_of(sheets)
    rng = random.Random(a.seed)
    all_lines = []
    for s, n in rows.items():
        all_lines += lines(s, draw(sheets[s], n, countries, rng, weak_third=(s == "Pay")))
    out = a.out or a.workbook.with_name(a.workbook.stem + "_spot_check.xlsx")
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        pd.DataFrame({"How to review": [
            "One line per delivered value. Open `source`: a PDF opens at the page.",
            "Fill `result` with Correct, Wrong, Missing (the source states it but the line is empty or partial) "
            "or Not in source (the value cannot be found in the linked document).",
            "For Wrong: write the value the source states in `expected` and why in `comment`.",
            "Amounts are in full units of the currency shown (Financials: millions).",
            "Targets and maxima are % of base salary.",
            f"Sample: seed {a.seed}, rows per sheet {rows}. Then run spot_check_rate.py on this file.",
        ]}).to_excel(xw, sheet_name="Instructions", index=False)
        for s in FIELDS:
            pd.DataFrame([x for x in all_lines if x["sheet"] == s]).to_excel(xw, sheet_name=s, index=False)
    wb = load_workbook(out)
    for s in FIELDS:
        ws = wb[s]
        if ws.max_row < 2:
            continue
        head = [c.value for c in ws[1]]
        col = head.index("result") + 1
        dv = DataValidation(type="list", formula1='"' + ",".join(RESULTS) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        letter = ws.cell(1, col).column_letter
        dv.add(f"{letter}2:{letter}{ws.max_row}")
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="DDE6EE")
        src = head.index("source") + 1
        for r in range(2, ws.max_row + 1):
            cell = ws.cell(r, src)
            link = str(cell.value).split(" ")[0]
            if link.startswith("http"):
                cell.hyperlink = link
                cell.font = Font(color="0E7C7B", underline="single")
        ws.freeze_panes = "A2"
    wb.save(out)
    n = {s: sum(1 for x in all_lines if x["sheet"] == s) for s in FIELDS}
    print(f"{sum(n.values())} lines to check {n} -> {out}")


if __name__ == "__main__":
    main()
