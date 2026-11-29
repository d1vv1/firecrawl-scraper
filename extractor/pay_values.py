"""Every pay value of the pay_roles runs, checked, in one review workbook (no AI).

    python -m extractor.pay_values --pay-run combined_fy2025 [--pay-run ...] [--year 2025]
        [--out output/cdp/pay_values_<date>.xlsx]

The step before the CDP workbook (extractor.cdp_excel runs it too and leaves out what it flags).
It brings in the checks that were run by hand on the 28 Nov 2026 runs
(Field_Validation/pay_roles_runs: build_values_workbook, check_values, value_statistics,
push_file_checks):

  Value check   the value against its printed figure (x1,000 or /1,000: a scale error; another
                figure: a sum), negative, under 100 after scaling, an individual over the size
                limits, an executive base under 10,000, a total below one of its parts;
  Outlier       outside the Tukey fences (1.5 x IQR; "extreme" at 3 x IQR) on log10 of the value
                within its field, role and currency (individual lines of the --year, groups of
                8+ values);
  Review flags  plausibility against the same line: STI paid over 8x base, LTI vested over 20x
                base, benefits or pension over 2x base, a target or maximum over 500%, a total
                below the sum of its parts, a currency unusual for the country.

A Value check or an Outlier keeps the value out of the CDP workbook (extractor.cdp_excel: an
optional field is emptied, a flagged base salary holds the line). Review flags are for a person:
they say where to look, not that the value is wrong.

Sheets: Summary, All values (one row per value with the three columns), Value checks,
Outliers, Review first (values with a review flag), Statistics, Zero values, Notes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .config import OUTPUT_DIR
from .pay_roles_output import currency_code, fiscal_year_int

REGION_OF = {**{c: "Nordics" for c in ("SE", "NO", "DK", "FI", "IS")},
             **{c: "Southern Europe" for c in ("IT", "ES", "GR", "PT")},
             **{c: "DACH" for c in ("DE", "AT", "CH", "LI")},
             **{c: "Benelux" for c in ("BE", "NL", "LU")}, **{c: "UK" for c in ("GB", "IE")}}
REQUIRED = {"ceo", "cfo", "exco_member", "executive_management_group", "board_chair",
            "non_executive_director", "board_group", "supervisory_board_member", "former_ceo",
            "deputy_ceo", "executive_chair", "former_executive", "board_vice_chair",
            "employee_representative", "former_board_member", "statutory_auditor"}
BOARD_CODES = {"board_chair", "board_vice_chair", "board_member", "board_aggregate",
               "employee_representative", "statutory_auditor", "deputy_board_member"}
FIELDS = ["base_salary", "committee_fees", "meeting_fees", "benefits", "pension",
          "pension_allowance", "sti_paid", "sti_deferred", "sti_target", "sti_max",
          "lti_vested", "lti_granted", "lti_target", "lti_max", "other_pay", "total"]
LABEL = {"base_salary": "Base salary / board fee", "committee_fees": "Committee fees",
         "meeting_fees": "Meeting fees", "benefits": "Benefits", "pension": "Pension",
         "pension_allowance": "Pension allowance", "sti_paid": "STI paid",
         "sti_deferred": "STI deferred", "sti_target": "STI target", "sti_max": "STI max",
         "lti_vested": "LTI vested", "lti_granted": "LTI granted", "lti_target": "LTI target",
         "lti_max": "LTI max", "other_pay": "Other pay", "total": "Total remuneration"}
FIELD_OF = {v: k for k, v in LABEL.items()}
SCALE = {"thousands": 1_000, "millions": 1_000_000, "units": 1}
# size limits for one person, full local units (check_values.py)
UPPER = {"Base salary / board fee": {"executive": 6e6, "board": 2e6}, "Committee fees": 5e5,
         "Meeting fees": 3e5, "Benefits": 1e6, "Pension": 3e6, "Pension allowance": 1e6,
         "STI paid": 15e6, "STI deferred": 15e6, "LTI vested": 4e7, "LTI granted": 4e7,
         "Other pay": 15e6, "Total remuneration": 6e7}
EURO = {"DE", "AT", "BE", "NL", "LU", "IT", "ES", "GR", "PT", "FI", "IE", "FR"}
KR = {"SE": "SEK", "NO": "NOK", "DK": "DKK", "IS": "ISK"}

HEAD = ["Company", "Region", "Country", "Fiscal year", "FY end", "Name of person", "Role (as printed)",
        "Role", "Required role", "Group", "Disclosure", "Period", "Field", "Value (as printed)",
        "Printed", "Unit as printed", "Unit", "Currency", "Value in full units", "Basis",
        "Page", "Quote", "Quote check", "Table check", "Value check", "Outlier", "Range band", "Range compared with",
        "Range percentile", "Range x median", "Review flags",
        "Source report", "Source run", "Source file", "Mapping", "company_id", "pay_line_id"]


# ------------------------------------------------------------------ the values
def load_docs(runs: list[Path]) -> dict[str, dict]:
    """company_id -> the company's result, a later run winning; status ok only."""
    docs: dict[str, dict] = {}
    for run in runs:
        for p in sorted((run / "companies").glob("*.json")):
            if p.name.endswith(".error.json"):
                continue
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("status") == "ok":
                docs[d["company_id"]] = d
    return docs


