# Extraction guide: what to run, which modes, and what to check

*29 November 2026. For the session that runs the FY2025 extraction. The reports are collected
(see "Where things stand"); this guide is about getting the data out of them and checking it.
The task list it serves is `allshares-tasks/01-data-validation` (1.1 company data, 1.2 pay data,
1.3 ownership). Section 7 lists the decisions to settle first, in the grill-me format: one
question each, with a recommended answer.*

**To run it:** `docs/run_commands.md` (every step as `scripts/run_fy2025.ps1 <step>`, in order,
with when to run it) and `templates/inputs/` (the input file for each mode).

## 1. Where things stand

**Reports folder** (`LOCAL_REPORTS_DIR`, the "2025 Reports" folder):

- Index: `00_START_HERE.xlsx` (the Drive download) + `00_ADDITIONS.json` (reports added since)
  + `00_MD_INDEX.json` (markdown of the reports, 2,815 rows).
- Look a company up: `python -m extractor.report_library -c "<name>" -k <CC>` (add `--md` for
  its markdown). Every runner below finds reports the same way (`report_library.local_reports`).

**The 687 client companies on the required list** (`Client_required_report_gaps.xlsx`):

| | Companies |
|---|---|
| Annual report on disk | 658 (29 missing: 24 not published or not found, 5 to download by hand) |
| Separate remuneration report | 603 (210 of them cut out of the annual report by `extract_rem_sections`) |
| Pay only inside the annual report | 52 (14 with the pages checked) |
| No remuneration report at all | 32 (7 of them: the annual report has no remuneration section) |

**Files to check before running** (sheet "Files to check"): Cobra Resources and Mantle
Resilience (wrong file), Immo MCC and Immo Moury (wrong year), Airtel Mobile Commerce (check
the entity), Gens Aurea (not a statutory report: PO to decide), Fiera Milano (two copies of the
same remuneration report). A run reads them as they are, so settle them first (decision G1).

**The full required list** is `data/fy2025_pipeline_required.csv` (1,508 companies: 614 Pay Data,
584 Company and Pay Data, 310 Company Data). The runners default to `../fy2025_pipeline_required.csv`.

## 2. What has to be checked (by task)

| Task | What to check | Tool | Pass when |
|---|---|---|---|
| 1.1.1, 1.1.8 | The company fields going to CDP and their mapping | `extractor/fields.py` (`COMPANY_POINTS`, `GROUPS`), `docs/protocol_schema_mapping.md` | every CDP field has one of our fields, or a reason it has none (decision C1) |
| 1.1.2, 1.1.6 | Values and ranges for the 1,500 | `python -m extractor.output_checks <run>.csv --ranges ranges.json` | no "Fail (hard)"; Review rows read by hand |
| 1.1.3, 1.1.3a | Fields with issues, run again | `rerun_list --company-gaps`, then `datapoints --fields ...` | the re-run fills or explains each flagged field |
| 1.1.4 | Normalisation of CDP fields | `output_checks` (COD/NUM checks), `combine` rescore | codes valid, units and currency consistent |
| 1.1.7 | Companies whose fields change, and since 25-11-2026 | `combine` into the combined file; compare with the copy from 25-11 | a list of company, field, old, new, date |
| 1.2.1 | Regional pay runs "with Pro" | `pay_roles` per region (section 5) | statuses `ok`; golden bars met (section 6) |
| 1.2.2 | Roles mapped to the CDP executive roles | `ref_roles.xlsx` + `pay_roles --remap`; `role_review.csv` | no unmapped required role; suggestions reviewed |
| 1.2.3 | Board roles | the board role codes in `ref_roles.xlsx`; CDP board list (decision D5) | every board line has a CDP board role or a reason |
| 1.2.4 | Pay table column mapping | `fact_pay_line.csv` columns vs the CDP pay table | the mapping signed off (decision P3) |
| 1.3 | Ownership mapping and values | `datapoints --fields ownership` | `ownership_type`, `controlling_owner`, `pe_stake_5pct` follow the agreed rules (decision O1) |

## 3. The runners

All runner scripts use official APIs first for company data, then the exact local report's
indexed `.md` file. Firecrawl remains in the code but is off for these runs; the only call out
is the AI (Vertex, set in `.env`). All of them resume: run the same
`--run-id` again and finished companies are skipped. AI answers are cached by request, so asking
again costs nothing unless the prompt or input changed.

