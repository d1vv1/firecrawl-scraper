"""Pay ranges per role from the data already sent to CDP, and where the new runs' values fall
in them (no AI).

    python -m extractor.pay_ranges --reference <CDP_data.xlsx> [--reference ...]
        --pay-run <run_id> [--pay-run ...] --fx <fx_rates.csv> [--min-group 8]
        [--out output/cdp/pay_ranges_<date>.xlsx]

Reference: the Pay sheet of the CDP workbooks given (the pushes already made). Each line's role
is mapped from its printed title with ref_roles.xlsx, as the pay runs map theirs (CDP's own
role_title_generic is often empty or generic: 'Vorstandsvorsitzender' is a CEO here, an
'Executive Committee Member' there). Individual lines only (no group lines).

  money fields  base salary, STI paid, LTI vested, LTI granted, benefits, pension: in full units
                (the row's units applied), then in USD with the FX table (rate_to_usd of the
                reporting year, else of the latest year in the table);
  targets       STI/LTI target and maximum as a percent of base salary (an amount basis is
                divided by the base salary; a percent of target is turned into percent of base).

Ranges, per role and field, for all regions, per region and per country: count, companies,
min, P5, Q1, median, Q3, P95, max, mean, and the fences (Tukey: 1.5 x IQR, "extreme" 3 x IQR;
on log10 for money, which is right-skewed; plain for percentages).

New runs: every individual pay value of the runs given (extractor.pay_values) is placed in the
most specific range with at least --min-group reference values (country, else region, else all
regions) and gets a band: far below / below range / low / within quartiles / high / above range /
far above, with its percentile in the reference and x median. Board roles have no reference
(the pushes hold executives only) and say so.

Sheets: Summary, By region, Ranges by role, Ranges by region, Ranges by country, New run values,
Beyond range, Notes.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import sys
from bisect import bisect_left, bisect_right
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import pay_values, ref_roles
from .cdp_excel import target_pct
from .config import OUTPUT_DIR

MONEY = {"comp_base_salary": "base_salary", "comp_sti_actual": "sti_paid", "comp_lti_actual": "lti_vested",
         "lti_grant_value": "lti_granted", "benefits_value_total": "benefits", "pension_contribution": "pension"}
PCT = {"comp_sti_target": "sti_target", "comp_sti_max": "sti_max", "comp_lti_target": "lti_target",
       "comp_lti_max": "lti_max"}
FIELD_LABEL = {"base_salary": "Base salary", "sti_paid": "STI paid", "lti_vested": "LTI vested",
               "lti_granted": "LTI granted", "benefits": "Benefits", "pension": "Pension",
               "sti_target": "STI target (% base)", "sti_max": "STI max (% base)",
               "lti_target": "LTI target (% base)", "lti_max": "LTI max (% base)"}
# pay_values' field labels -> the keys above
FROM_VALUES = {"Base salary / board fee": "base_salary", "STI paid": "sti_paid", "LTI vested": "lti_vested",
               "LTI granted": "lti_granted", "Benefits": "benefits", "Pension": "pension",
               "STI target": "sti_target", "STI max": "sti_max", "LTI target": "lti_target", "LTI max": "lti_max"}
SCALE = {"units": 1, "thousands": 1_000, "millions": 1_000_000}
BANDS = ["far below (extreme)", "below range", "low (under Q1)", "within quartiles", "high (over Q3)",
         "above range", "far above (extreme)"]


# ------------------------------------------------------------------ inputs
def load_fx(path: Path) -> dict[tuple[str, int], float]:
    with open(path, encoding="utf-8-sig") as f:
        return {(r["currency_code"].strip().upper(), int(r["year"])): float(r["rate_to_usd"])
                for r in csv.DictReader(f) if r.get("rate_to_usd")}


def usd(fx: dict, currency: str | None, year, amount) -> float | None:
    if amount is None or currency is None or (isinstance(amount, float) and np.isnan(amount)):
        return None
    cur = str(currency).strip().upper()
    if cur == "USD":
        return float(amount)
    years = sorted(y for c, y in fx if c == cur)
    if not years:
        return None
    y = int(year) if year and not pd.isna(year) and (cur, int(year)) in fx else years[-1]
    return float(amount) * fx[(cur, y)]


def num(v) -> float | None:
    try:
        f = float(v)
        return None if np.isnan(f) else f
    except (TypeError, ValueError):
        return None


def is_board(ref: ref_roles.RefRoles, role_detail: str | None) -> bool:
    """A board role in ref_roles.xlsx (role_group 'board'), the executive chair excepted: CDP takes
    executive chairs' pay. Board roles get no range (the pushes hold executive pay)."""
    code = (ref.details.get(role_detail or "") or {}).get("role_code") or role_detail or ""
    return code != "executive_chair" and (ref.roles.get(code) or {}).get("role_group") == "board"