def currency(printed: str | None, country: str) -> str:
    c = currency_code(printed) if printed else ""
    if c == "KR":
        return KR.get(country, c)
    if c in ("", "?") and country in EURO:
        return "EUR"
    return c


def values(docs: dict[str, dict]) -> pd.DataFrame:
    """One row per pay value (build_values_workbook.py)."""
    rows = []
    for d in docs.values():
        cc = d.get("country", "")
        fy_end = fiscal_year_int(str(d.get("fiscal_year") or ""), str(d.get("period_end") or ""))
        pages = d.get("chunk_pages") or {}
        for it in d.get("lines", []):
            m, line = it["mapping"], it["line"]
            if m.get("excluded"):
                continue
            qc, tc = it.get("quote_check") or {}, it.get("table_check") or {}
            rd = m.get("role_detail") or ""
            for f in FIELDS:
                c = line.get(f)
                if not isinstance(c, dict) or c.get("value") is None:
                    continue
                v = c["value"]
                unit = c.get("unit") or ""
                basis = c.get("basis") or c.get("form") or ""
                full = v * SCALE[unit] if unit in SCALE and isinstance(v, (int, float)) and \
                    basis in ("", "amount") else None
                rows.append({
                    "Company": d.get("company_name", ""), "Region": REGION_OF.get(cc, ""), "Country": cc,
                    "Fiscal year": d.get("fiscal_year", ""), "FY end": fy_end,
                    "Name of person": line.get("person_name") or "", "Role (as printed)": line.get("printed_title") or "",
                    "Role": rd, "Required role": "Yes" if rd in REQUIRED or set(m.get("also_role_details", [])) & REQUIRED else "No",
                    "Group": "board" if m.get("role_code") in BOARD_CODES else "executive",
                    "Disclosure": line.get("role_disclosure") or "", "Period": line.get("period_coverage") or "",
                    "Field": LABEL[f], "Value (as printed)": v, "Printed": c.get("printed") or "",
                    "Unit as printed": c.get("unit_printed") or "", "Unit": unit,
                    "Currency": currency(c.get("currency_printed") or line.get("pay_currency"), cc) or None,
                    "Value in full units": full, "Basis": basis or None,
                    "Page": ",".join(str(x) for x in (it.get("chunk_pages") or pages).get(str(c.get("chunk_id")), [])[:2]),
                    "Quote": (c.get("quote") or "")[:500], "Quote check": qc.get(f, ""), "Table check": tc.get(f, ""),
                    "Source report": "Annual report" if it.get("source_report") == "annual" else "Remuneration report",
                    "Source run": it.get("source_run", ""), "Source file": Path(it.get("source_path") or d.get("source_file") or "").name,
                    "Mapping": m.get("mapping_source", ""), "company_id": d["company_id"], "pay_line_id": it["pay_line_id"]})
    df = pd.DataFrame(rows, columns=[h for h in HEAD if h not in ("Value check", "Outlier", "Review flags")])
    df["Value check"], df["Outlier"], df["Review flags"] = "", "", ""
    df["Range band"], df["Range compared with"], df["Range percentile"], df["Range x median"] = "", "", None, None
    return df[HEAD]