| Runner | Gives | Reads | Output |
|---|---|---|---|
| `python -m extractor.datapoints <csv>` | company data (41 fields) and pay per role, one row per value with source, page and quote | official APIs, then the annual report's `.md` | `<--out>.csv` + `output/datapoints/<id>.json` |
| `python -m extractor.pay_roles` | pay per role (base, STI, LTI, pension, fees...), role codes from `ref_roles.xlsx` | the remuneration report's `.md` (or annual report `.md` with `--source annual`) | `output/pay_roles/<run_id>/`: `fact_pay_line.csv`, `evidence.csv`, `role_review.csv`, `summary.csv` |
| `python -m extractor.lti` | LTI plans, participants, performance criteria | annual report `.md`; remuneration report `.md` when no plan is found | `output/lti/<run_id>/companies/*.json`, `summary.csv` |
| `python -m extractor.sti` | STI plans and criteria (remuneration benchmark schema) | remuneration report `.md`, then annual report `.md` when needed | `output/sti/<run_id>/` |

Runbooks: `docs/lti_runbook.md` (also covers STI), `docs/annual_reports_runbook.md`,
`docs/remuneration_reports_runbook.md`, `docs/model_routing.md`, `docs/output_checks.md`.

### How the reports are read (and where the `.md` files come in)

The scripts pass `--local-only` for company data and `--md-only` for pay, LTI and STI. Each mode
uses `ReportRetriever.markdown()` for the exact report selected by `report_library.local_reports`.
The `.md` page markers (`<!-- page N -->`) preserve page evidence. A missing report or missing
`.md` appears in `not_run_review.csv` and the combined `output/not_run_review.xlsx`; that report
is skipped without web search. Direct Python commands retain their existing behavior unless a
switch is supplied. The Firecrawl integration remains available to other runs, but these script
steps do not use it. Camelot table checks that read PDFs are skipped in `--md-only` mode.

## 4. Modes and switches

### pay_roles

| Mode | What it asks | Use it for |
|---|---|---|
| `--mode role --roles required` | every pay field for the required roles | **the main regional run** |
| `--mode role --roles optional\|all\|<codes>` | the same for other roles | board and other roles (1.2.3) |
| `--mode field --fields base_salary,sti_paid` | only these fields, every role | filling one field |
| `--mode all` | every field, every role | a full read of a small set |
| `--mode gapfill --from-run <run_id>` | only the cells the checks flagged: totals that don't add up, figures 1,000 times off, quotes not in the text, an executive with no fixed pay | **always after a role run** |

Switches that matter:

- `--source remuneration` (default) or `--source annual`. A company with no separate
  remuneration report comes back `no_local_report`. **The 52 "pay inside the annual report"
  companies need a second run with `--source annual`.**
- `--model google/gemini-2.5-pro`: the "with Pro" run (default is `VERTEX_MODEL`, Flash).
- `--images auto|on|off`: page images of pay tables (auto: only pages the conversion damaged).
- `--tables on|off`: check the AI's figures against Camelot's reading of the tables (default on).
- `--fast-pdf`: lay out only the pay pages of PDFs over 60 pages (about 10 times faster; its own
  cache, so not mixed with full conversions).
- `--countries SE,NO`, `--only <ids>`, `--limit N`, `--workers 3`, `--run-id`, `--force`,
  `--retry-failed`, `--dry-run` (reads and builds prompts, asks no AI).
- The FY2025 scripts pass `--md-only`; annual reports without indexed `.md` are listed for
  review instead of being converted during the run.

No-AI passes on a finished run (free, in place):

| Pass | Does |
|---|---|
| `--recheck <run_id>` | grades the quotes again |
| `--fix-scale <run_id>` | puts values the AI multiplied by the table's unit back to the printed figure |
| `--remap <run_id>` | maps the roles again with the current `ref_roles.xlsx` (after the role workbook changes) |
| `--table-check <run_id>` | checks figures against Camelot's pay tables |

### datapoints

- `--fields pay|company|ownership|listing|financials|staff` or field names: collects only those
  and replaces only them in saved rows. The input's `run_required` limits a company the same way
  (`--ignore-run-required` to override); a `fields` column does it per company.
- `--no-docs` (no Firecrawl for the document fallback), `--doc-credits`, `--pipeline-credits`,
  `--max-run-credits`: the credit limits.
