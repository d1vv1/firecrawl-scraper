# LTI extraction runbook

`python -m extractor.lti` reads the **long-term incentive (LTI) plans** of the companies
in the company list from their FY2025 reports in the local "2025 Reports" folder. It
gives one JSON per company, in the shape the LTI_data_extractor handover produced:

- **Plan Structure**: one row per plan or yearly tranche.
- **Participation**: one row per named person or group, per plan.
- **Performance Criteria**: one row per metric, per plan.
- **Source quotes** and **attention flags**.

It covers extraction only. The handover's Excel export and database loader are not part
of this repo.

Commands are for PowerShell in the repo folder, using the repo's virtual environment.

## 1. Before the first run

1. **Python**: the repo's `.venv`. If it is missing:
   ```powershell
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
2. **`.env`** in the repo folder (copy `.env.example`), with:
   ```
   LLM_PROVIDER=vertex
   VERTEX_PROJECT=<the GCP project with Vertex AI>
   VERTEX_LOCATION=global
   VERTEX_MODEL=google/gemini-2.5-flash
   LOCAL_REPORTS_DIR=<the unzipped "2025 Reports" folder, the one with 00_START_HERE.xlsx>
   ```
   The model tiers are optional; `docs/model_routing.md` explains them. Left empty, the
   deep model is `google/gemini-3.1-pro-preview`.
3. **Google sign-in** (Vertex has no API key):
   ```powershell
   gcloud auth application-default login
   ```
   To check the sign-in later without spending anything, print a token. It should print a
   long string, not an error:
   ```powershell
   gcloud auth application-default print-access-token
   ```
   The dry run below never contacts Vertex. A wrong `VERTEX_PROJECT` therefore shows up
   only on the first real run, which then stops with `STOPPED` (section 2). Try one
   company first (`--only <company_id>`).
4. **The company list**: `../fy2025_pipeline_required.csv`, next to the repo folder. It
   needs `company_id`, `company_name`, `country` (ISO-2) and `lei` (may be empty). Use
   another list with `--companies <file>`.
5. **Check it all without spending anything.** A dry run finds the reports, reads them
   and picks the pages by keyword. It asks no AI and writes no results. It does fill the
   text cache in `cache/`, which later runs reuse:
   ```powershell
   .venv\Scripts\python -m extractor.lti --countries SE --limit 5 --dry-run
   ```
   Expect:
   - a line `N companies; annual report on disk for N, remuneration report for N ...`;
   - one `dry_run` line per company, with the pages picked;
   - an estimate of the prompt tokens.

   It also prints `run <id>: N to do` and `statuses: dry_run N`, plus INFO lines while
   PDFs are converted. A `FutureWarning` about `fitz` is harmless.

   A report read for the first time is converted to text, which can take a few minutes
   for a 300-page PDF. The text is cached, so the next run is fast.

## 2. Running

```powershell
# a pilot: these companies only (company_ids from the list), a named run folder
.venv\Scripts\python -m extractor.lti --only quilter-plc-4ecfc996,krones-ag-1692b3ae --run-id pilot-1

# one country, three reports at a time
.venv\Scripts\python -m extractor.lti --countries DE --workers 3 --run-id de-2025