def reference(paths: list[Path], fx: dict, ref: ref_roles.RefRoles) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row per reference value: role, field, country, region, value (USD or % of base);
    and the lines whose title no workbook title matches (or matches a board role)."""
    rows, unmapped = [], []
    for path in paths:
        pay = pd.read_excel(path, sheet_name="Pay")
        comp = pd.read_excel(path, sheet_name="Companies")
        country_of = dict(zip(comp["company_name"].astype(str), comp["country_code"]))
        for _, r in pay.iterrows():
            name = str(r.get("company_name") or "")
            if name.upper().startswith("EXAMPLE") or str(r.get("is_aggregated")).strip().lower() in ("true", "1"):
                continue
            cc = r.get("location_country")
            cc = (cc if isinstance(cc, str) and cc else country_of.get(name)) or ""
            cc = str(cc).upper()
            title = str(r.get("role_title_internal") or "")
            m = ref.match(title, cc or None)
            if m is None or is_board(ref, m.role_detail):
                unmapped.append({"company": name, "country": cc, "title": title,
                                 "why": "no workbook title in it" if m is None else f"board role ({m.role_detail})",
                                 "CDP role": r.get("role_title_generic"), "source": path.name})
                continue
            scale = SCALE.get(str(r.get("units") or "units").strip().lower(), 1)
            year = r.get("reporting_year")
            base_full = num(r.get("comp_base_salary"))
            base_full = base_full * scale if base_full is not None else None
            common = {"company": name, "country": cc, "region": pay_values.REGION_OF.get(cc, "Other"),
                      "role": m.role_detail, "role label": ref.details.get(m.role_detail, {}).get("label", m.role_detail),
                      "reporting_year": year, "source": path.name}
            for col, key in MONEY.items():
                v = num(r.get(col))
                if v is not None and v > 0:
                    u = usd(fx, r.get("currency_code"), year, v * scale)
                    if u is not None:
                        rows.append({**common, "field": key, "value": u})
            target = None
            for col, key in PCT.items():
                v = num(r.get(col))
                basis = str(r.get(col + "_basis") or "pct_of_base").strip().lower()
                if v is None or base_full is None or base_full <= 0:
                    continue
                pct = target_pct(Decimal(str(v)), basis, base=Decimal(str(base_full)), scale=Decimal(scale),
                                 target=target if key.endswith("max") else None)
                if key in ("sti_target", "lti_target"):
                    target = pct            # a maximum "% of target" uses its own plan's target
                if pct is not None and 0 < pct <= 1000:
                    rows.append({**common, "field": key, "value": float(pct)})
    return pd.DataFrame(rows), pd.DataFrame(unmapped)


# ------------------------------------------------------------------ ranges
def _stats(v: np.ndarray, money: bool) -> dict:
    v = np.sort(v)
    q = lambda p: float(np.quantile(v, p))  # noqa: E731
    out = {"Values": len(v), "Min": float(v[0]), "P5": q(.05), "Q1": q(.25), "Median": q(.5), "Q3": q(.75),
           "P95": q(.95), "Max": float(v[-1]), "Mean": float(v.mean())}
    if money:
        lv = np.log10(v)
        q1, q3 = np.quantile(lv, .25), np.quantile(lv, .75)
        iqr = q3 - q1
        out.update({"Lower fence": 10 ** (q1 - 1.5 * iqr), "Upper fence": 10 ** (q3 + 1.5 * iqr),
                    "Lower extreme": 10 ** (q1 - 3 * iqr), "Upper extreme": 10 ** (q3 + 3 * iqr)})
    else:
        iqr = out["Q3"] - out["Q1"]
        out.update({"Lower fence": max(out["Q1"] - 1.5 * iqr, 0), "Upper fence": out["Q3"] + 1.5 * iqr,
                    "Lower extreme": max(out["Q1"] - 3 * iqr, 0), "Upper extreme": out["Q3"] + 3 * iqr})
    return out


def ranges(refv: pd.DataFrame, level: str) -> tuple[pd.DataFrame, dict]:
    """Stats per role and field (and region or country); the sorted values per group, for
    percentiles."""
    keys = ["role", "role label", "field"] + ([level] if level != "all" else [])
    rows, arrays = [], {}
    for k, g in refv.groupby(keys, dropna=False):
        v = g["value"].to_numpy(dtype=float)
        if len(v) < 3:
            continue
        field = k[2]
        rec = dict(zip(keys, k))
        rec["Field"] = FIELD_LABEL[field]
        rec["Unit"] = "USD" if field in MONEY.values() else "% of base"
        rec["Companies"] = g["company"].nunique()
        rec.update(_stats(v, field in MONEY.values()))
        rows.append(rec)
        arrays[(level, k[0], field, k[3] if level != "all" else "")] = (np.sort(v), rec)
    cols = ["role label", "role", "Field", "Unit"] + ([level] if level != "all" else []) + \
        ["Values", "Companies", "Min", "P5", "Q1", "Median", "Q3", "P95", "Max", "Mean",
         "Lower fence", "Upper fence", "Lower extreme", "Upper extreme"]
    df = pd.DataFrame(rows)
    return (df[cols].sort_values(cols[:2] + ([level] if level != "all" else [])) if len(df) else df), arrays


# ------------------------------------------------------------------ the new runs
def new_values(runs: list[Path], fx: dict, year: int, ref: ref_roles.RefRoles) -> pd.DataFrame:
    """The runs' individual pay values in the reference's terms (USD, % of base); board roles
    marked by ref_roles.xlsx's role group (is_board)."""
    return new_values_from(pay_values.values(pay_values.load_docs(runs)), fx, year, ref)