- `--local-only`: official APIs first, then the exact local annual report's indexed `.md`; no
  report search or document fallback. The FY2025 scripts enable it automatically.
- `--redo`, `--retry-failed`, `--outdated` (companies from an older scraper version), `--dry-run`
  (steps and worst-case credits, runs nothing).
- `LEGAL_SOURCE_RULES=true` in `.env` (default false): legal's source rules are followed. Blocked
  hosts, robots.txt, TDM-Rep and ai.txt are checked before every download, identifiers come only
  from allowed sources (ISIN from GLEIF, exchange and listing from FIRDS, no OpenFIGI ticker), and
  `combine` keeps an old value over a new one only when its source is allowed. What the rules would
  remove is measured by `source_impact` / `legal_impact_report` (decision L1).
- `RULES_OFF=<rule>`: switches off one of the not-found rules applied over saved rows (on by
  default since 22 Nov).

### lti and sti

- `--variant named` (default: participants by name) or `anonymised` (groups only). Named
  results hold people's names; `output/` is not in git, so keep it that way.
- `--no-escalate`: never ask the deep model. `--model M`: one model for everything (turns moving
  up off). `--no-llm-locator`: pick pages by keyword only.

### Models (docs/model_routing.md)

| Tier | Model | When |
|---|---|---|
| small | `gemini-3.5-flash-lite` | not used yet (no task has passed the agreement check) |
| standard | `VERTEX_MODEL` (`gemini-2.5-flash`) | every first answer |
| deep | `gemini-3.1-pro-preview` | asked again when nothing is found or an error-level check fails |

"With Pro" can mean two things: the whole run on Pro (`--model google/gemini-2.5-pro`, costs
more, no moving up) or Flash first with Pro only for the failures (the default moving up).
See decision P1.

## 5. The runs, in order

Run each step on a handful of companies first (`--limit 5` or `--only`), read the output, then
run the region. Use one `--run-id` per region and step, e.g. `de_fy2025_role_pro`.

**Before anything**

1. Settle the "Files to check" (G1) and the open decisions in section 7.
2. `pytest tests -q` (982 pass; 2 known failures: a missing golden CSV and a Windows timing test).
3. `--dry-run` on one region: every company should find its report; count the `no_local_report`.

**Pay (1.2.1), per region**: UK 468, Southern Europe 384, DACH 372, Nordics 94, Benelux 182

```powershell
.venv\Scripts\python -m extractor.pay_roles --mode role --roles required --countries DE,AT,CH --run-id dach_role --workers 3 --dry-run
.venv\Scripts\python -m extractor.pay_roles --mode role --roles required --countries DE,AT,CH --run-id dach_role --workers 3
.venv\Scripts\python -m extractor.pay_roles --mode role --roles required --countries DE,AT,CH --run-id dach_annual --source annual --workers 3
.venv\Scripts\python -m extractor.pay_roles --mode gapfill --from-run dach_role
```

1. Role run on the remuneration reports.
2. Role run with `--source annual` for the companies that came back `no_local_report` with an
   annual report (`note` = `annual_only:<file>`). Use `--only` with those ids.
3. Gap-fill each run. It writes a new run; the old one is kept.
4. Board roles (1.2.3), when the CDP board list is in: `--roles optional` or the board codes.

**LTI and STI**

```powershell
.venv\Scripts\python -m extractor.lti --countries SE,NO,DK,FI --run-id nordics_lti --workers 3
.venv\Scripts\python -m extractor.sti --countries SE,NO,DK,FI --run-id nordics_sti --workers 3
```

`pay_roles` stays the source of the STI/LTI amounts; LTI and STI runs fill the plan details and
only blanks of `comp_lti_max` / `comp_lti_target` (decision D1).

**Company data and ownership (1.1, 1.3)**

```powershell
.venv\Scripts\python -m extractor.rerun_list <Region> --from-combined output/fy2025_runs_datapoints.csv --out data/rerun_<region>.csv
.venv\Scripts\python -m extractor.datapoints data/rerun_<region>.csv --out output/<region>_rerun_datapoints.csv --workers 3 --fields company
.venv\Scripts\python -m extractor.datapoints data/rerun_<region>.csv --out output/<region>_own_datapoints.csv --workers 3 --fields ownership
.venv\Scripts\python -m extractor.combine output/<region>_rerun_datapoints.csv --into output/fy2025_runs_datapoints.csv
```