# the whole list
.venv\Scripts\python -m extractor.lti --workers 4 --run-id full-2025
```

| Option | What it does |
|---|---|
| `--run-id ID` | The run folder `output/lti/ID/`. Run the same command again to **resume**: companies already done are skipped. Without it, every run starts a new folder named `<date>-<time>_<variant>` (e.g. `20261129-0254_named`); pass that whole name to `--run-id` to resume it. |
| `--only`, `--countries`, `--limit` | Which companies from the list. |
| `--workers N` | Reports read in parallel. 3–4 is safe for Vertex quotas. |
| `--variant named` / `anonymised` | `named` (the default, as the handover ran it) keeps participants' names. `anonymised` keeps groups only. |
| `--retry-failed` | Asks again for the companies that failed (an `*.error.json`). |
| `--force` | Does every company again. AI answers come from the cache unless something changed, so this is free. |
| `--model M` | One model for every question of the run, with no move to the deep model. |
| `--no-escalate` | Never asks the deep model. |
| `--no-llm-locator` | Picks pages by keyword only, or reads the whole report. |
| `--dry-run` | As above: no AI, nothing written. |

**What happens for each company:**

1. **Find the reports.** The company's annual report is found in the local folder (by
   LEI, then by name), along with its remuneration report if there is one.
2. **Pick the LTI pages** (`extractor/lti_sections.py`). Pages are scored against keywords
   in 16 languages. If no page scores well enough, one AI call reads a one-line digest of
   every page and picks the ranges. If that also finds nothing, the whole report is read
   (up to 500,000 characters).
3. **Extract.** One AI call returns the three tables, with the handover's schema and
   instruction (`extractor/lti_schema.py`).
4. **Check** the answer (`extractor/lti_checks.py`). The **deep model is asked once** when:
   - no plan was found (the handover's Pro fallback), or
   - an error-level check fails.
5. **Fall back to the remuneration report.** When the annual report gives no real plan
   (none, or only a "No LTIP" row), the company's remuneration report is read the same
   way. The answer with plans is kept. When both say "No LTIP", the remuneration report's
   answer is kept.

Every AI answer is cached by its exact request in `cache/lti_*.json`, so a re-run asks
nothing again. If the run stops with
`STOPPED: 5 AI calls failed in a row`, the Google sign-in has usually expired. Run
`gcloud auth application-default login`, then the same command with `--retry-failed`.

## 3. Output (`output/lti/<run_id>/`)

**`companies/<company_id>.json`** has three keys:

- `EuropeanLTINamedExtraction` (`EuropeanLTIExtraction` for the anonymised variant): the
  three tables, plus `source_quotes` and `attention_flags`.
- `_extraction_meta`:
  - the handover's fields: `schema_version`, `model`, `pro_fallback_used`,
    `pro_confirmed_empty`, `company`, `year`, `language`, `source_file`, `selection`
    (the pages read and how they were picked), `elapsed_seconds`;
  - this repo's fields: `source` (annual or remuneration), `other_source` (the other
    report's answer, in short), `route` (which model answered and why it moved up), and
    the token counts.
- `_checks`: every flag, with its table, row and field.

**`summary.csv`** has one row per company. Its `status` column:

| status | Meaning | Asked again on resume? |
|---|---|---|
| `ok` | at least one plan (or a "No LTIP" row), no error-level check | no |
| `ok_with_errors` | the deep model's answer, which still has error-level flags | no: review it |
| `no_plans` | not even a "No LTIP" row, after the deep model | no |
| `no_plans_unconfirmed`, `check_errors_unconfirmed` | the standard model's answer had no plan or failed a check, and the deep model was not asked yet: either the run had `--no-escalate` or `--model`, or the company's one deep call had already gone to its annual report before its remuneration report was read | yes: the next run asks the deep model only |
| `no_report` | no annual and no remuneration report in the folder | no |
| `no_text` | the report has no text, for example a scan over 120 pages | no |
| `duplicate_of:<id>` | same annual report as another company (share classes) | no |
| `error` | the run failed for this company; see `companies/<company_id>.error.json` in the run folder | with `--retry-failed` |

Other `summary.csv` columns: `source`, `plans` / `participation` / `criteria` (row
counts), `errors` / `warnings` / `flags` (the checks), `model`, `moved_up`, tokens,
`seconds`.

**`run.json`** records the request: variant, schema version, models, the company list,
the commit, the start and end times, and the status counts.

**Privacy.** The named variant's files hold executives' names. `output/` and `cache/` are
ignored by git. Do not commit or share them except as agreed.

## 4. Reviewing a run

1. **Read `summary.csv`.** Start with the `error`, `ok_with_errors` and `*_unconfirmed`
   rows.
2. **For a doubtful company:**
   - Open its JSON.
   - Read `_extraction_meta.selection` (which pages were read) and the pages themselves,
     in `cache/lti/<report_key>/sections.md`. `<report_key>` is the value of
     `_extraction_meta.report_key` in the company's JSON, e.g. `pdf_c60a5f6150a322c6`.
     The report not used has its own key under `_extraction_meta.other_source.report_key`.
   - The whole report text is in `cache/<report_key>.md`.
3. **"No LTIP" answers.** Look at their quote in `source_quotes` (field `plans.plan_type`).
   An explicit statement ("no long-term incentive programmes") is solid. A quote about
   something else means the answer was inferred.
4. **Warnings.** `quote_not_in_text` is common: about 5% of quotes are table cells joined
   or sentences stitched with "...". The other warnings point at a field to check by hand:
   currency, date format or order, a period given next to its dates, the plan year.

## 5. What to expect (pilot, 29 Nov 2026)

`docs/lti_pilot_2026-11-29.md` has the full results.

- **Accuracy:** 10 random reports were checked by hand. 9 had the right plans, types and
  years. Quilter lost 2 of 6 plans from a 262,000-character input.
- **Time:** 16 s to 14 min per report. Most of it is the first PDF-to-text conversion,
  which is cached; after that, about 15 s to 3 min.
- **Tokens:** roughly 10,000–75,000 prompt tokens per report, plus up to about 46,000
  output tokens for a report with many plans. Multiply by your Vertex prices to get a cost;
  a dry run's token estimate covers the main call only.
- **No plans:** 6 of the 10 had none. The remuneration-report fallback turned their
  answers from inferred into quoted statements.

**Known limits:**
- **Long inputs:** a report over about 200,000 characters of LTI pages can lose plans,
  and no check catches a missed plan.
- **Negative statements:** the page finder can miss a page that says there is no plan,
  for example one in the share-capital note.
- **Scanned reports:** none of the 1,926 annual-report PDFs in the folder is scanned. A
  scan of up to 120 pages would be read by `extractor/ocr.py`; longer scans give `no_text`.
- **Fiscal year:** reports are paired by the folder's FY2025 label. A company with a
  split financial year can have its annual and remuneration reports cover different
  years (Kapsch).

## 6. Tests

```powershell
$env:PYTHONPATH="."; .venv\Scripts\python -m pytest tests/test_lti_schema.py tests/test_lti_sections.py tests/test_lti_checks.py tests/test_lti.py tests/test_models.py -q
```

They make no network calls; the AI is faked. `tests/test_lti_schema.py` fails if the schema
or instruction drifts from the handover's.
