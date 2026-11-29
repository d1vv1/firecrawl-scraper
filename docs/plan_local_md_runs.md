# Plan: local runs from the .md files (no Firecrawl use, Firecrawl code kept)

*Implementation checkpoint: 30 Nov 2026. See current run notes in the change summary.*

## What the user wants

- The **Firecrawl integration stays in the code, unchanged**. It is only not *used* now.
- The **scripts** (`scripts/run_fy2025.ps1`, `scripts/test_one_company.ps1`) run every mode
  locally: official APIs first, then the reports in `LOCAL_REPORTS_DIR`
  (`...\Reports\Reports\Combined\2025 Reports`), read from their **.md files** only.
- A company with no report, or no .md for the report a mode needs, is **not run**; it goes to a
  review file to look at later (no web search: those reports were already looked for).
- Direct `python -m extractor...` commands keep today's behaviour unless the new switch is given.

The last step (run results → CDP's Excel template `CDP_data.xlsx`, value checks, pay ranges, the
push) must keep working on the .md-based results: see **`docs/cdp_conversion_context.md`**.

## What is already there (checked 29 Nov)

| Block | Where | Use |
|---|---|---|
| Report retriever | `extractor/report_library.py`: `local_reports()`, `attach()`, `ReportRetriever.markdown(report)` | finds the exact annual / remuneration report, and its .md (`00_MD_INDEX.json`) |
| APIs first | `datapoints.collect()`: `from_apis` runs before the report's AI pass; the AI is asked only what the APIs left empty | nothing to change |
| API-only selection | `fields.API_FIELDS`, `fields.needs_report()` | a company asking only API fields opens no report |
| Targeted company runs | `extractor/company_targets.py`: `run1_api`, `run2_report`, `push_only`, **`find_report`** (no annual report on disk) | builds the per-company `fields` inputs; `find_report` is part of the review file |
| Per-company roles / fields | `pay_roles.read_companies` + `company_request` (`roles`, `fields` columns, CSV or Excel) | unchanged |
| Pay / LTI / STI report reading | one function: `pay_roles.read_origin(report)` (PDF via `pay_from_pdf.pdf_origin`, xhtml/html via `from_reports.read_pages`) | where .md-only reading goes in |
| Company data report reading | `from_reports.read_pages` (supplied/local files), `pay_from_pdf.pdf_origin` (pay PDFs) | same |
| Web switches today | `datapoints --no-docs` (no web documents), `--pipeline-credits`, `--max-run-credits`; local reports attached as `file:` links | use them from the scripts |

Coverage (required list, 1,496 companies): annual report on disk 1,441 (1,388 with .md, 53 without:
41 PDF, 11 xhtml, 1 html); remuneration report 1,389 (all with .md); 35 companies with no report.
Dry run today: 1,440 companies read the local report; 54 would search the web; the web document
step is planned for all (~15,000 credits worst case) unless `--no-docs`.

## Changes (small, additive; no code removed)