# ------------------------------------------------------------------ checks
def printed_number(s) -> float | None:
    """'1,250' / '1.250' / '1 250,5' / "1'250" -> a number (check_values.num)."""
    s = re.sub(r"[^\d.,-]", "", str(s))
    neg = s.startswith("-")
    s = s.strip("-")
    if not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    elif "." in s and re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def value_checks(d: pd.DataFrame) -> pd.Series:
    """The check_values.py issues, one per value ('' when none)."""
    issue = pd.Series("", index=d.index, dtype=object)
    pn = d["Printed"].map(printed_number)
    v = pd.to_numeric(d["Value (as printed)"], errors="coerce")
    ok = pn.notna() & (pn != 0) & v.notna() & d["Basis"].isna()
    ratio = (v / pn).where(ok)
    issue[ratio >= 500] = "value is printed x1000+ (pre-scaled)"
    issue[(ratio <= 0.002) & (ratio > 0)] = "value is printed /1000 or less"
    issue[(issue == "") & ((ratio - 1).abs() > 0.02) & ratio.notna()] = "value differs from printed (sum or other)"
    full = pd.to_numeric(d["Value in full units"], errors="coerce")
    indiv = d["Disclosure"] == "individual"
    m = (issue == "") & full.notna()
    issue[m & (full < 0)] = "negative"
    m = (issue == "") & full.notna()
    issue[m & (full > 0) & (full < 100) & (d["Unit"] != "units")] = "under 100 after scaling"
    m = (issue == "") & full.notna()
    for f, lim in UPPER.items():
        limit = d["Group"].map(lim) if isinstance(lim, dict) else lim
        issue[m & indiv & (d["Field"] == f) & (full > limit)] = "individual over size limit"
    base = d["Field"] == "Base salary / board fee"
    # a zero is a real value (no salary this year), not a small one (push_file_checks: "not zero")
    issue[m & (d["Group"] == "executive") & indiv & base & (full > 0) & (full < 10_000)] = "executive base under 10,000"
    key = d["pay_line_id"]
    tot = full[d["Field"] == "Total remuneration"].groupby(key).max()
    parts = d["Field"].isin(["Base salary / board fee", "Committee fees", "Meeting fees", "Benefits", "Pension", "STI paid"])
    big = full[parts].groupby(key).max()
    chk = pd.concat([tot.rename("t"), big.rename("p")], axis=1).dropna()
    low = set(chk[chk.t < chk.p * 0.98].index)
    issue[(issue == "") & (d["Field"] == "Total remuneration") & key.isin(low)] = "total below one of its parts"
    return issue


def outliers(d: pd.DataFrame, year: int) -> tuple[pd.Series, pd.DataFrame, pd.DataFrame]:
    """value_statistics.py: the Outlier column, the statistics per field/role/currency, the zeros."""
    full = pd.to_numeric(d["Value in full units"], errors="coerce")
    pop = (d["FY end"] == year) & (d["Disclosure"] == "individual")
    zeros = d[pop & (full == 0)]
    s = d[pop & full.notna() & (full > 0) & d["Currency"].notna()].copy()
    s["v"] = full[s.index]
    s["lv"] = np.log10(s["v"])
    G = ["Field", "Role", "Currency"]
    g = s.groupby(G)
    q1, q3 = g["lv"].transform(lambda x: x.quantile(.25)), g["lv"].transform(lambda x: x.quantile(.75))
    iqr, n, med = q3 - q1, g["v"].transform("count"), g["v"].transform("median")
    test = (n >= 8) & (iqr > 0)
    out = pd.Series("", index=d.index, dtype=object)
    o1 = test & ((s["lv"] > q3 + 1.5 * iqr) | (s["lv"] < q1 - 1.5 * iqr))
    o3 = test & ((s["lv"] > q3 + 3 * iqr) | (s["lv"] < q1 - 3 * iqr))
    direction = np.where(s["v"] > med, "high", "low")
    xmed = (s["v"] / med).round(2)
    out[o1[o1].index] = [f"outlier ({dr}, {x}x median)" for dr, x in zip(direction[o1.values], xmed[o1])]
    out[o3[o3].index] = [f"extreme ({dr}, {x}x median)" for dr, x in zip(direction[o3.values], xmed[o3])]
    stats = g["v"].agg(Values="count", Min="min", Median="median", Mean="mean", Max="max").reset_index()
    stats["Companies"] = g["company_id"].nunique().values
    stats["P5"] = g["v"].quantile(.05).values
    stats["P95"] = g["v"].quantile(.95).values
    stats["Outliers"] = s[o1].groupby(G).size().reindex(pd.MultiIndex.from_frame(stats[G]), fill_value=0).values
    stats["Lower fence"] = (10 ** (g["lv"].quantile(.25) - 1.5 * (g["lv"].quantile(.75) - g["lv"].quantile(.25)))).values
    stats["Upper fence"] = (10 ** (g["lv"].quantile(.75) + 1.5 * (g["lv"].quantile(.75) - g["lv"].quantile(.25)))).values
    stats = stats[stats["Values"] >= 3].sort_values(["Field", "Values"], ascending=[True, False])
    return out, stats, zeros