`combine` never lets a "not collected" row replace a value, and keeps a company's block when the
new run got under half its values (`--take-newer` to override). Then it scores the combined file.

**Last step: the CDP workbook and the push** (`cdp_push/README.md`)

After the checks in section 6, turn the runs into CDP's Excel template and push it.

```powershell
.venv\Scripts\python -m extractor.cdp_excel --pay-run combined_fy2025 --names-from "<earlier CDP_data.xlsx>" --fx "<fx_rates_yearly.csv>" --reference "<pushed CDP_data.xlsx>"
.venv\Scripts\python cdp_push/push_to_cdp.py companies --file output/cdp/CDP_data_<date>.xlsx --project allshares-data-ingest --dataset compensation_data_prod
.venv\Scripts\python cdp_push/push_to_cdp.py pay --file output/cdp/CDP_data_<date>.xlsx --project allshares-data-ingest --dataset compensation_data_prod --uploaded-by <email>
```

1. `extractor.cdp_excel` first checks every pay value (`extractor.pay_values`, also runnable on
   its own) and writes `pay_values_<date>.xlsx` for review:
   - **Value check**: the value against its printed figure (×1,000 or ÷1,000, a sum), negative,
     an individual over the size limits, an executive base under 10,000, a total below a part;
   - **Outlier**: far from the others of the same field, role and currency (Tukey fences on log
     values, groups of 8+);
   - **Review flags**: STI over 8× base, LTI over 20× base, benefits or pension over 2× base, a
     target over 500%, a currency unusual for the country (for a person to look at).

   A value check or an outlier keeps the value out of CDP: an optional field is emptied, a flagged
   base salary holds the line. Then it fills Companies, Financials, Ownership and Pay with the CDP
   team's rules of 28 Nov (and CDP's own rules with `--fx`). Read `pay_values_<date>.xlsx` (sheets
   Value checks, Outliers, Review first) and `CDP_data_<date>_held.xlsx` before pushing.
2. `push_to_cdp.py companies`, then `pay`: each first run is a dry run with a plan file to review;
   only the printed `--apply` command writes. The pay upload is staged, and someone other than the
   uploader promotes it in CDP.

On the 29 Nov runs: 52,979 pay values checked (315 value checks, 1,332 outliers, 472 review flags);
2,269 pay rows (272 group lines) for 1,494 companies, 857 financials and 790 ownership rows; 2,314
lines held with a reason (179 of them for a flagged base salary). The push script's own plan stages
2,239 pay rows; it skips 30 "Board of Management" executives as board seats (an issue in its
pattern, for the CDP team: `cdp_push/README.md`).

## 6. Checks after every run

**Automatic, in the run's files**

| Runner | Read first | Means |
|---|---|---|
| pay_roles | `summary.csv` status: `ok`, `no_lines`, `no_local_report`, `error` | `no_lines`: the AI found no pay line; `no_local_report`: run with `--source annual` |
| pay_roles | `role_review.csv` | unmapped titles, missing required roles, totals that don't add up, unit/currency warnings, `value_not_printed` (blanked: the AI added or worked out a figure) |
| pay_roles | `evidence.csv` | every value with page and quote; `quote_found` false = check by hand |
| lti / sti | `summary.csv`: `error`, `ok_with_errors`, `*_unconfirmed` | then the company JSON, its `_checks`, and the pages read (`cache/lti/<key>/sections.md`) |
| datapoints | `<run>_checks.md` / `.csv` (written at the end) | Fail (hard), Review (80–95% of checks), Pass (95%+) |

**By hand**

```powershell
.venv\Scripts\python -m extractor.spot_check output/<run>_datapoints.csv --share 0.1
```

10% of the companies, a third from those with the least pay data; fill `result` (Correct / Wrong
/ Missing / Not in source).

**Against a golden sample** (pay)

```powershell
.venv\Scripts\python -m extractor.pay_roles_score --run <run_id> --golden ../Field_Validation/pay_roles_golden/golden.csv
```

| Bar | Needed |
|---|---|
| required-role recall | 100% |
| role code correct | ≥ 95% |
| exact values | ≥ 95% |
| wrong values | ≤ 2% |
| completeness (no required role missing) | all companies |

