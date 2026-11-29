"""Targeted company-data runs: only the fields CDP is missing and we have not extracted yet,
and a review after every run (the verification loop).

    python -m extractor.company_targets build  --pack "<pack folder>" [--plan ...] [--cdp-plan ...]
    python -m extractor.company_targets review --pack "<pack folder>" --run run1_api
    python -m extractor.company_targets status --pack "<pack folder>"

build (no AI, no network) writes into the pack folder:
  inputs/targets.csv        one row per company that needs company data: the CDP columns it
                            is missing, the fields we already have (with their source), the
                            fields to extract and why, and which run it is in
  inputs/run1_api.csv       datapoints input: companies whose missing fields all come from
                            APIs (GLEIF, FIRDS, OpenFIGI, registers): no report, no AI
  inputs/run2_report.csv    datapoints input: companies with a field only the annual report
                            gives (financials, ownership, website, sector): local report + AI
  inputs/push_only.csv      everything CDP misses is already extracted: no run, next push
  inputs/find_report.csv    report fields needed but no annual report on disk (run1 gets
                            their API fields)
  inputs/before.csv         the combined rows of these companies before any run (review diffs
                            against it)
  inputs/sources/           copies of the files build read (so a rebuild is reproducible)
  RUNBOOK.md                the commands, in order, and what each check means
  issues_log.csv            one row per issue found by a review (appended, never rewritten)
Each datapoints input has a `fields` column: the runner collects only those fields for that
company and replaces only them (datapoints.py, fields.py), so nothing already extracted is
asked again. company_id is the id the combined file already uses for the company (matched by
LEI, then name + country), so the run's rows merge into the same company.

review (after a run, no AI) reads the run's output CSV and its checks and writes
  reviews/<run>_review.xlsx  Summary (pass/fail per check), By field (asked / filled / checks),
                            Values (every new value with source, endpoint, method, confidence
                            and note: why the number is there), Issues, Hand check (a sample
                            to mark Y/N), Improvements (what to change before the next run)
and appends the issues to issues_log.csv. Running review again after marking the Hand check
sheet adds the hand-check accuracy to the summary. Merge a run into the combined file only
when its review passes (RUNBOOK.md).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import random
import re
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from . import fields as selection
from . import run_review

csv.field_size_limit(10**9)

ROOT = Path(__file__).resolve().parent.parent
COMBINED = ROOT / "output" / "fy2025_runs_datapoints.csv"
COMBINED_CHECKS = ROOT / "output" / "fy2025_runs_datapoints_checks.csv"
REQUIRED = ROOT.parent / "fy2025_pipeline_required.csv"
DEFAULT_PLAN = Path(r"C:\Users\EluriKrishnaSaiRahul\Desktop\DataaaaaaAlll\outputs\fy2025_fill_rate"
                    r"\Remaining_687_run_plan.xlsx")

# CDP column -> the data points that fill it (06_fields_list.xlsx, CDP handoff pack 28 Nov).
CDP_TO_FIELDS = {
    "company_name": ["legal_name"], "lei": ["lei"], "isin": ["isin"], "business_id": ["business_id"],
    "ticker": ["ticker"], "exchange_primary": ["exchange"], "company_type": ["listing_status"],
    "country_code": ["country_code"], "hq_city": ["head_office_city"], "website": ["website"],
    "sector": ["sector_code"],
    "fiscal_year": ["fiscal_year", "fiscal_year_end"], "currency": ["reporting_currency"],
    "revenue_m": ["revenue"], "total_assets_m": ["total_assets"], "employees": ["headcount"],
    "controlling_owner": ["controlling_owner"], "owner_name": ["controlling_owner_name"],
    "voting_pct": ["largest_holders"], "has_pe_stake": ["pe_stake_5pct"],
}
SHEET_COLUMNS = {
    "Companies": ["company_name", "lei", "isin", "business_id", "ticker", "exchange_primary",
                  "company_type", "country_code", "hq_city", "website", "sector"],
    "Financials": ["fiscal_year", "currency", "revenue_m", "total_assets_m", "employees"],
    "Ownership": ["controlling_owner", "owner_name", "voting_pct", "has_pe_stake"],
}
# What the plan's "missing" texts mean (03_company_data_plan.xlsx).
WHOLE = {"no companies row": "Companies", "whole financials row": "Financials",
         "whole ownership row": "Ownership"}
ALIASES = {"controlling_owner is unknown": ["controlling_owner", "owner_name", "voting_pct"]}
FINANCIAL = {"revenue", "total_assets", "headcount", "fiscal_year", "fiscal_year_end",
             "reporting_currency"}
FY_MIN = 2025                       # a financial figure must be for FY2025 or later
INPUT_COLUMNS = ["company_id", "company_name", "country", "isin", "lei", "business_id",
                 "run_required", "fields"]
# Pass bars of a review (agree or change them before the first run; RUNBOOK.md).
BARS = {"companies_ran": 1.00, "api_fill": 0.85, "report_fill": 0.60, "hard_fails": 0.02,
        "unasked_changed": 0, "hand_check": 0.95}


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(ag|sa|s a|nv|plc|se|asa|ab|oyj|spa|s p a|ltd|limited|group|holding|holdings|"
               r"a s|as|inc|kgaa|gmbh|co|o n|na|st|vz|pref)\b", " ", re.sub(r"[^a-z0-9]+", " ", s))
    return " ".join(s.split())


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def sheet(path: Path, name: str) -> list[dict]:
    import openpyxl
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)[name]
    rows = list(ws.iter_rows(values_only=True))
    return [dict(zip(rows[0], r)) for r in rows[1:]]


def has_value(row: dict) -> bool:
    v = str(row.get("value") or "").strip()
    return bool(v) and not str(row.get("note") or "").startswith(selection.NOT_COLLECTED)


def fy_ok(row: dict) -> bool:
    """A financial figure is for FY2025 or later (or its period is unknown)."""
    if row["data_point"] not in FINANCIAL:
        return True
    years = re.findall(r"(20\d{2})", row.get("period_end") or "")
    if row["data_point"] == "fiscal_year":
        years = re.findall(r"(20\d{2})", str(row.get("value") or "")) or years
    return not years or int(years[-1]) >= FY_MIN


def missing_markdown_reviews(targets: list[dict], report_index) -> list[dict]:
    """Review run2 targets whose exact indexed annual report has no markdown."""
    from . import report_library
    rows = []
    for target in targets:
        found, _ = report_library.local_reports(report_index, target["company_name"],
                                                target["country"], target["lei"])
        report = found.get("Annual")
        if report and report_index.markdown(report) is None:
            rows.append({"company_id": target["company_id"], "name": target["company_name"],
                         "country": target["country"], "mode": "company",
                         "reason": f"no .md for {report.file_name}", "report_file": report.file_name})
    return rows


# --- build -----------------------------------------------------------------------------------

def missing_columns(plan_row: dict) -> tuple[list[str], list[str]]:
    """The CDP columns a company is missing, and the plan's words for them."""
    cols, said = [], []
    for k in ("missing company fields", "missing financials", "missing ownership"):
        for part in (x.strip() for x in str(plan_row.get(k) or "").split(",")):
            if not part:
                continue
            said.append(part)
            low = part.lower()
            if low in WHOLE:
                cols += SHEET_COLUMNS[WHOLE[low]]
            elif low in ALIASES:
                cols += ALIASES[low]
            elif part in CDP_TO_FIELDS:
                cols.append(part)
    seen = []
    for c in cols:
        if c not in seen:
            seen.append(c)
    return seen, said