def review_flags(d: pd.DataFrame) -> pd.Series:
    """push_file_checks.py's plausibility flags, against the same pay line."""
    full = pd.to_numeric(d["Value in full units"], errors="coerce")
    line = d.assign(_v=full).pivot_table(index="pay_line_id", columns="Field", values="_v", aggfunc="max")

    def col(f):
        return d["pay_line_id"].map(line[f]) if f in line else pd.Series(np.nan, index=d.index)

    base = col("Base salary / board fee")
    parts = d["pay_line_id"].map(line[[c for c in ["Base salary / board fee", "Benefits", "Pension", "STI paid"]
                                       if c in line]].sum(axis=1, min_count=1))
    pct = pd.to_numeric(d["Value (as printed)"], errors="coerce")
    cur, cc = d["Currency"].fillna(""), d["Country"]

    def unusual(c, k):
        if not c:
            return False
        if k in KR:
            return c not in {KR[k], "EUR", "USD"}
        if k == "CH":
            return c not in {"CHF", "EUR", "USD"}
        if k == "GB":
            return c not in {"GBP", "EUR", "USD"}
        return k in EURO and c not in {"EUR", "USD", "GBP", "CHF"}

    fl = pd.DataFrame({
        "total below the sum of its parts": (d["Field"] == "Total remuneration") & (full > 0) & (full < parts * 0.98),
        "STI paid over 8x base": (d["Field"] == "STI paid") & (base > 0) & (full > base * 8),
        "LTI vested over 20x base": (d["Field"] == "LTI vested") & (base > 0) & (full > base * 20),
        "benefits or pension over 2x base": d["Field"].isin(["Benefits", "Pension"]) & (base > 0) & (full > base * 2),
        "target or maximum over 500%": d["Field"].isin(["STI target", "STI max", "LTI target", "LTI max"])
        & (pct > 500) & d["Basis"].isin(["pct_of_base", "pct_of_target"]),
        "currency unusual for the country": pd.Series([unusual(c, k) for c, k in zip(cur, cc)], index=d.index),
    }).fillna(False)
    return fl.apply(lambda r: "; ".join(c for c in fl.columns if r[c]), axis=1)


RANGE_EXTREME = ("far below (extreme)", "far above (extreme)")
RANGE_PAST = ("below range", "above range")


def add_ranges(d: pd.DataFrame, reference, year: int) -> None:
    """The CDP range check (extractor.pay_ranges): each executive value against its role's range
    in the pay already pushed to CDP (country, else region, else all regions)."""
    b = reference.bands(d, year).rename(columns={"values_field": "Field", "Band": "Range band",
                                                 "Compared with": "Range compared with",
                                                 "Percentile": "Range percentile", "x median": "Range x median"})
    b = b.drop_duplicates(["pay_line_id", "Field"])
    keep = [c for c in d.columns if c not in ("Range band", "Range compared with", "Range percentile", "Range x median")]
    m = d[keep].merge(b, on=["pay_line_id", "Field"], how="left")
    for c in ("Range band", "Range compared with"):
        d[c] = m[c].fillna("").values
    for c in ("Range percentile", "Range x median"):
        d[c] = m[c].values