1. **One switch for .md-only reading**, e.g. env `REPORTS_MD_ONLY=1` (set by the scripts) or
   `--md-only` on the runners. In `pay_roles.read_origin` and in `from_reports.read_pages` /
   `pay_from_pdf.pdf_origin`: when the file is in `LOCAL_REPORTS_DIR` and the switch is on, read
   `ReportRetriever.markdown()` (`scraper.markdown_to_pages`, page markers `<!-- page N -->`);
   keep the PDF path as the origin's link and page-image source. No .md: raise a clear
   `NoMarkdown` (switch off: today's conversion, unchanged).
2. **One switch for no web use in company data**, e.g. `datapoints --local-only`: implies
   `--no-docs`, skips the report search (`process_company` / `use_as_report`) for companies with no
   local report, never creates a `FirecrawlClient`. The Firecrawl code paths stay as they are,
   only not entered. Dry run then shows 0 credits.
3. **Review file** written by every runner with the switch on:
   `output/<mode>/<run>/not_run_review.csv` (and one combined `output/not_run_review.xlsx` from
   the script): company_id, name, country, mode, reason (`no annual report`, `no remuneration
   report`, `no .md for <file>`), the file found if any. `pay_roles` already has the status
   `no_local_report` (note `annual_only:<file>`); add `no_md`. `company_targets`' `find_report`
   rows join the same file.
4. **Scripts** pass the switches on every step (`company-*`, `pay-*`, `lti-*`, `sti-*`,
   `test_one_company.ps1`) and print where the review file is. `pay-annual` keeps reading the
   annual report's .md for companies with only an annual report.
5. **Docs, templates, diagrams, zip**: "Web & APIs" box becomes "APIs (Firecrawl off)"; guides
   say runs are local and .md-only; the zip is rebuilt.

## The process for one company (APIs, then the .md)

```
your list row (company_id, name, country, lei, fields / roles)
  │
  1. APIs (company data only; free, cached a week)
  │    GLEIF → lei, legal_name, other_names, business_id, country_code, head_office_city, ultimate_parent, ISINs
  │    FIRDS + OpenFIGI → isin, ticker, exchange, exchange_segment, listing_status
  │    registers (NO Brønnøysund, GB Companies House, FI PRH), SEC EDGAR → their extra fields
  │    → a field an API answered is final: the AI is not asked for it
  │    → a row asking only API fields stops here (no report opened)
  │
  2. retriever (report_library.local_reports): the exact annual and remuneration report on disk
  │    none found → review file ("no annual report" / "no remuneration report"), mode skipped
  │
  3. its .md (ReportRetriever.markdown, 00_MD_INDEX.json)
  │    no .md → review file ("no .md for <file>"), mode skipped
  │
  4. the AI reads the .md, only for what is still open
  │    company data: the fields the APIs left empty (and the list's `fields`)
  │    pay: the list's `roles` / `fields` (or the required roles); LTI, STI: the plans
  │
  5. checks (in the run, then pay_values / ranges), then the CDP workbook
```

No step uses Firecrawl or the web (except the APIs in step 1).

## Changes to the guide zip (`output/runpack/FY2025_extraction_guide_<date>.zip`)

| File in the zip | Change |
|---|---|
| `START_HERE.md` (docs/step_by_step.md) | setup: no `FIRECRAWL_API_KEY` needed; say runs are APIs + local .md only; section B: what CHECK / "no .md" means; new section "Review file": where `not_run_review.csv` / `.xlsx` is and what to do with it |
| `modes_and_scripts.md` | each mode's "Reads" column: the report's .md via the retriever (APIs first for company data); a row for the review file; script options: the switches the scripts now pass; the process above |
| `run_commands.md` | company steps: no credits, no `--doc-credits`; after each step "Then check": the review file; remove "costs Firecrawl credits" lines |
| `extraction_guide.md` | section 3 "How the reports are read": .md-only instead of "the runners do not read the .md files"; decision R1 answered (use the .md); Firecrawl kept but unused |
| `diagrams/process.png` (+ .html) | Extract cards: "APIs → .md" ; add the review file as an output of Prepare/Extract (e.g. a "Review list" card in the YOU lane at step 04) |
| `diagrams/architecture.png` (+ .html) | "Web & APIs" box → "APIs" (GLEIF · FIRDS · registers); Firecrawl shown as off (dashed, "not used") or removed from the picture; Reports Folder box: "PDF · xhtml · .md (read)" |
| `templates/README.md` | the `fields` note: API fields are answered first; a row with only API fields opens no report |
| `templates/companies_*.xlsx` | "How to fill" sheet: one line on the review file; no column changes |
| `scripts/run_fy2025.ps1`, `scripts/test_one_company.ps1` | the new versions (switches on every step; prints the review file path) |
| `cdp/*` | no change |

Rebuild the zip the same way (docs, diagrams .png + .html, templates, scripts, cdp; no Python code).

## Checks before calling it done

- Dry run of the required list through the scripts: 0 Firecrawl credits; the review file lists
  the 35 no-report companies and the 53 annual reports without .md.
- `test_one_company.ps1` on Aalberts (dry, then `-Real` for pay): reads the .md (the run's
  `report_key` starts `md_`); answers come from the cache where the .md is the runner's own
  conversion (1,921 of the 2,815 .md have `cache_name`).
- Pay golden sample before/after on a few companies whose .md came from another converter (pay
  table checks were tuned on our own conversion).
- `pytest tests -q`: only the 2 known failures.

## Open (decide when building)

- The 53 annual reports without .md: listed for review (default), or converted once locally and
  their .md added to the folder.
- ESEF XBRL tags from filings.xbrl.org (revenue, total assets): an official API like GLEIF; keep
  (default) or switch off with the web.