Last measured (29 Nov, 39 companies, Flash with the new checks): exact 75.9%, wrong 1.9% → 2.2%
after gap-fill. Exact values are **below the bar**: that is what the Pro run has to show.

**Known problems to look for**

- **Scale errors**: a value 1,000 times off (thousands read as units). `--fix-scale` and the
  runner's `relabel_units` catch most; a figure 10 times under the limit is not caught.
- **Added cells**: the AI adds two cells into one field. The runner blanks these
  (`value_not_printed`); about 60 stay blank after a gap-fill and need a person.
- **Reasoning runs out**: some reports (QinetiQ, N. Varveris) fail when the model spends its
  output on reasoning. Fix belongs in `extractor/models.py` / `llm.py`.
- **Long inputs** (LTI): over about 200,000 characters of pages can lose plans; no check
  catches a missed plan.
- **Split fiscal years**: annual and remuneration reports can cover different years (Kapsch).
  FY2025 = the year that ends in 2025.

## 7. Decisions to settle first

One question each, with the answer recommended. Write the answer and owner into the task file's
"Open questions / Decisions" table.

| # | Question | Why it matters | Recommended answer |
|---|---|---|---|
| G1 | What happens to the 7 "Files to check"? | a run reads them as real reports | move them to `_review/` (the retriever skips it) until replaced; keep Gens Aurea only if the PO says so |
| P1 | "With Pro": the whole run on Pro, or Flash with Pro for failures? | cost and the golden score | Pro for the whole role run of one region first, scored against the golden sample; keep it if exact values reach 95% |
| P2 | `sti_paid`: awarded for the year or paid in the year? (D2) | changes values (Nilfisk 469.9 vs 131.7) | awarded for the year, as most reports print it; ask CDP to confirm |
| P3 | Who signs off the pay column mapping (1.2.4), and in what form? | nothing can be pushed before it | the PO, on `fact_pay_line.csv` columns vs the CDP pay table, in a sheet |
| P4 | Former executives and part-year lines: in the CDP file or not? (D3) | row counts | keep them with `period_coverage` set; CDP filters |
| P5 | Cells the report prints in several parts (DWS meeting fees): main cell or blank? | about 60 blank cells | blank, listed in `role_review.csv`; a person fills them |
| R1 | Use the 115 new `.md` files as the runner's text, or let it convert the PDFs? | conversion differences change the AI's input | use the exact report's indexed `.md`; reports without one are listed for review |
| D1 | LTI: only `comp_lti_target` / `comp_lti_max`, or the Hub plan tables too? | scope of the LTI runs | the two fields first; plan tables later |
| D5 | The CDP board role list (1.2.3) | board runs can't be mapped without it | wait for the CDP template; run `--roles optional` meanwhile and map later with `--remap` |
| D6 | FX rates for HK$, S$, NIS, CA$ | 8 held lines | ECB year-end rates, one sheet, PO approves |
| C1 | Which company fields go to CDP (1.1.1)? | 1.1 can't be checked without the list | the 23 protocol fields (C01–C23), `docs/protocol_schema_mapping.md`, confirmed by CDP |
| C2 | Where do the reference ranges come from (1.1.6)? | `--ranges` | `../accuracy/inputs/allshares_reference_ranges.xlsx`, turned into the `--ranges` JSON; the PO confirms |
| L1 | Run the company data with legal's source rules on (`LEGAL_SOURCE_RULES=true`)? | fewer sources: some values can't be collected (ticker, segment), others must come from GLEIF/FIRDS | yes for every run whose values go to CDP, once legal confirms the list; read `legal_impact_report` first to see what it removes |
| O1 | Ownership: what counts as PE-owned, and the 5% rule? (1.3) | `ownership_type`, `pe_stake_5pct` | as the prompt states today; the PO checks 20 companies first |

## 8. Done means

- Every company on the required list has, per region: a pay run (`ok`), a gap-fill, and either
  values or a status that says why not.
- Golden bars met for the pay run used, or the gap recorded with the reason.
- `role_review.csv` read; every unmapped required role decided.
- Company and ownership fields combined into `output/fy2025_runs_datapoints.csv`, checks run,
  spot check of 10% filled.
- Section 7 decisions written into the task files.
- `extractor.cdp_excel` run on the final runs; `pay_values_<date>.xlsx` (value checks, outliers,
  review flags) and the held file read; the push dry runs reviewed before anyone runs `--apply`.