def new_values_from(d: pd.DataFrame, fx: dict, year: int, ref: ref_roles.RefRoles) -> pd.DataFrame:
    """As new_values, from pay_values' table of values (its 'Field' label kept as 'values_field')."""
    d = d[(d["Disclosure"] == "individual") & d["Field"].isin(FROM_VALUES)].copy()
    d["field"] = d["Field"].map(FROM_VALUES)
    base = d[d["field"] == "base_salary"].set_index("pay_line_id")["Value in full units"].to_dict()
    out = []
    for _, r in d.iterrows():
        f = r["field"]
        if f in MONEY.values():
            v = usd(fx, r["Currency"], r["FY end"] or year, num(r["Value in full units"]))
        else:
            b = base.get(r["pay_line_id"])
            basis = r["Basis"] or "pct_of_base"
            raw = num(r["Value (as printed)"])
            if raw is None or basis not in ("pct_of_base", "amount") or (basis == "amount" and not b):
                continue
            scale = SCALE.get(r["Unit"] or "units", 1)
            v = raw if basis == "pct_of_base" else raw * scale / b * 100
        if v is None or v <= 0:
            continue
        out.append({"Company": r["Company"], "Country": r["Country"],
                    "Region": pay_values.REGION_OF.get(r["Country"], "Other"), "Person": r["Name of person"],
                    "Role (as printed)": r["Role (as printed)"], "role": r["Role"], "Group": "board" if is_board(ref, r["Role"]) else "executive",
                    "Period": r["Period"],
                    "field": f, "Field": FIELD_LABEL[f], "Value": v, "Currency": r["Currency"],
                    "Value (as printed)": r["Value (as printed)"], "Unit": r["Unit"], "Page": r["Page"],
                    "Quote": r["Quote"], "Source run": r["Source run"], "company_id": r["company_id"],
                    "pay_line_id": r["pay_line_id"], "values_field": r["Field"]})
    return pd.DataFrame(out)


def band(v: float, rec: dict) -> str:
    if v < rec["Lower extreme"]:
        return BANDS[0]
    if v < rec["Lower fence"]:
        return BANDS[1]
    if v < rec["Q1"]:
        return BANDS[2]
    if v <= rec["Q3"]:
        return BANDS[3]
    if v <= rec["Upper fence"]:
        return BANDS[4]
    if v <= rec["Upper extreme"]:
        return BANDS[5]
    return BANDS[6]