def check(docs: dict[str, dict], year: int = 2025, reference=None) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """All values with Value check, Outlier, Range band (with a reference: extractor.pay_ranges.
    Reference) and Review flags; the statistics; the zeros."""
    d = values(docs)
    if d.empty:
        return d, pd.DataFrame(), d
    d["Value check"] = value_checks(d)
    d["Outlier"], stats, zeros = outliers(d, year)
    if reference is not None:
        add_ranges(d, reference, year)
    flags = review_flags(d)
    past = d["Range band"].isin(RANGE_PAST) | (d["Range band"].isin(RANGE_EXTREME) & (d["Period"] != "full_year"))
    note = np.where(past, "outside the CDP range (" + d["Range band"] + ", " + d["Range compared with"] + ")", "")
    d["Review flags"] = ["; ".join(x for x in (f, n) if x) for f, n in zip(flags, note)]
    return d, stats, zeros


def blocking(d: pd.DataFrame) -> dict[tuple[str, str], str]:
    """(pay_line_id, field) -> why the value stays out of the CDP workbook: a Value check, an
    Outlier (as the push builder of 28 Nov 2026 left them out), or a full-year value far outside
    its role's range in the pay already in CDP (extreme band of the CDP range check)."""
    out = {}
    rb = d["Range band"] if "Range band" in d else pd.Series("", index=d.index)
    rc = d["Range compared with"] if "Range compared with" in d else pd.Series("", index=d.index)
    for pid, field, vc, ol, band, where, period in zip(d["pay_line_id"], d["Field"], d["Value check"], d["Outlier"],
                                                        rb, rc, d["Period"]):
        if vc:
            why = f"value check: {vc}"
        elif ol:
            why = f"outlier: {ol}"
        elif band in RANGE_EXTREME and period == "full_year":
            why = f"CDP range: {band} vs {where}"
        else:
            continue
        out[(pid, FIELD_OF.get(field, field))] = why
    return out


# ------------------------------------------------------------------ the workbook
NOTES = [
    "One row per pay value of the pay_roles runs given (a later run wins for a company): status ok, lines not excluded.",
    "Value (as printed) is the figure in the unit of its table (Unit as printed); Value in full units = x1,000 "
    "(thousands) or x1,000,000 (millions), no currency conversion. Targets and maxima with a basis have none.",
    "Quote check: exact / close / missing. Table check: Camelot's table against the AI (table_differs, "
    "multi_column: they disagree).",
    "Value check: the value against its printed figure, and its size (check_values.py). Outlier: outside 1.5 x IQR "
    "(extreme: 3 x IQR) on log10 within field, role and currency; individual lines of the year, groups of 8+.",
    "A Value check or Outlier keeps the value out of the CDP workbook (extractor.cdp_excel); a flagged base salary "
    "holds the whole line. Review flags only say where to look.",
    "An outlier is a candidate to check, not an error: very large companies and unit mistakes both show up.",
    "Range band (with --reference): the value against its role's range in the pay already pushed to CDP "
    "(extractor.pay_ranges; country, else region, else all regions; money in USD). A full-year value in an extreme "
    "band (past 3 x IQR) is kept out of the CDP workbook like an outlier; below/above range, and extreme part-year "
    "values, are review flags. Board roles have no range.",
    "Zeros are real values (nil pay this year): not in the statistics, listed in Zero values.",
]