def build(args: argparse.Namespace) -> int:
    pack = Path(args.pack)
    (pack / "inputs" / "sources").mkdir(parents=True, exist_ok=True)
    for name in ("runs", "reviews"):
        (pack / name).mkdir(exist_ok=True)
    sources = {"plan": Path(args.plan), "cdp_plan": Path(args.cdp_plan), "required": Path(args.required),
               "combined": Path(args.combined), "combined_checks": Path(args.checks)}
    for k, p in sources.items():
        if not p.is_file():
            print(f"ERROR: {k} not found: {p}", file=sys.stderr)
            return 1
    for k in ("plan", "cdp_plan", "required"):          # small inputs: copy for reproducibility
        dst = pack / "inputs" / "sources" / sources[k].name
        if not (dst.exists() and dst.resolve() == sources[k].resolve()):
            shutil.copy2(sources[k], dst)

    plan = [r for r in sheet(sources["plan"], "Companies")
            if (r.get("company_group") or "")[:2] in ("C1", "C2", "C3")]
    cdp = {r["company_id"]: r for r in sheet(sources["cdp_plan"], "Companies to run") if r.get("company_id")}
    req = {r["company_id"]: r for r in read_csv(sources["required"]) if r.get("company_id")}

    # the combined file: rows per company id, and its company ids by LEI and by name+country
    rows_by = defaultdict(list)
    by_lei, by_name, lei_of = {}, {}, {}
    for r in read_csv(sources["combined"]):
        if r.get("grain") != "company":
            continue
        rows_by[r["company_id"]].append(r)
        if r.get("lei"):
            by_lei.setdefault(r["lei"].strip().upper(), r["company_id"])
            lei_of.setdefault(r["company_id"], r["lei"].strip().upper())
        if r["data_point"] == "lei" and str(r.get("value") or "").strip():
            lei_of[r["company_id"]] = str(r["value"]).strip().upper()
        by_name.setdefault((norm(r["company_name"]), (r.get("country") or "").upper()), r["company_id"])
    fails = defaultdict(set)                               # (company, data_point) with a failed check
    for r in read_csv(sources["combined_checks"]):
        if r.get("status", "").startswith("Fail") and not r.get("role_row"):
            fails[r["company_id"]].add(r["data_point"])

    targets, runs = [], defaultdict(list)
    # Use the same exact local report index as datapoints so the build-time review
    # catches annual reports that exist but have no indexed Markdown conversion.
    from . import report_library
    reports_root = report_library.default_root()
    report_index = report_library.ReportRetriever(reports_root) if reports_root else None
    before = []
    for p in plan:
        cid, rq = p["company_id"], req.get(p["company_id"], {})
        lei = (rq.get("lei") or "").strip().upper()
        used = (by_lei.get(lei) if lei else None) or by_name.get((norm(p["company"]), (p["country"] or "").upper()))
        match = "lei" if lei and by_lei.get(lei) == used and used else ("name+country" if used else "none")
        if match == "name+country" and lei and lei_of.get(used) and lei_of[used] != lei:
            match = f"name+country, LEI differs (required {lei}, ours {lei_of[used]}): check"
        cols, said = missing_columns(cdp.get(cid, {}))
        wanted = []
        for c in cols:
            for f in CDP_TO_FIELDS.get(c, []):
                if f not in wanted:
                    wanted.append(f)
        have, stale, failed, tried = {}, [], [], {}
        for r in rows_by.get(used, []):
            f = r["data_point"]
            if f not in wanted:
                continue
            if has_value(r) and f not in fails[used] and fy_ok(r):
                have[f] = f"{str(r['value'])[:40]} ({r.get('source') or r.get('method')}, {r.get('confidence') or '-'})"
            elif has_value(r) and not fy_ok(r):
                stale.append(f"{f}: period {r.get('period_end') or r.get('value')}")
            elif has_value(r):
                failed.append(f)
            elif str(r.get("note") or "").startswith("not found") or str(r.get("note") or "").startswith("not applicable"):
                tried[f] = str(r["note"])[:80]
        todo = [f for f in wanted if f not in have]
        api_todo = [f for f in todo if f in selection.API_FIELDS]
        report_todo = [f for f in todo if f not in selection.API_FIELDS]
        annual = bool(p.get("annual_pdf"))
        if not todo:
            run = "push_only"
        elif report_todo and annual:
            run = "run2_report"
        elif report_todo and not annual:
            run = "run1_api" if api_todo else "find_report"
        else:
            run = "run1_api"
        run_fields = todo if run == "run2_report" else api_todo
        why = []
        if said:
            why.append("CDP missing: " + ", ".join(said))
        if have:
            why.append(f"already extracted, not asked again: {', '.join(have)}")
        if stale:
            why.append("asked again, older than FY2025: " + "; ".join(stale))
        if failed:
            why.append("asked again, failed a check: " + ", ".join(failed))
        if run == "run1_api" and report_todo:
            why.append(f"report fields left for when the annual report is found: {', '.join(report_todo)}")
        ours = {r["data_point"]: str(r.get("value") or "").strip() for r in rows_by.get(used, []) if has_value(r)}
        t = {"company_id": used or cid, "required_id": cid, "company_name": p["company"],
             "country": p["country"], "region": p["region"],
             # identifiers: the required list's, else the ones we already found (exact API lookups)
             "isin": rq.get("isin") or ours.get("isin", "").split(",")[0].strip(),
             "lei": rq.get("lei") or ours.get("lei") or lei_of.get(used, ""),
             "business_id": rq.get("business_id", ""), "run_required": p["required_data"],
             "company_group": p["company_group"], "matched_by": match, "annual_on_disk": annual,
             "cdp_missing_columns": ", ".join(cols), "fields_already_have": "; ".join(f"{k} = {v}" for k, v in have.items()),
             "fields": ",".join(run_fields), "fields_after_report_found": ",".join(report_todo) if run != "run2_report" else "",
             "tried_before": "; ".join(f"{k}: {v}" for k, v in tried.items()), "run": run, "why": " | ".join(why)}
        targets.append(t)
        runs[run].append(t)
        if run == "run1_api" and report_todo:
            runs["find_report"].append(t)
        before += rows_by.get(used, [])

    tcols = list(targets[0]) if targets else []
    write_csv(pack / "inputs" / "targets.csv", targets, tcols)
    for run in ("run1_api", "run2_report"):
        write_csv(pack / "inputs" / f"{run}.csv", runs[run], INPUT_COLUMNS)
    write_csv(pack / "inputs" / "push_only.csv", runs["push_only"], tcols)
    write_csv(pack / "inputs" / "find_report.csv", runs["find_report"], tcols)
    review_rows = [{"company_id": t["company_id"], "name": t["company_name"],
                    "country": t["country"], "mode": "company", "reason": "no annual report",
                    "report_file": ""} for t in runs["find_report"]]
    if report_index:
        review_rows.extend(missing_markdown_reviews(runs["run2_report"], report_index))
    review_path = ROOT / "output" / "company_targets" / pack.name / "not_run_review.csv"
    run_review.write_csv(review_path, review_rows)
    if before:
        write_csv(pack / "inputs" / "before.csv", before, list(before[0]))
    today = dt.date.today().isoformat()
    build_issues = []
    for t in targets:
        if "LEI differs" in t["matched_by"]:
            build_issues.append([today, "build", t["company_id"], t["company_name"], "lei", "lei_mismatch",
                                 t["matched_by"], "check which LEI is right; fix the required list or our data"])
        elif t["matched_by"] == "none":
            build_issues.append([today, "build", t["company_id"], t["company_name"], "", "not_in_combined",
                                 "no earlier data found: every missing field is asked", "none"])
        if t["run"] == "find_report" or t["fields_after_report_found"]:
            build_issues.append([today, "build", t["company_id"], t["company_name"],
                                 t["fields_after_report_found"] or t["fields"], "no_annual_report",
                                 "report fields needed but no annual report on disk",
                                 "find the annual report (report_library / sources workbook), then rebuild"])
    append_issues(pack / "issues_log.csv", build_issues, "build")
    meta = {"built": dt.datetime.now().isoformat(timespec="seconds"),
            "sources": {k: str(v) for k, v in sources.items()},
            "counts": {k: len(v) for k, v in runs.items()}, "companies": len(targets),
            "fields_asked": Counter(f for t in targets for f in t["fields"].split(",") if f)}
    (pack / "inputs" / "build.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
    (pack / "RUNBOOK.md").write_text(runbook(pack, meta), encoding="utf-8")
    print(f"{len(targets)} companies -> " + ", ".join(f"{k} {len(v)}" for k, v in runs.items()))
    print("fields asked:", dict(meta["fields_asked"].most_common()))
    print(f"wrote {pack}")
    return 0


def runbook(pack: Path, meta: dict) -> str:
    c = meta["counts"]
    p = str(pack)
    return f"""# Company data, targeted runs (FY2025)

Built {meta['built']} by `python -m extractor.company_targets build`. Sources: see `inputs/build.json`.
{meta['companies']} companies need company data: run1_api {c.get('run1_api', 0)}, run2_report {c.get('run2_report', 0)},
push_only {c.get('push_only', 0)}, find_report {c.get('find_report', 0)}.

Run everything from the `firecrawl-scraper` folder with its venv (PowerShell). Every step can be
repeated: done companies are skipped, a stopped run continues where it stopped.

## 0. Rebuild the inputs (when CDP, the plan or the combined file changed)
```powershell
.venv\\Scripts\\python.exe -m extractor.company_targets build --pack "{p}" --cdp-plan "{p}\\inputs\\sources\\03_company_data_plan.xlsx" --plan "{p}\\inputs\\sources\\Remaining_687_run_plan.xlsx"
```
A newer CDP export or plan: pass its path instead. The combined file and its checks are read
from `output\\` (merge every reviewed run first, step 3, so the next build does not ask again).

## 1. run1_api: API fields only (no report, no AI, minutes)
```powershell
.venv\\Scripts\\python.exe -m extractor.datapoints "{p}\\inputs\\run1_api.csv" --out "{p}\\runs\\run1_api\\run1_api_datapoints.csv" --workers 3 --no-docs --no-dashboard --dry-run
.venv\\Scripts\\python.exe -m extractor.datapoints "{p}\\inputs\\run1_api.csv" --out "{p}\\runs\\run1_api\\run1_api_datapoints.csv" --workers 3 --no-docs --no-dashboard
.venv\\Scripts\\python.exe -m extractor.company_targets review --pack "{p}" --run run1_api
```

## 2. run2_report: annual-report fields (local reports, AI, hours)
Pilot 10 first, review it, then the rest (same command without --limit; done companies are skipped).
```powershell
.venv\\Scripts\\python.exe -m extractor.datapoints "{p}\\inputs\\run2_report.csv" --out "{p}\\runs\\run2_report\\run2_report_datapoints.csv" --workers 3 --no-dashboard --dry-run
.venv\\Scripts\\python.exe -m extractor.datapoints "{p}\\inputs\\run2_report.csv" --out "{p}\\runs\\run2_report\\run2_report_datapoints.csv" --workers 3 --no-dashboard --limit 10
.venv\\Scripts\\python.exe -m extractor.company_targets review --pack "{p}" --run run2_report
.venv\\Scripts\\python.exe -m extractor.datapoints "{p}\\inputs\\run2_report.csv" --out "{p}\\runs\\run2_report\\run2_report_datapoints.csv" --workers 3 --no-dashboard
.venv\\Scripts\\python.exe -m extractor.company_targets review --pack "{p}" --run run2_report
```
`--no-docs` keeps a run to the local reports and APIs (no Firecrawl). Leave it out of run2 to let a
missing website or owner be looked for on the company's site (Firecrawl credits).

## 3. The verification loop (after every run)
1. `review` writes `reviews/<run>_review.xlsx` and appends to `issues_log.csv`.
2. Open the review: **Summary** says PASS or FAIL per check (bars below). **Values** shows every new
   value with its source, endpoint (URL / PDF page), method and note: why the number is there.
3. Mark the **Hand check** sheet (column `correct` = Y or N, `comment`), save, and run `review` again:
   the summary then shows the hand-check accuracy.
4. Read **Improvements**: what to change in the code, prompts or inputs before the next run. Make the
   change, rebuild if needed (step 0), and run the companies again (`--redo --only <ids>`).
5. Only when the review passes, merge the run into the combined file:
```powershell
.venv\\Scripts\\python.exe -m extractor.combine "{p}\\runs\\<run>\\<run>_datapoints.csv" --into output\\fy2025_runs_datapoints.csv
```

Pass bars (`BARS` in extractor/company_targets.py): every targeted company ran; API fields filled
>= {BARS['api_fill']:.0%}; report fields filled >= {BARS['report_fill']:.0%}; values with a hard check failure
<= {BARS['hard_fails']:.0%}; no value of a field that was not asked changed; hand check >= {BARS['hand_check']:.0%} correct.

## Files
- `inputs/targets.csv`: per company, what CDP misses, what we already have (and from where), the
  fields to extract, why, and the run. `fields_after_report_found`: what is left once the annual
  report is on disk (`find_report.csv`).
- `inputs/push_only.csv`: all CDP-missing fields already extracted: nothing to run, they go into
  the next push file.
- `issues_log.csv`: every issue a review found, with the run and the action to take.
"""


# --- review ----------------------------------------------------------------------------------

def review(args: argparse.Namespace) -> int:
    import openpyxl
    from openpyxl.styles import Font
    pack = Path(args.pack)
    run = args.run
    run_dir = pack / "runs" / run
    out_csv = Path(args.out) if args.out else run_dir / f"{run}_datapoints.csv"
    if not out_csv.is_file():
        print(f"ERROR: no run output at {out_csv}", file=sys.stderr)
        return 1
    targets = {t["company_id"]: t for t in read_csv(pack / "inputs" / f"{run}.csv")}
    full = {t["company_id"]: t for t in read_csv(pack / "inputs" / "targets.csv")}
    rows = [r for r in read_csv(out_csv) if r.get("grain") == "company" and r["company_id"] in targets]
    checks_path = out_csv.with_name(out_csv.stem + "_checks.csv")
    checks = defaultdict(list)
    if checks_path.is_file():
        for c in read_csv(checks_path):
            if not c.get("role_row"):
                checks[(c["company_id"], c["data_point"])].append(c)
    before = defaultdict(dict)
    if (pack / "inputs" / "before.csv").is_file():
        for r in read_csv(pack / "inputs" / "before.csv"):
            before[r["company_id"]][r["data_point"]] = r

    asked = {cid: [f for f in t["fields"].split(",") if f] for cid, t in targets.items()}
    got = defaultdict(dict)
    for r in rows:
        got[r["company_id"]][r["data_point"]] = r
    values, issues, by_field = [], [], defaultdict(Counter)
    today = dt.date.today().isoformat()
    for cid, fields in asked.items():
        name = targets[cid]["company_name"]
        if cid not in got:
            issues.append([today, run, cid, name, "", "not_run", "no rows in the run output", "run again"])
            continue
        for f in fields:
            r = got[cid].get(f)
            by_field[f]["asked"] += 1
            cs = checks.get((cid, f), [])
            hard = [c for c in cs if c.get("status") == "Fail (hard)"]
            soft = [c for c in cs if c.get("status") in ("Fail", "Review")]
            if r and has_value(r):
                by_field[f]["filled"] += 1
                if hard:
                    by_field[f]["hard_fail"] += 1
                if (r.get("confidence") or "") == "C":
                    by_field[f]["confidence_C"] += 1
                values.append({"company_id": cid, "company_name": name, "field": f, "value": r["value"],
                               "unit": r.get("unit", ""), "period_end": r.get("period_end", ""),
                               "source": r.get("source", ""), "method": r.get("method", ""),
                               "confidence": r.get("confidence", ""), "endpoint": r.get("endpoint", ""),
                               "note": r.get("note", ""),
                               "checks": "; ".join(f"{c['check']} {c['status']} {c.get('reason') or ''}".strip() for c in hard + soft),
                               "previous": (before[cid].get(f) or {}).get("value", "")})
                for c in hard:
                    issues.append([today, run, cid, name, f, "check_failed", f"{c['check']}: {c.get('reason') or ''}", "read the value against the source; fix the rule or the prompt"])
                if (r.get("confidence") or "") == "C":
                    issues.append([today, run, cid, name, f, "quote_not_found", str(r.get("note", ""))[:150], "check the value by hand"])
            else:
                note = str((r or {}).get("note") or "no row")
                by_field[f]["empty"] += 1
                kind = ("no_report" if "report was not" in note else "not_found" if note.startswith("not found")
                        else "not_applicable" if note.startswith("not applicable") else "empty")
                issues.append([today, run, cid, name, f, kind, note[:200], ACTION.get(kind, "look at the note")])
        for f, b in before[cid].items():                  # nothing outside the ask may change
            r = got[cid].get(f)
            if f not in fields and r and has_value(b) and has_value(r) and str(r["value"]) != str(b["value"]):
                by_field[f]["unasked_changed"] += 1
                issues.append([today, run, cid, name, f, "unasked_changed", f"{b['value']} -> {r['value']}", "a field that was not asked changed: check fields.merge"])

    # summary and bars
    n_asked = sum(c["asked"] for c in by_field.values())
    api = [f for f in by_field if f in selection.API_FIELDS]
    rep = [f for f in by_field if f not in selection.API_FIELDS]
    rate = lambda fs, k: (sum(by_field[f][k] for f in fs) / max(1, sum(by_field[f]["asked"] for f in fs))) if fs else None
    ran = sum(1 for c in asked if c in got) / max(1, len(asked))
    filled_n = sum(c["filled"] for c in by_field.values())
    hard_n = sum(c["hard_fail"] for c in by_field.values())
    unasked_n = sum(c["unasked_changed"] for c in by_field.values())
    review_dir = pack / "reviews"
    review_dir.mkdir(exist_ok=True)
    path = review_dir / f"{run}_review.xlsx"
    hand = read_hand_check(path)
    summary = [["companies ran", f"{ran:.0%}", f">= {BARS['companies_ran']:.0%}", "PASS" if ran >= BARS["companies_ran"] else "FAIL"]]
    if api:
        a = rate(api, "filled")
        summary.append(["API fields filled", f"{a:.0%}", f">= {BARS['api_fill']:.0%}", "PASS" if a >= BARS["api_fill"] else "FAIL"])
    if rep:
        b = rate(rep, "filled")
        summary.append(["report fields filled", f"{b:.0%}", f">= {BARS['report_fill']:.0%}", "PASS" if b >= BARS["report_fill"] else "FAIL"])
    h = hard_n / max(1, filled_n)
    summary.append(["values with a hard check failure", f"{h:.1%}", f"<= {BARS['hard_fails']:.0%}", "PASS" if h <= BARS["hard_fails"] else "FAIL"])
    summary.append(["fields not asked that changed", str(unasked_n), "0", "PASS" if unasked_n == 0 else "FAIL"])
    if hand["marked"]:
        acc = hand["correct"] / hand["marked"]
        summary.append(["hand check correct", f"{acc:.0%} of {hand['marked']}", f">= {BARS['hand_check']:.0%}", "PASS" if acc >= BARS["hand_check"] else "FAIL"])
    else:
        summary.append(["hand check correct", "not marked yet", f">= {BARS['hand_check']:.0%}", "TO DO"])
    verdict = "PASS" if all(s[3] == "PASS" for s in summary) else ("TO DO" if all(s[3] in ("PASS", "TO DO") for s in summary) else "FAIL")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append([f"Review of {run}", dt.datetime.now().isoformat(timespec="minutes"), str(out_csv)])
    ws.append([f"{len(asked)} companies asked, {n_asked} fields asked, {filled_n} filled", "", "", verdict])
    ws.append([])
    ws.append(["check", "result", "bar", "status"])
    for s in summary:
        ws.append(s)
    ws.append([])
    ws.append(["Merge into the combined file only when every status is PASS (RUNBOOK.md step 3)."])
    fw = wb.create_sheet("By field")
    fw.append(["field", "asked", "filled", "fill %", "empty", "hard check fail", "confidence C", "not asked but changed"])
    for f, c in sorted(by_field.items(), key=lambda x: -x[1]["asked"]):
        fw.append([f, c["asked"], c["filled"], round(c["filled"] / max(1, c["asked"]), 3), c["empty"], c["hard_fail"], c["confidence_C"], c["unasked_changed"]])
    vw = wb.create_sheet("Values")
    vcols = ["company_id", "company_name", "field", "value", "unit", "period_end", "source", "method", "confidence", "endpoint", "note", "checks", "previous"]
    vw.append(vcols)
    for v in values:
        vw.append([v[c] for c in vcols])
    iw = wb.create_sheet("Issues")
    icols = ["date", "run", "company_id", "company_name", "field", "kind", "detail", "action"]
    iw.append(icols)
    for i in issues:
        iw.append(i)
    hw = wb.create_sheet("Hand check")
    hw.append(["company_id", "company_name", "field", "value", "unit", "period_end", "endpoint", "note", "correct", "comment"])
    sample = hand["rows"] or pick_sample(values, args.sample)
    for s in sample:
        hw.append([s.get(k, "") for k in ("company_id", "company_name", "field", "value", "unit", "period_end", "endpoint", "note", "correct", "comment")])
    mw = wb.create_sheet("Improvements")
    mw.append(["what we saw", "how often", "change to make before the next run"])
    for row in improvements(issues, by_field, hand):
        mw.append(row)
    for w in wb.worksheets:
        for cell in w[1]:
            cell.font = Font(bold=True)
    wb.save(path)
    append_issues(pack / "issues_log.csv", issues, run)
    print(f"{run}: {verdict} | {len(asked)} companies, {n_asked} fields asked, {filled_n} filled, "
          f"{hard_n} hard check failures, {unasked_n} unasked changes, {len(issues)} issues")
    for s in summary:
        print("  ", " | ".join(s))
    print(f"review: {path}")
    return 0 if verdict != "FAIL" else 2


ACTION = {"no_report": "find the annual report (find_report.csv), then rebuild",
          "not_found": "read the report: if the value is there, add its wording to the prompt/section keywords",
          "not_applicable": "none: the field does not apply to this company (CDP blank is correct)",
          "empty": "look at the run log for this company"}


def pick_sample(values: list[dict], n: int) -> list[dict]:
    """A hand-check sample: report fields first (AI-read), spread over fields."""
    rnd = random.Random(29)
    by = defaultdict(list)
    for v in values:
        by[v["field"]].append(v)
    out = []
    while len(out) < n and any(by.values()):
        for f in sorted(by, key=lambda f: (f in selection.API_FIELDS, f)):
            if by[f] and len(out) < n:
                out.append(by[f].pop(rnd.randrange(len(by[f]))))
    return [dict(v, correct="", comment="") for v in out]


def read_hand_check(path: Path) -> dict:
    out = {"rows": [], "marked": 0, "correct": 0}
    if not path.is_file():
        return out
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    if "Hand check" not in wb.sheetnames:
        return out
    rows = list(wb["Hand check"].iter_rows(values_only=True))
    for r in rows[1:]:
        d = dict(zip(rows[0], r))
        out["rows"].append({k: ("" if v is None else v) for k, v in d.items()})
        mark = str(d.get("correct") or "").strip().upper()
        if mark in ("Y", "N"):
            out["marked"] += 1
            out["correct"] += mark == "Y"
    return out


def improvements(issues: list, by_field: dict, hand: dict) -> list[list]:
    kinds = Counter((i[5], i[4]) for i in issues)
    out = []
    for (kind, field), n in kinds.most_common(15):
        out.append([f"{kind} on {field or 'company'}", n, ACTION.get(kind) or {
            "check_failed": "read these values against the source; tighten the prompt or the check",
            "quote_not_found": "hand-check; a quote not found often means a damaged table (docs/md_conversion_issues.md)",
            "unasked_changed": "bug: a run must not change a field it was not asked for",
            "not_run": "run the company again; look at the error file"}.get(kind, "look at the issues sheet")])
    for f, c in by_field.items():
        if c["asked"] >= 5 and c["filled"] / c["asked"] < 0.5:
            out.append([f"{f}: filled {c['filled']} of {c['asked']}", c["asked"], "below half: check where this field is printed in the reports and whether the run reads that part"])
    wrong = [r for r in hand["rows"] if str(r.get("correct") or "").upper() == "N"]
    for r in wrong:
        out.append([f"hand check wrong: {r.get('company_name')} {r.get('field')} = {r.get('value')}", 1, str(r.get("comment") or "write down why, then fix the cause")])
    return out


def append_issues(path: Path, issues: list, run: str) -> None:
    old = read_csv(path) if path.is_file() else []
    keep = [r for r in old if r.get("run") != run]        # a review replaces its run's issues
    cols = ["date", "run", "company_id", "company_name", "field", "kind", "detail", "action"]
    write_csv(path, keep + [dict(zip(cols, i)) for i in issues], cols)


def status(args: argparse.Namespace) -> int:
    pack = Path(args.pack)
    meta = json.loads((pack / "inputs" / "build.json").read_text(encoding="utf-8"))
    print(f"built {meta['built']}: {meta['companies']} companies, {meta['counts']}")
    for run in ("run1_api", "run2_report"):
        out = pack / "runs" / run / f"{run}_datapoints.csv"
        rev = pack / "reviews" / f"{run}_review.xlsx"
        print(f"  {run}: output {'yes' if out.is_file() else 'no'}, review {'yes' if rev.is_file() else 'no'}")
    log = pack / "issues_log.csv"
    if log.is_file():
        print("  issues logged:", Counter(r["kind"] for r in read_csv(log)).most_common())
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m extractor.company_targets", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write the run inputs into the pack folder (no AI)")
    b.add_argument("--pack", required=True)
    b.add_argument("--plan", default=str(DEFAULT_PLAN), help="Remaining_687_run_plan.xlsx")
    b.add_argument("--cdp-plan", required=True, help="03_company_data_plan.xlsx of the CDP handoff pack")
    b.add_argument("--required", default=str(REQUIRED))
    b.add_argument("--combined", default=str(COMBINED))
    b.add_argument("--checks", default=str(COMBINED_CHECKS))
    r = sub.add_parser("review", help="review a run's results (the verification loop, no AI)")
    r.add_argument("--pack", required=True)
    r.add_argument("--run", required=True, choices=["run1_api", "run2_report"])
    r.add_argument("--out", default="", help="the run's output CSV (default: runs/<run>/<run>_datapoints.csv)")
    r.add_argument("--sample", type=int, default=25, help="values in the hand-check sample")
    s = sub.add_parser("status", help="what has been built, run and reviewed")
    s.add_argument("--pack", required=True)
    args = p.parse_args(argv)
    return {"build": build, "review": review, "status": status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
