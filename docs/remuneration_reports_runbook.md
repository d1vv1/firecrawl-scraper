# Runbook: an FY2025 remuneration report for every company of a country

*First run: Benelux (BE, NL), 23 November 2026. Repeat it per country or region.*

## Goal

Every company with **Pipeline Run = "required"** in `FY2025_Company_Pipeline_Tracker.xlsx`
gets its FY2025 remuneration report as a PDF in the local reports folder:

```
<LOCAL_REPORTS_DIR>\<Region>\<Country>\Remuneration\<CC>_<Name>_FY2025_Remuneration.pdf
```

`LOCAL_REPORTS_DIR` is the unzipped Google Drive folder "2025 Reports" (the one with
`00_START_HERE.xlsx`), e.g.
`C:\Users\...\Allshares\Reports\Reports\Combined\2025 Reports`.

A company publishes its remuneration report in one of two ways, so there are two steps:

1. **Separately** (its own PDF on the company's website): `extractor.find_rem_reports`
   finds and saves it.
2. **As a section of the annual report**: `extractor.extract_rem_sections` cuts those pages
   out of the annual report already in the folder and saves them as the remuneration PDF.

Always step 1 first, for all companies; step 2 only for the companies step 1 did not
cover. A separate report wins over a section.

## Before you start

- `.env` has `LOCAL_REPORTS_DIR=...` and the usual Firecrawl key (step 1 only).
- Microsoft Edge is installed (step 2 renders ESEF `.xhtml` annual reports to PDF with it,
  headless).
- Run from the `firecrawl-scraper` folder with its `.venv`.
- The laptop stays **open and plugged in** for the whole run (a closed lid sleeps and
  pauses it). Both scripts can be stopped and started again: they skip companies already
  saved and reuse cached searches.

## Step 0: the company list

Build a CSV of the required companies for the country from the tracker (sheet
`Companies`). Columns: `company_name, country_code, isin, lei, website, run_required`.

```python
import csv, openpyxl
TRACKER = r"C:\Users\...\Allshares\Scrapper\Excel_Documents\FY2025_Company_Pipeline_Tracker.xlsx"
REGION = "Benelux"            # or filter on Country, e.g. {"DE", "AT", "CH"}
ws = openpyxl.load_workbook(TRACKER, read_only=True, data_only=True)["Companies"]
rows = ws.iter_rows(values_only=True); head = [str(c or "").strip() for c in next(rows)]
data = [dict(zip(head, r)) for r in rows if r and r[0]]
keep = [d for d in data if str(d.get("Pipeline Run") or "").strip().lower() == "required"
        and d.get("Region") == REGION]
with open(f"{REGION.lower()}_remuneration_input.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["company_name", "country_code", "isin", "lei", "website", "run_required"])
    for d in keep:
        w.writerow([d["Company Name"], d["Country"], d.get("ISIN") or "", d.get("LEI") or "",
                    d.get("Company URL") or "", "Pay Data"])
print(len(keep), "companies")
```

(The tracker has several columns called `Link`; don't rely on them by name.)

To see what the folder already has for these companies (no credits):

```bash
python -m extractor.datapoints <list>.csv --fields pay --dry-run
# first line: "Local reports (...): N companies found on disk (A annual, R remuneration reports)"
```

## Step 1: separately published remuneration reports

```bash
python -m extractor.find_rem_reports <list>.csv --max-run-credits 800
#   [--country BE,NL] [--only id1,id2] [--limit N] [--max-credits-per-company 8] [--year 2025]
```

Per company, skipping those that already have a remuneration report in the folder:

1. website: the list's, else GLEIF + Wikidata (free), else a Firecrawl search (2 credits);
2. the remuneration report on that site, as the pay step finds it (`documents.Library`):
   cached URL lists, a site map, a map search for "remuneration report", the site's
   downloads page (about 2-5 credits; PDFs download free);
3. checks, all needed to save:
   - **year** = FY2025: "Remuneration Report 2025" in the first page or file name, else a
     year in the file name. An upload folder like `/wp-content/uploads/2025/07/` is a
     *publication* date: published in 2025 means the **FY2024** report;
   - **a report, not the policy**: "Remuneration policy" in the title and no
     "remuneration report" -> rejected;
   - **the company's name** (its first or longest word, legal forms left out) in the
     first pages;
   - **a PDF**: a report that is only a web page is listed, not saved.
4. saved into the folder and recorded in `00_ADDITIONS.json` (see "The index" below).

Output: `output/find_rem_<list>.csv` (one row per company: status, website, URL, year,
credits) and `.log`. No AI calls.

Statuses: `saved`, `already local`, `not found`, `wrong year`, `policy, not report`,
`no website`, `web page only`, `name not in document`, `credit cap`, `error`. Everything
except `saved` / `already local` goes to step 2.

Benelux: 182 companies, ~10 saved, ~40 min, ~400 credits.

## Step 2: the remuneration section of the annual report

```bash
python -m extractor.extract_rem_sections <list>.csv --dry-run     # check the page ranges first
python -m extractor.extract_rem_sections <list>.csv               # save
#   [--country BE,NL] [--only ...] [--limit N] [--workers 3]
```

Per company that has an annual report in the folder but still no remuneration report:

1. the annual report as a PDF: a PDF as is; an ESEF `.xhtml`/`.html` rendered with
   headless Edge (cached in `cache/rendered/`; 1-3 min per report, `--workers` at a time);
2. the section's first page, best first:
   - a **heading line** "Remuneration report" (also *Remuneratieverslag*,
     *Bezoldigingsverslag*, *Rapport de rémunération*, *Vergütungsbericht*,
     "Report on remuneration"), not on a contents page: a contents page, or a chapter's own
     contents page, has many lines that are only page numbers
     (`168 / Remuneration report / 171`);
   - else **"remuneration report" near the top of a page** ("I am pleased to introduce our
     2025 remuneration report") -> `title phrase`;
   - else the strongest run of pay pages -> `keywords (check)`: review these;
3. the last page: while the pages carry "Remuneration report" as a running header, else
   while each page still has 4+ pay words (salary, bonus, incentive, pension, fees, CEO,
   *beloning*, *vergoeding*, *rémunération*, ...; one weak page allowed); at most 60 pages;
4. those pages saved as the company's `..._FY2025_Remuneration.pdf` and recorded in
   `00_ADDITIONS.json` with `came_from` = "section of <annual report>, pages a-b".

Output: `output/extract_rem_<list>.csv` (status, annual report, pages, how) and `.log`.
No credits, no AI calls.

Check by hand: every `keywords (check)` row, `saved (check)` rows, and a sample of the
others (open the PDF: does it start at the remuneration report and stop after it?).
Ranges can run a few pages long into governance text (ABN AMRO: 3 extra pages); that is
acceptable.

## Step 3: what is still missing

Companies with neither a separate report nor a section:

- **no annual report in the folder** (on the Drive's Missing sheet, e.g. Umicore, Azelis,
  ING): find the FY2025 annual report on the web first (the scraper's report search, or
  by hand), add it, then run step 2 for them;
- **no section in the annual report**, and step 1 found only an older year or a policy
  (e.g. Ageas): the report is published separately but not found; look on the company's
  investor/governance page by hand, save it with the naming above, and add it with
  `report_library.add_report(...)`;
- **small companies** with no remuneration report at all (e.g. Almunda Pro): note it.

### Step 3 tools (added after the Benelux run)

```bash
# no annual report in the folder: fetch the FY2025 ESEF filing from filings.xbrl.org by LEI (free)
python -m extractor.extract_rem_sections <list>.csv --only id1,id2 --fetch-annual
# ... and if there is no ESEF filing of the year, look on the company's website (credits)
python -m extractor.extract_rem_sections <list>.csv --only id1,id2 --fetch-annual-web --max-credits-per-company 10
```

- Belgian filings on filings.xbrl.org lag (Azelis, Elia, Fagron, Umicore only had FY2024
  in Nov 2026); Dutch ones were there.
- Edge renders nothing for a few ESEF files (Banijay, Basic-Fit): the script then reads
  the file's text and saves the section as a text-only PDF, marked "check".
- A remuneration report published only as a web page (Basic-Fit) can be printed to PDF
  with Edge (`msedge --headless=new --print-to-pdf=out.pdf <url>`) and added with
  `report_library.add_report`.
- Try the obvious URL: a company's 2024 report URL with 2025 (Eurocommercial).

### Review before you call it done

Check every extracted file that is 1-2 pages, starts on a contents page, has few pay
words per page, or is marked `title phrase` / `keywords (check)`. In Benelux the wrong
ones were: a single page found by the title phrase (Eurocommercial, Fagron), a range
starting on the annual report's contents page (ING), and a two-column report whose
rendered text is out of order (Kinepolis). Fix by hand: find the pay pages
(`extract_rem_sections.page_scores`), cut them out, and replace the row with
`report_library.add_report` (same `file_name` replaces it). Also open a sample of the
step 1 PDFs: in Benelux 4 of 11 were wrong before the year/policy/company checks were
tightened (Randstad FY2024, Bekaert FY2024, Spadel policy, Wereldhave Belgium = parent's
report).

UK (24 Nov 2026): step 2 only (the directors' remuneration report is part of the annual
report), then `--fetch-annual` for the companies with none, then the web search
(`--fetch-annual-web`; step 1 for those with no section). 440 of 468 (94%), ~50 credits.
Lessons:
- The web search's "annual report" can be the next year's (Pensana: "2026 Annual Report,
  year ended 30 June 2026"); the cover's "year ended ..." is now checked. A UK
  committee's *terms of reference* is not a report (Acceler8); now rejected.
- HSBC's Drive file is the Chinese edition: the English ESEF filing
  (`esef.latest_annual_filing(lei, 2025)`) had the section.
- UK headings: "Directors’ remuneration report" (curly apostrophe), "Annual report on
  remuneration", "Report on directors’ remuneration", "Report of the Remuneration
  Committee", "Remuneration Committee report" (all in `HEADING` now).
- A "title phrase" match loses to a run of pay pages twice as strong (Aston Martin's
  report has no text heading; the phrase was on a governance page).
- Non-December year ends: FY2025 = the year *ending* in 2025 (Vodafone to March 2025);
  `--fetch-annual` picks the filing of that year, not the newest.
- MuPDF "stack overflow" copying pages from big PDFs (Barclays, Bunzl): retried without
  links/annotations.
- Re-check after changing the rules: `output/uk_recompute.py [--apply]` recomputes every
  extracted section and replaces the changed ones; `output/set_rem_pages.py <file> a b`
  sets a range by hand.
- Drive files can be wrong: ASA International's PDF is WISeKey's report (its `.xhtml` is
  right), HSBC's is the Chinese edition, ProCook's is the 2026 report. Check that each
  section names its company (`find_rem_reports.names_company`).
- A side menu with page numbers on every page makes every page look like a contents page
  (Greggs): no section found; set by hand.

Benelux result (24 Nov 2026): 166 of 182 (91%): 156 sections, 9 separate from the web,
1 separate in the Drive; 16 missing (8 small companies with no remuneration section, Ageas
(separate report not found), 7 with no FY2025 annual report found). Coverage file:
`Reports/benelux_remuneration_coverage.csv`.

## The index (JSON)

- `00_START_HERE.xlsx` (from the Drive) is the original index. Reports added later are in
  **`00_ADDITIONS.json`** next to it (same columns, plus `came_from`, `added_by`,
  `added_at`); never edit the xlsx for this.
- `extractor/report_library.py` converts xlsx + additions to
  `cache/local_reports_index.json` and rebuilds it whenever either changes (or with
  `python -m extractor.report_library --rebuild-json`). The stand-alone copy in
  `Reports/report_retriever/` reads the same additions file.
- Check a company: `python -m extractor.report_library -c "ASML" -k NL --type Remuneration`.
- The collector (`extractor.datapoints`) then reads these remuneration PDFs from disk
  instead of searching for them.

## What to expect per country

| Market | How remuneration reports are usually published | Expect |
|---|---|---|
| UK (GB), IE | Directors' remuneration report inside the annual report | step 2 for almost all |
| Netherlands, Belgium | Section of the annual report (NL: *remuneratieverslag*; BE: in the corporate governance statement); some large caps also publish it separately | step 1 ~5%, step 2 the rest |
| Germany, Austria, Switzerland | Separate *Vergütungsbericht* (DE/AT: required as a separate report) | step 1 for most |
| Nordics | Separate remuneration report for the AGM | step 1 for most |
| Southern Europe | Separate (IT: *Relazione sulla remunerazione*; ES: *IAR*, CNMV form) | step 1 for most; add the local words to the search if needed |

Before a new language, check that `extract_rem_sections.HEADING`/`KEYWORDS` and
`find_rem_reports.REM`/`REPORT` include its words (e.g. Italian *relazione sulla
remunerazione*, Spanish *informe de remuneraciones*, Swedish *ersättningsrapport*,
Norwegian *godtgjørelsesrapport*, Danish *vederlagsrapport*, Finnish *palkitsemisraportti*).

## Lessons from the first run

- A URL's year is often its upload date, not the report year (Alumexx).
- Many sites link the remuneration **policy** more prominently than the report (Exor,
  Vopak, Barco).
- A company's name may be written differently in the tracker and the folder ("S.A." vs
  "SA", "O.N." listing tags); `report_library.norm_name` handles these.
- ESEF `.xhtml` files have no common page structure, so they are rendered to PDF first,
  then cut by page.
- Run step 1 for every company before step 2, so a separate report is never replaced by
  a section.

## DACH run (DE, AT, CH), 24 Nov 2026

Result: 344 of 374 tracker rows (92%): DE 118/137, AT 46/48, CH 180/189. 189 were already on
disk, 46 from step 1 + its second pass, 12 cut from local annual reports, 97 from links found by
research agents and saved after the same checks. 685 Firecrawl credits. Missing list with reasons:
`Reports/dach_remuneration_missing.csv`; per company: `Reports/dach_remuneration_coverage.csv`.

New in the code:
- `find_rem_reports --deep N`: the second pass (up to N candidates, cached site maps, local map
  searches `LOCAL_SEARCH`, a governance page's links; URLs dated before the year skipped).
- German/French/Italian words (Vergütungsbericht, Bericht über die Vergütung, Compensation
  Report, Rapport de rémunération, Rapporto sulla retribuzione), policy words (Vergütungssystem,
  -politik, -richtlinie, -reglement, -grundsätze), applied-year phrases (§162 "im Geschäftsjahr
  2025 gewährte und geschuldete Vergütung", "für das Geschäftsjahr 2025", exercice/esercizio).
- HV/AGM years: `/hauptversammlung-2026/`, `/annual-meeting/2025/`, `HV2026_...pdf` = the year
  before. Split years (2024/25) count by end year, or must match the local annual report's.
- `not_report`: AGM voting brochures, booklets, proxy-adviser letters are rejected.
- `report_library`: German listing tags and share classes (ST, VZO, Vz, Vorzüge, PS, N, I, INH.ON,
  VINK.NA., EO 5), Aktiengesellschaft, Co.KGaA, Bär/Baer, abbreviated last words (ELEKTRO.);
  `remove_report()` drops a wrongly saved file and its additions row.

Lessons:
- Germany/Austria: most gaps were real (insolvent, postponed 2025 accounts, listed after FY2025).
  The tracker's names ("LUFTHANSA AG VNA O.N.") break the website search: fill websites first.
- Switzerland: half the open companies had neither a separate PDF the site search could find nor
  a local annual report. The reports live on report sites (report.<co>.com/2025/...) or as
  chapters of the annual report PDF. Research agents (no credits) found 85 of 91; each link was
  then saved with the year/policy/name checks and, for annual reports, a page range.
- Running headers that list every chapter ("... Compensation Report ... Financial Report") fool
  the heading search (Idorsia, Metall Zug, Lufthansa): check every step-2 range by hand.
- Some PDFs have no text layer (CA Immo, Villeroy & Boch): confirm from the cover image; they
  need OCR before pay extraction.
- Still blocked for scripts (save by hand in a browser): Uniper, Barry Callebaut, Logitech,
  Molecular Partners, Ypsomed (official copy), C Capital (Google Drive link).