def place(new: pd.DataFrame, arrays: dict, min_group: int) -> pd.DataFrame:
    """Each new value against the most specific range with min_group values."""
    cols = {k: [] for k in ("Compared with", "Reference values", "Band", "Percentile", "x median",
                            "Ref Q1", "Ref median", "Ref Q3", "Ref lower fence", "Ref upper fence")}
    for _, r in new.iterrows():
        hit = None
        for level, where in ((("country", r["Country"]), ("region", r["Region"]), ("all", "")) if r["Group"] != "board" else ()):
            a = arrays.get((level, r["role"], r["field"], where))
            if a is not None and len(a[0]) >= min_group:
                hit = (level, where, a)
                break
        if hit is None:
            for k in cols:
                cols[k].append(None)
            cols["Band"][-1] = "no reference (board role)" if r["Group"] == "board" else "no reference (too few values)"
            continue
        level, where, (v, rec) = hit
        x = r["Value"]
        pct = (bisect_left(v, x) + bisect_right(v, x)) / 2 / len(v) * 100
        cols["Compared with"].append(f"{where or 'all regions'}" if level != "all" else "all regions")
        cols["Reference values"].append(len(v))
        cols["Band"].append(band(x, rec))
        cols["Percentile"].append(round(pct, 1))
        cols["x median"].append(round(x / rec["Median"], 2) if rec["Median"] else None)
        cols["Ref Q1"].append(rec["Q1"])
        cols["Ref median"].append(rec["Median"])
        cols["Ref Q3"].append(rec["Q3"])
        cols["Ref lower fence"].append(rec["Lower fence"])
        cols["Ref upper fence"].append(rec["Upper fence"])
    for k, v in cols.items():
        new[k] = v
    return new


class Reference:
    """The ranges from the pushed CDP workbooks, ready to place values in (pay_values uses it)."""

    def __init__(self, references: list[Path], fx_csv: Path, min_group: int = 8):
        self.fx = load_fx(fx_csv)
        self.ref = ref_roles.load()
        self.min_group = min_group
        self.values, self.unmapped = reference(references, self.fx, self.ref)
        self.tables, self.arrays = {}, {}
        for level in ("all", "region", "country"):
            self.tables[level], a = ranges(self.values, level)
            self.arrays.update(a)

    def bands(self, d: pd.DataFrame, year: int = 2025) -> pd.DataFrame:
        """Band, Compared with, Percentile and x median per (pay_line_id, values_field) of
        pay_values' table."""
        new = new_values_from(d, self.fx, year, self.ref)
        if not len(new):
            return pd.DataFrame(columns=["pay_line_id", "values_field", "Band", "Compared with", "Percentile", "x median"])
        new = place(new, self.arrays, self.min_group)
        return new[["pay_line_id", "values_field", "Band", "Compared with", "Percentile", "x median"]]


# ------------------------------------------------------------------ the workbook
NOTES = [
    "Reference: the Pay sheets of the CDP workbooks given (pushes already made), individual lines only.",
    "Roles: each line's printed title mapped with ref_roles.xlsx, the same mapper the pay runs use. Lines whose title "
    "no workbook title matches are not in the ranges (sheet Unmapped titles).",
    "Money in USD: full units (the row's units applied) x rate_to_usd of the reporting year (else the latest year). "
    "Targets and maxima in percent of base salary.",
    "Fences (Tukey): 1.5 x IQR, extreme 3 x IQR; on log10 for money (pay is right-skewed), plain for percentages.",
    "A new value is compared with its country's range when that has enough values (--min-group), else its region's, "
    "else all regions'. 'Compared with' says which.",
    "Bands: within quartiles = Q1 to Q3; low/high = between a quartile and its fence; below/above range = past a fence; "
    "far below/above = past the extreme fence. Past a fence is a reason to check the value, not proof it is wrong.",
    "Board roles (ref_roles.xlsx role group 'board', the executive chair excepted) get no range, in the reference or "
    "the new runs: CDP holds executive pay. Pushed lines with a board title are listed under Unmapped titles.",
    "Period: a person who joined or left in the year (joined_in_year, left_in_year) is paid for part of it, so a "
    "value under the range is expected there; check full_year values first.",
]


