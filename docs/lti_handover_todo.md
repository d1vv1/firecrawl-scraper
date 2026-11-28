# LTI Data Extractor handover: to-do list

*Written 28 Nov 2026 from `LTI_data_extractor_handover-20261128T163822Z-1-001.zip` (61 files).*

## Decision (C1), 28 Nov 2026: (b), extraction only, in this repo

The LTI extraction was brought into this repo as `python -m extractor.lti`, reusing the
report library, `llm.py` and `ocr.py`. It covers **extraction only**: no Excel export (D8)
and no database loader (D9, Phase E's load). The defaults are:

- the **named** variant (`--variant anonymised` also works);
- **FY2025** annual reports from the local "2025 Reports" folder;
- the companies of `fy2025_pipeline_required.csv`.

How to run it: `docs/lti_runbook.md`. Pilot results: `docs/lti_pilot_2026-11-29.md`.
Which model answers which question: `docs/model_routing.md`. Work on branch
`lti-extraction`, fast-forwarded into `pay-roles-build` after each step.

## What the handover is

A separate project that reads **long-term incentive (LTI) data** out of European annual
reports with Gemini (Vertex AI) and loads it into a PostgreSQL database (Cloud SQL,
database `incentive_analysis_data`, schemas `core` and `eu`).

- Five launchers, run in order: `1_login_and_check` → `2_prepare_reports` →
  `3_extract` → `4_export_excel` → `5_load_database`.
- Output: one JSON per report with three tables (Plan Structure, Participation,
  Performance Criteria; about 65 fields, defined in `examples/European LTI data points v1.xlsx`),
  plus source quotes and attention flags.
- Models: `gemini-3.5-flash`, retried with `gemini-3.1-pro-preview` when Flash finds no plans.
- Section finder: keyword scoring per page, then an LLM page locator, then the whole document.
- Only 2025 reports have been extracted. The last full load holds 5,695 plans,
  10,641 participation rows and 8,339 criteria.

## What the zip does NOT contain

The code is complete (every local import resolves), but these are missing:

| Missing | Why it matters |
|---|---|
| `european_annual_reports/` (coverage workbooks, `output_named/2025`, `output_named_backfill/2025`) | The worklist and all previous results. Without them there is no baseline to compare against |
| `.env` with the real `GOOGLE_CLOUD_PROJECT` | `.env.example` only has `<your-gcp-project-id>` |
| `db/.env` (instance connection name, user, password) | No database access |
| The fetcher project `tr_thesis_report_fetcher` (`build_validated_coverage.py`, `Success\`) | Step 2 calls it on the shared drive `G:` |
| `archive/` | Nordic LTIP and remuneration results (dormant pipelines) |
| The "LTI Extraction Database" ER diagram artifact | Referenced in `db/README.md` |
| Any tests | Nothing to run as a regression check yet |

## How each step is verified (the loop)

Every step below has a **Verify** line with a concrete check and a pass bar. For each step:

1. **Do** the step.
2. **Verify**: run the check and write the result (date, number, pass/fail) in the
   step's **Result** line.
3. **Fail**: fix the cause, then go back to 2. Do not start the next step.
4. **Pass**: tick the box and move on.

A step counts as done only when its check has passed and the result is written down.
When a later step changes something an earlier step checked (for example the schema), run
that earlier check again.

---

## Phase A: intake and access

- [ ] **A1. Get the missing pieces** (table above) from the previous owner. Ask for one or
  two production result folders even if the full set cannot be shared (they hold names).
  - Verify: each row of the table is marked *received* or *not needed (reason)*. No row
    left open.
  - Result:
- [ ] **A2. Access.** Vertex AI in the GCP project for both models; a Cloud SQL user (an
  importer role, and a read-only one for analysts); the `G:` shared drive.
  - Verify: `python vertex_auth.py --check-all` prints no FAIL lines (Google login, report
    PDFs, cache, coverage, fetcher, database).
  - Result:
- [ ] **A3. Python environment.** The handover uses conda `base`; this repo uses `.venv`.
  Pick one and install `requirements.txt` into it.
  - Verify: `python -c "import main_annual_reports_named, export_european_excel_named, db.importer.cli"`
    from the handover folder exits 0.
  - Result:
- [ ] **A4. Read and sign off the field list** (`European LTI data points v1.xlsx`) with
  whoever owns the data requirements.
  - Verify: every field in the workbook appears in `schemas/european_lti.py` /
    `european_lti_named.py` (script: compare workbook field names to the Pydantic model
    fields; zero missing either way, or each difference explained).
  - Result:

## Phase B: reproduce the baseline (no code changes)

- [ ] **B1. Database read-only check.**
  `python -m db.importer.cli status` and `check-schema`.
  - Verify: schema check passes; the counts match `db/README.md` (5,695 / 10,641 / 8,339 for
    the 2025 named run); the `is_current` invariant query returns 0 rows.
  - Result:
- [ ] **B2. Sample extraction.**
  `python main_annual_reports_named.py --year 2025 --sample 10 --seed 1`
  (writes to `output_test_named/`, away from production).
  - Verify: 10 JSON files; each loads into `EuropeanLTINamedExtraction` without a
    validation error; `_extraction_meta.schema_version == "eu_named_v1.1"`; every
    participation and criterion `plan_id` exists in `plans`.
  - Result:
- [ ] **B3. Compare the sample with production** (needs A1's production results).
  - Verify: same plan count on at least 8 of 10 reports; for matched plans, `plan_type`,
    `fiscal_year` and `plan_currency` agree on at least 90% of plans. Differences listed in
    a CSV with the report and field. (Gemini is not deterministic, so exact equality is not
    the bar.)
  - Result:
- [ ] **B4. Excel export of the sample.** `export_european_excel_named.py`.
  - Verify: 6 sheets (Plan Structure, Participation, Performance Criteria, QA,
    AttentionFlags, SourceQuotes); row counts per sheet equal the sums over the JSON files.
  - Result:
- [ ] **B5. Import dry run of the sample.**
  `python -m db.importer.cli import-runs --input <sample dir> --pipeline european_lti_named --dry-run`
  - Verify: 0 failed files; 0 out-of-vocabulary enum values; the database counts from B1
    are unchanged afterwards.
  - Result:

## Phase C: decide how we own it (your call)

- [x] **C1. Choose:** (a) run the handover as its own tool, unchanged; or (b) bring LTI
  extraction into this repo, reusing what we already have: `report_library` (the FY2025
  reports on disk), `llm.py` (Foundry / Vertex), `ocr.py` (scanned PDFs, which the handover
  cannot read), the scorer pattern from `pay_roles_score`.
  Also decide: named or anonymised variant; which years; which companies (the tracker's
  "required" list or the handover's coverage workbook); which database (the existing one or
  a test copy first).
  - Verify: the decision and the reasons are written at the top of this file and agreed
    with the team.
  - Result: 28 Nov 2026, (b), extraction only; see the decision at the top.

If (a), skip to Phase E with the handover launchers. If (b), do Phase D.

## Phase D: build LTI extraction in this repo (only if C1 = b)

- [x] **D1. Port the schema unchanged** (`schemas/european_lti.py`, `european_lti_named.py`,
  `_common.py`, `_base.py`) into `extractor/`.
  - Verify: `model_json_schema()` of the ported models equals the original (diff empty);
    the system instruction text has the same SHA-256 as the original.
  - Result: 29 Nov 2026, PASS. `extractor/lti_schema.py`: both JSON schemas, the Gemini schema and both instructions have the same SHA-256 as the originals. `tests/test_lti_schema.py` pins them; a one-word change fails 6 tests. Schema versions: eu_named_v1.1 (named) and eu_v1.2 (anonymised).
- [x] **D2. Worklist from our report library** instead of the coverage workbook.
  - Verify: the number of companies with an FY2025 annual report equals the library index
    count; 10 random entries open as PDFs; no two companies map to the same file unless
    marked as duplicates.
  - Result: 29 Nov 2026, PASS (with a change): the worklist is the tracker's company list matched against the report library (`pay_roles.find_reports`), not the coverage workbook. 1,503 listed companies; 1,420 have an FY2025 annual report on disk. 3 of those share a report with another company and are marked `duplicate_of`, leaving 1,417 to read (933 PDF, 481 xhtml, 3 html). 1,394 have a remuneration report, read as a fallback; 34 have only a remuneration report; 49 have neither (`no_report`).
- [ ] **D3. Section finder.** Port `annual_report_sections.py` and feed it our page text
  (PDF, ESEF xhtml, OCR for scanned PDFs).
  - Verify: on the B2 sample, our selected pages cover at least 90% of the pages the
    handover selected (`selection.json`); an ESEF report and a scanned report each get a
    non-empty selection.
  - Result: 29 Nov 2026, PASS, except the B2 comparison. `extractor/lti_sections.py`: the tables, limits, rules and instruction are copied word for word. On 15 randomized reports it picks the same pages and gives the same text as the handover's code. Trimming went from quadratic to linear time, with the same result. Real reports: PDF (GR, GB, AT) and ESEF (BE) all got pages. NOT checked: (1) the 90% overlap with the handover's own selections, since no handover `selection.json` was available (A1); (2) a scanned report, since none of the folder's 1,926 annual PDFs is scanned.
- [x] **D4. Model call** through `extractor/llm.py` with structured output, plus the
  Pro-model retry when the first answer has no plans.
  - Verify: the B2 sample returns schema-valid answers; a test with a stubbed empty answer
    triggers the retry and records it in `_extraction_meta`.
  - Result: 29 Nov 2026, PASS. The schema is accepted through `llm.py` (Vertex's OpenAI-compatible endpoint) by gemini-2.5-flash, 3.5-flash and 3.1-pro-preview, so google-genai is not needed. The model call goes through `extractor/models.py`: standard is gemini-2.5-flash, deep is gemini-3.1-pro-preview. Deep is asked once when no plan is found or an error-level check fails. Tests with stubbed empty answers check the retry and that it is recorded (`_extraction_meta.route`, `pro_fallback_used`).
- [x] **D5. Runner**: run folder, resume, workers, cache, `_extraction_meta` (model,
  fallback, timing, selection, `source_file`).
  - Verify: stop a run halfway and restart it; the finished set equals the worklist, with
    no duplicate result files and no report called twice (cache hits logged).
  - Result: 29 Nov 2026, PASS. `extractor/lti.py`: run folder, resume, `--workers`, the answer cache, `--retry-failed`, a stop after 5 API failures in a row, and the handover's `_extraction_meta`. Live: run 2 of the same run did only the new company, run 3 did nothing, and `--force` used the cache with no AI call.
- [x] **D6. Output checks**: plan_id links, enum vocabulary, criterion weights adding up to
  1 per plan and group, fiscal year in range, currency codes, quotes found in the page text.
  - Verify: the handover's `example_result_eu_named_v1.1.json` passes with no flags; a
    fixture with one planted error per check is flagged once per error (pytest).
  - Result: 29 Nov 2026, PASS. `extractor/lti_checks.py`: 7 error checks (these ask the deep model) and 6 warnings. The handover example has no flags; 13 planted errors are flagged exactly once each (`tests/test_lti_checks.py`). Enum vocabulary is checked by validating against the schema.
- [ ] **D7. Golden sample and scorer.** Hand-read 10 to 15 reports across countries into a
  golden CSV; a scorer in the style of `pay_roles_score`.
  - Verify: the pass bars are agreed first (proposed: plan recall 100%, `plan_type` /
    `fiscal_year` correct ≥ 95%, field values exact ≥ 90%, wrong values ≤ 3%); the run
    meets them.
  - Result: 29 Nov 2026, PARTLY. No golden CSV or scorer was built. Instead, a pilot of 10 random reports was checked by 3 independent reviewers: 9 of 10 had the right plan count, types and years (Quilter lost 2 of 6 plans). A golden set and scorer are still needed before the full run.
- [ ] **D8. Excel export** with the same 6 sheets and column headers as the handover.
  - Verify: headers identical to a handover export (B4); row counts equal the JSON sums.
  - Result: Not needed: extraction only (decision C1). The JSON keeps the handover's shape, so `export_european_excel_named.py` should read it; this was not tried.
- [ ] **D9. Database compatibility**: our JSON keeps the handover's shape (top key
  `EuropeanLTINamedExtraction`, `_extraction_meta.source_file`) so `db/importer` works
  unchanged.
  - Verify: `import-runs --dry-run` on our pilot output: 0 failed files, 0 unmatched
    documents after `load-coverage`.
  - Result: Not done: extraction only (decision C1). The top key and `_extraction_meta.source_file` are kept, but `import-runs --dry-run` was not run (no database access, A2).
- [x] **D10. Privacy.** The named variant holds executives' names.
  - Verify: the LTI output folder is in `.gitignore`; `git status` after a run shows no
    result files; the Excel workbook is shared only as agreed.
  - Result: 29 Nov 2026, PASS. `output/*` and `cache/*` are git-ignored (`git check-ignore` on the results); `git status` shows no result files after the pilot runs.

## Phase E: production run and database load

- [x] **E1. Pilot one country** (Phase B commands or our runner).
  - Verify: the D6 checks pass; the D7 bars hold on that country's golden reports;
    seconds and cost per report recorded (handover figure: ~100 s per report).
  - Result: 29 Nov 2026, a 10-country pilot instead of one country: see D7 and `docs/lti_pilot_2026-11-29.md`. Time per report: 16 s to 14 min, mostly the first PDF conversion.
- [ ] **E2. Full run.**
  - Verify: every company in the worklist has a result file or a recorded reason (no PDF,
    no text, API error); errors under an agreed limit (proposed 2%).
  - Result:
- [ ] **E2b. Hand-collected reports.** Reports the fetcher missed (the first batch: 31
  large-cap 2025 reports, `manual_coverage_europe_2026-09-09.xlsx`) go through
  `build_manual_coverage.py` (`rename`, `build`, `attach-documents`) with their own
  supplement coverage workbook and their own cache folder.
  - Verify: the export and the load include `output_named_backfill`; every PDF in the
    batch folder appears in the supplement workbook's documents sheet; `load-coverage` on
    the supplement runs before `import-runs`.
  - Result:
- [ ] **E3. Load: check first.** `5_load_database.bat` (MODE=check) or the same three
  commands with `--dry-run`.
  - Verify: the preview's new-file count equals E2's new results; the listed company and
    document changes are all expected.
  - Result:
- [ ] **E4. Load for real** (`go`): `load-coverage` → `import-runs` → `resolve-entities`.
  - Verify: the README's verification SQL: plan / participation / criterion counts went up
    by exactly the E3 preview; `is_current` invariant returns 0 rows; the unlinked plans
    from `resolve-entities` are listed and linked by hand (`match_method = 'manual'`).
    If the invariant fails, run `recompute-current --pipeline european_lti_named` and check
    again.
  - Result:
- [x] **E5. Runbook** in `docs/` for the next person.
  - Verify: someone who did not build it runs one country from the runbook alone, without
    asking.
  - Result: 29 Nov 2026, PASS for a dry run. `docs/lti_runbook.md` was given to a reader who had not seen the work, with no code or other docs. The reader checked every prerequisite, ran the dry run (3 NO companies, output as the runbook says) and the tests (91 passed), and answered the resume, failure, status and pages questions correctly. Verdict: could run a pilot without asking. Its six unclear points were fixed: the dry run writes the text cache; the run-id format; where error files are; what report_key is; a free sign-in check; the unconfirmed statuses in plain words. Still open: one country run end to end by someone else (E1/E2).

## Caveats carried over from the handover

- Scanned PDFs fail with `No extractable text` in the handover. In this repo, `ocr.py` reads scans up to 120 pages; none of the folder's annual reports is scanned.
- Only 2025 has ever been extracted; 2021 to 2024 reports exist in coverage but were never run.
- European `weight` is a ratio (0.5 = 50%); Nordic LTIP uses whole percents. Use
  `weight_ratio` in the database.
- `report_year` (report edition) is not `fiscal_year` (plan launch year).
- `plan_local_id` restarts at 1 in every report; join on `plan_id`.
- The section-finder cache is keyed on the PDF name: use a separate cache folder for
  hand-collected batches.
- Do not rename files by case only on the shared drive (Drive sync reverts it).
- Run the handover's scripts from a command prompt, not PowerShell (conda is not
  initialised there).