def write(path: Path, d: pd.DataFrame, stats: pd.DataFrame, zeros: pd.DataFrame) -> None:
    flagged = d[d["Value check"] != ""]
    outl = d[d["Outlier"] != ""]
    review = d[d["Review flags"] != ""]
    summ = pd.DataFrame([
        ["Pay values", len(d)], ["Companies", d["company_id"].nunique()],
        ["Value checks (kept out of the CDP workbook)", len(flagged)],
        ["Outliers (kept out of the CDP workbook)", int((d["Outlier"] != "").sum())],
        ["  of which extreme", int(d["Outlier"].str.startswith("extreme").sum())],
        ["Outside the CDP range, extreme, full year (kept out)",
         int((d["Range band"].isin(RANGE_EXTREME) & (d["Period"] == "full_year")).sum())],
         ["Outside the CDP range, not extreme (review)", int(d["Range band"].isin(RANGE_PAST).sum())],
        ["Review flags (look first)", len(review)], ["Zeros", len(zeros)]], columns=["Item", "Count"])
    rng = d[d["Range band"].isin(RANGE_EXTREME + RANGE_PAST)]
    by_issue = flagged.groupby("Value check").size().rename("Values").reset_index()
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path) as w:
        summ.to_excel(w, sheet_name="Summary", index=False)
        by_issue.to_excel(w, sheet_name="Summary", index=False, startrow=len(summ) + 2)
        d.to_excel(w, sheet_name="All values", index=False)
        flagged.to_excel(w, sheet_name="Value checks", index=False)
        outl.to_excel(w, sheet_name="Outliers", index=False)
        rng.to_excel(w, sheet_name="Outside CDP range", index=False)
        review.to_excel(w, sheet_name="Review first", index=False)
        stats.to_excel(w, sheet_name="Statistics", index=False)
        zeros.to_excel(w, sheet_name="Zero values", index=False)
        pd.DataFrame({"Notes": NOTES}).to_excel(w, sheet_name="Notes", index=False)
        for ws in w.book.worksheets:
            for i, c in enumerate(ws[1], 1):
                c.fill, c.font = PatternFill("solid", fgColor="1F3864"), Font(bold=True, color="FFFFFF")
                wide = {"Company": 32, "Quote": 60, "Role (as printed)": 30, "Review flags": 36, "Value check": 30,
                        "Outlier": 26, "Item": 44, "Notes": 140}
                ws.column_dimensions[get_column_letter(i)].width = wide.get(c.value, 15)
            if ws.title not in ("Summary", "Notes"):
                ws.freeze_panes = "B2"
                ws.auto_filter.ref = ws.dimensions
            for row in ws.iter_rows(min_row=2):
                for c in row:
                    if isinstance(c.value, str) and c.value[:1] in "=+-@":
                        c.data_type = "s"          # text, not a formula
                    elif isinstance(c.value, float):
                        c.number_format = "#,##0.##"


def run_dirs(ids: list[str]) -> list[Path]:
    return [Path(r) if Path(r).is_dir() else OUTPUT_DIR / "pay_roles" / r for r in ids]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Every pay value of the pay_roles runs, checked, in one review workbook.")
    p.add_argument("--pay-run", action="append", default=[], metavar="RUN_ID",
                   help="a pay_roles run id or folder (repeatable; a later run wins for a company)")
    p.add_argument("--year", type=int, default=2025, help="the fiscal year (ending in it) for the outlier test")
    p.add_argument("--reference", type=Path, action="append", default=[],
                   help="a CDP_data workbook already pushed: check each value against its role's range (repeatable)")
    p.add_argument("--fx", type=Path, help="CSV year,currency_code,rate_to_usd (needed with --reference)")
    p.add_argument("--out", type=Path, default=OUTPUT_DIR / "cdp" / f"pay_values_{dt.date.today():%Y%m%d}.xlsx")
    a = p.parse_args(argv)
    if not a.pay_run:
        p.error("give at least one --pay-run")
    if a.reference and not a.fx:
        p.error("--reference needs --fx")
    runs = run_dirs(a.pay_run)
    missing = [str(r) for r in runs if not (r / "companies").is_dir()]
    if missing:
        p.error(f"not a pay_roles run: {', '.join(missing)}")
    reference = None
    if a.reference:
        from .pay_ranges import Reference
        reference = Reference(a.reference, a.fx)
    d, stats, zeros = check(load_docs(runs), a.year, reference)
    write(a.out, d, stats, zeros)
    print(f"{len(d)} values, {d['company_id'].nunique()} companies; value checks {(d['Value check'] != '').sum()}, "
          f"outliers {(d['Outlier'] != '').sum()}, review flags {(d['Review flags'] != '').sum()}")
    print(d.loc[d["Value check"] != "", "Value check"].value_counts().to_string())
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