def write(path: Path, refv: pd.DataFrame, by_all: pd.DataFrame, by_region: pd.DataFrame, by_country: pd.DataFrame,
          new: pd.DataFrame, unmapped: pd.DataFrame) -> None:
    beyond = new[new["Band"].isin(BANDS[:2] + BANDS[5:])] if len(new) else new
    summ = pd.DataFrame([["Reference values", len(refv)], ["Reference companies", refv["company"].nunique() if len(refv) else 0],
                         ["Reference lines with an unmapped title", len(unmapped)],
                         ["New values placed", int(new["Band"].isin(BANDS).sum()) if len(new) else 0],
                         ["New values with no reference", int((~new["Band"].isin(BANDS)).sum()) if len(new) else 0],
                         ["New values past a fence (Beyond range sheet)", len(beyond)]], columns=["Item", "Count"])
    bands = (new["Band"].value_counts().reindex(BANDS + ["no reference (too few values)", "no reference (board role)"])
             .dropna().astype(int).rename("Values").reset_index().rename(columns={"index": "Band"})) if len(new) else pd.DataFrame()
    by_reg = (pd.crosstab([new["Region"], new["Field"]], new["Band"]).reindex(columns=[b for b in BANDS if b in set(new["Band"])])
              .reset_index()) if len(new) else pd.DataFrame()
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path) as w:
        summ.to_excel(w, sheet_name="Summary", index=False)
        if len(bands):
            bands.to_excel(w, sheet_name="Summary", index=False, startrow=len(summ) + 2)
        by_reg.to_excel(w, sheet_name="By region", index=False)
        by_all.to_excel(w, sheet_name="Ranges by role", index=False)
        by_region.to_excel(w, sheet_name="Ranges by region", index=False)
        by_country.to_excel(w, sheet_name="Ranges by country", index=False)
        new.drop(columns=["field", "role"], errors="ignore").to_excel(w, sheet_name="New run values", index=False)
        beyond.drop(columns=["field", "role"], errors="ignore").to_excel(w, sheet_name="Beyond range", index=False)
        unmapped.to_excel(w, sheet_name="Unmapped titles", index=False)
        pd.DataFrame({"Notes": NOTES}).to_excel(w, sheet_name="Notes", index=False)
        for ws in w.book.worksheets:
            for i, c in enumerate(ws[1], 1):
                c.fill, c.font = PatternFill("solid", fgColor="1F3864"), Font(bold=True, color="FFFFFF")
                wide = {"role label": 34, "Company": 30, "Quote": 50, "Role (as printed)": 30, "Band": 22, "Item": 44,
                        "Notes": 140, "Field": 20, "title": 40}
                ws.column_dimensions[get_column_letter(i)].width = wide.get(c.value, 13)
            if ws.title not in ("Summary", "Notes"):
                ws.freeze_panes = "B2"
                ws.auto_filter.ref = ws.dimensions
            for row in ws.iter_rows(min_row=2):
                for c in row:
                    if isinstance(c.value, str) and c.value[:1] in "=+-@":
                        c.data_type = "s"
                    elif isinstance(c.value, float):
                        c.number_format = "#,##0.##"


def build(references: list[Path], runs: list[Path], fx_csv: Path, out: Path, min_group: int = 8,
          year: int = 2025) -> dict:
    fx = load_fx(fx_csv)
    ref = ref_roles.load()
    refv, unmapped = reference(references, fx, ref)
    by_all, a1 = ranges(refv, "all")
    by_region, a2 = ranges(refv, "region")
    by_country, a3 = ranges(refv, "country")
    new = new_values(runs, fx, year, ref) if runs else pd.DataFrame()
    if len(new):
        new = place(new, {**a1, **a2, **a3}, min_group)
    write(out, refv, by_all, by_region, by_country, new, unmapped)
    return {"out": out, "reference": len(refv), "unmapped": len(unmapped), "ranges": (len(by_all), len(by_region), len(by_country)),
            "new": len(new), "bands": new["Band"].value_counts().to_dict() if len(new) else {}}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Pay ranges per role from the CDP pushes, and where new runs fall in them.")
    p.add_argument("--reference", type=Path, action="append", default=[], help="a CDP_data workbook already pushed (repeatable)")
    p.add_argument("--pay-run", action="append", default=[], metavar="RUN_ID", help="a pay_roles run to check (repeatable)")
    p.add_argument("--fx", type=Path, required=True, help="CSV year,currency_code,rate_to_usd")
    p.add_argument("--min-group", type=int, default=8, help="reference values a range needs to be used (default 8)")
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--out", type=Path, default=OUTPUT_DIR / "cdp" / f"pay_ranges_{dt.date.today():%Y%m%d}.xlsx")
    a = p.parse_args(argv)
    if not a.reference:
        p.error("give at least one --reference workbook")
    runs = pay_values.run_dirs(a.pay_run)
    missing = [str(r) for r in runs if not (r / "companies").is_dir()]
    if missing:
        p.error(f"not a pay_roles run: {', '.join(missing)}")
    s = build(a.reference, runs, a.fx, a.out, a.min_group, a.year)
    print(f"reference values {s['reference']} (unmapped titles {s['unmapped']}); ranges: {s['ranges'][0]} by role, "
          f"{s['ranges'][1]} by region, {s['ranges'][2]} by country")
    print(f"new values {s['new']}: {s['bands']}")
    print(f"wrote {s['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
