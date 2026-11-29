# Runbook: an FY2025 annual report for every required company

*First run: DACH (AT, DE, CH), 25 November 2026. Southern Europe has its own driver
(`output/fetch_annual_se.py`), and so do the Nordics, UK and Benelux (`output/fetch_annual_nub.py`).
Both call the same two fetchers.*

## Goal

Every required company (the region's `../../Reports/<region>_remuneration_input.csv`) has its
FY2025 annual report in the local reports folder:

```
<LOCAL_REPORTS_DIR>\<Region>\<Country>\Annual\<CC>_<Name>_FY2025_Annual.<pdf|xhtml>
```

**FY2025 = the financial year that ends in 2025.** A year to 31 March 2026 is FY2026, even when
the company calls it "2025/26". Its file must never be saved as FY2025 (Pensana, ProCook).

## The driver

`extractor/fetch_annual_reports.py` for one company list. For each company:

1. **An annual report already on disk?** `report_library.local_reports(...)["Annual"]`. It counts
   only when it is FY2025: the index's `period_end`, else the year its cover names
   (`fetch_annual_reports.cover_year`: "year ended 31 March 2026", "Annual Report 2025",
   "Geschäftsbericht 2024/25", "2025 Annual report"). A report of another year is reported as
   `not FY2025 on disk` and **left alone**: its file is already named FY2025, so a fetched one
   would land on top of it. Decide those by hand.
2. **ESEF (free).** `extract_rem_sections.fetch_esef_annual`: the FY2025 filing from
   filings.xbrl.org by LEI (the list's, else GLEIF's), the English one when a period has several
   languages. Saved as `..._FY2025_Annual.xhtml`. **Not in that index:** Switzerland (not EU), and
   most German companies (Germany files with the Unternehmensregister, not filings.xbrl.org).
3. **Website (Firecrawl credits), only with `--web`.** `extract_rem_sections.fetch_web_annual`:
   the collector's annual-report search on the company's website. A PDF whose cover says another
   "year ended" is refused. Saved as `..._FY2025_Annual.pdf`.

Every save goes through `rl.add_report` (the lock on `00_ADDITIONS.json`; other sessions write it too).

```
cd firecrawl-scraper
$env:PYTHONPATH="."; $env:PYTHONIOENCODING="utf-8"
.venv\Scripts\python.exe -m extractor.fetch_annual_reports ..\..\Reports\dach_remuneration_input.csv --dry-run
.venv\Scripts\python.exe -m extractor.fetch_annual_reports ..\..\Reports\dach_remuneration_input.csv --out output\fetch_annual_dach_esef.csv
# only after the credits are approved:
.venv\Scripts\python.exe -m extractor.fetch_annual_reports ..\..\Reports\dach_remuneration_input.csv --web --max-credits-per-company 10 --max-run-credits 1500 --out output\fetch_annual_dach_web.csv
```

Options: `--country AT,DE`, `--only id1,id2`, `--limit N`, `--dry-run` (lists who would be
fetched; no network), `--web`, `--max-credits-per-company` (default 10), `--max-run-credits`
(stops starting web searches once spent; threads may overshoot by one company each),
`--no-cover-check`, `--workers` (default 4), `--out`. One CSV row per company: `status`
(`already local`, `fetched (ESEF)`, `fetched (web)`, `not found`, `not FY2025 on disk`, `error`),
`note`, `saved_as`, `credits`.

**filings.xbrl.org rate-limits (HTTP 429)** when several runs query it at once. The driver waits
60/120/180 s and tries again; rerun the companies still marked `error` with `--only` and `--workers 1`.

## Checks and coverage

- `output/annual_fy_check.py [region ...]` (default dach): the year of every annual report on disk
  for the required companies -> `output/annual_fy_check.csv` (`ok`, `unknown`, `not FY2025 (y)`).
- `output/annual_coverage.py [region ...]` (default dach): one row per required company ->
  `../../Reports/<region>_annual_coverage.csv` (source Drive / ESEF / web / not FY2025 / MISSING,
  with the reason), and the table required / FY2025 annual / other year / missing / remuneration.

## DACH, 25 November 2026

**Year check of the 88 on disk** (`output/annual_fy_check.py dach`): 3 are FY2026 and left alone,
11 have no readable year on the cover (counted as FY2025, marked "year not checked" in the coverage
file):

| company | file on disk | covers |
|---|---|---|
| Gurktaler AG (AT) | AT_Gurktaler-AG_FY2025_Annual.pdf | Geschäftsbericht 2025/26 |
| Electrovac AG (DE) | DE_Electrovac-AG_FY2025_Annual.pdf | year to 31 March 2026 |
| LEM Holding SA (CH) | CH_LEM-Holding-SA_FY2025_Annual.pdf | Annual Report 2025/2026 (to March 2026) |

**ESEF pass** (`output/fetch_annual_dach_esef.csv`, then the 137 rate-limited companies again with
`--workers 1`: `output/fetch_annual_dach_esef_retry.csv`): 33 fetched (32 AT, 1 CH), 0 credits.
25 of the 33 are the German-language filing: those Austrian companies filed no English one.
Germany: no FY2025 filing in the index for any of the 106 missing; Switzerland: none (not EU).

| | required | FY2025 annual | other year | missing | remuneration |
|---|---|---|---|---|---|
| before (25 Nov) | 373 | 88 | (not checked) | 285 | 344 |
| after ESEF | 373 | 118 | 3 | 252 | 344 |

Missing: CH 144, DE 106, AT 2. 230 of the 252 have their remuneration report on disk.
Per company: `../../Reports/dach_annual_coverage.csv`.

**Web pass** (approved cap 1,000 credits; 280 spent). A first try (`output/fetch_annual_dach_web.csv`)
found nothing for its first 4 companies: the search read only 2 documents per type and ranked the
landing pages above the report PDF. Fixed (`Library(max_docs=4)` for the annual-report fetch, a
current-year annual-report PDF ranks first), then a 25-company pilot (`_web_pilot.csv`), the rest
(`_web2.csv`), and the 89 that failed on a network drop (`_web3.csv`):

| run | fetched | not found | network errors | credits |
|---|---|---|---|---|
| first try + pilot | 15 | 10 | – | 30 |
| main pass | 57 | 82 | 89 | 190 |
| rerun of the 89 | 51 | 38 | 0 | 60 |

The first-try-and-pilot row counts BMW, whose save was removed. Every web save was checked
(`output/check_web_saves.py <fetch csv>`: pages, size, cover year, first words). Wrong ones:

- **BMW: "BMW Finance N.V. Annual Report 2025"** (financing subsidiary). Removed with
  `rl.remove_report`; `fetch_web_annual` now refuses a cover that names a financing subsidiary.
- **FY2026, still on disk:** Barry Callebaut ("Annual Report 25 26", to August 2026), Carlo Gavazzi
  (2025/26), Klingelnberg (2025/26), Burckhardt Compression and Landis+Gyr (both call the year to
  31 March 2026 "FY 2025"). `fetch_web_annual` now refuses a cover whose title year (including
  "2025/26" and "25 26") is not FY2025. Start-year labels like Burckhardt's still pass: check by hand.
- **Wrong company, still on disk:** EFG International (got EFG Bank AG), Wüstenrot & Württembergische
  (Allgemeine Rentenanstalt Pensionskasse AG), Jungfraubahn (Berner Oberland-Bahnen AG), Valiant
  Holding (Valiant Communications Ltd., unrelated).
- **Partial, kept:** medmix (86 pages) and VAT Group (58 pages): only the financial-statements part.

These are listed in `output/annual_coverage.py` `BY_HAND`.

**Year check of every DACH annual and remuneration report on disk** (`output/dach_report_years.py`,
reusing `nub_annual_years.fy_of`; then `output/dach_2026_ends.py` for non-December 2026 period
ends; every flag read by hand). Wrong, besides the web saves above (nothing replaced or deleted):

| type | FY2026 | FY2024 |
|---|---|---|
| Annual | Gurktaler, Electrovac, LEM | |
| Remuneration | AGRANA, AT&S, DO & CO, Kapsch, voestalpine, Gurktaler, LEM, Klingelnberg, Landis+Gyr, Dottikon | Kardex |

The checker flags 19 more remuneration reports that are FY2025 (they cite last year's vote or next
year's targets), e.g. Alcon, Swiss Re, Accelleron, Valiant, Xlife; and Züblin's "2024/25" ends
March 2025 = FY2025. AGRANA, voestalpine and Kapsch: the annual report on disk is FY2025 but the
remuneration report is FY2026. No readable year: CA Immobilien and Villeroy & Boch remuneration (image
PDFs), Flughafen Wien remuneration (a saved web page).

| | required | FY2025 annual | other year / wrong company | missing | remuneration |
|---|---|---|---|---|---|
| before (25 Nov) | 373 | 88 | (not checked) | 285 | 344 |
| after ESEF | 373 | 118 | 3 | 252 | 344 |
| after web | 373 | 232 | 12 (8 + 4) | 129 | 344 |
| 9 wrong web saves removed (user OK) | 373 | 232 | 3 | 138 | 344 |
| after links + search | 373 | 284 | 3 | 86 | 344 |

**Links found by hand** (`--urls output/dach_hand_urls.csv`, 0 credits): 16 of 18 saved: the 9 removed
above (the right report; for March/August year ends the 2024/25 one), BMW Group Report 2025, and the
8 with no website (adidas, Volkswagen, CTS Eventim, KSB, Groupe Minoteries, LLB). `skip_year_check=yes`
for Burckhardt and Landis+Gyr ('Annual Report 2024' = year to March 2025), EFG and Carlo Gavazzi
(stray older year on the cover). Not saved: Highlight Event and Entertainment (its site refuses a
script download), TISCON i.A. (its 2025 links return 404; try the Bundesanzeiger).

**Search** (`--search --no-esef`, `output/fetch_annual_dach_search*.csv`): '<name> annual report 2025
pdf', then '<name> Geschäftsbericht 2025 pdf'; the first 3 PDF hits of each downloaded (free) and
checked (pages >= 20, cover year, company named on the cover or in the link's address, no financing
subsidiary). 49 saved (pilot 6 + 43) for 438 credits; 13 of them wrong and removed: namesakes
(Pepperl + Fuchs A/S for FUCHS, Nagarro's Danish subsidiary, Hartmann Packaging A/S, European Energy
A/S, Comet Bidco, UBS Funds for BKW, the Asia/Pacific Group on Money Laundering for APG|SGA, JPMorgan
for C Capital, a US company for init, another 10-K for A.I.S.), EMS-Chemie's FY2024, SF Urban's
semi-annual report, Sonova's governance section only. The search now refuses covers of an A/S, CVR
or Bidco entity, semi-annual reports, and names with no distinctive word. **Read every search save's
first page before trusting it** (`output/check_web_saves.py <fetch csv>`).
Partial but kept: medmix, VAT Group (financial statements only), Gerresheimer (AG single-entity accounts).

Credits: 718 of the approved 1,000 (web 280, search 438).
Missing 86: CH 47, DE 38, AT 1; 66 of them have the remuneration report. Mostly not found by
either the site search or the web search; the 13 removed above need links found by hand.

FY2025 annual: 85 Drive + 33 ESEF + 114 web. Missing: CH 71, DE 56, AT 2; 108 of them have the
remuneration report. Why: 120 no FY2025 annual report found on the website, 8 no website (no LEI
record either; e.g. adidas), 1 subsidiary refused (BMW).

## Southern Europe (IT, ES, GR, PT), 25 November 2026

Driver `output/fetch_annual_se.py` (own file, same steps: ESEF by LEI, then `--web`), results in
`output/fetch_annual_se.csv` (one row per company, updated across passes). Coverage:
`output/se_annual_coverage.py` -> `../../Reports/southern_europe_annual_coverage.csv`.

- **Before**: 255 of 387 had an "Annual" file on disk, but 7 of them were not FY2025 (see below).
- **ESEF pass (free)**: 104 saved from filings.xbrl.org, all with period_end 2025; each LEI checked
  against GLEIF's legal name (Greek companies match on the Greek name: ΔΕΗ = Public Power Corp).
- **Web pass**: 33 companies, 59 credits; 2 saved (Recordati, Snam), 1 wrong document (Haidemenos:
  the H1 2026 interim report), 30 not found.
- **After**: required 387, annual FY2025 352, remuneration FY2025 346. 35 missing, mostly small
  Greek and Italian companies whose latest ESEF filing is FY2024 or older and whose website has
  no FY2025 report yet; plus the wrong files below.

Lessons:
- **The list has no LEIs** and the name lookup misses many (52 of 137 on the first pass). GLEIF by
  ISIN (`api.gleif.org/api/v1/lei-records?filter[isin]=...`) finds most of them; the driver does
  this before the ESEF call.
- **filings.xbrl.org answers HTTP 429** when called back to back or by two sessions at once: the
  driver waits 60/180/300 s and retries, and pauses 3 s between companies (`--pause`).
- **Wrong files on disk** (`output/se_report_years.py` + by hand, `output/se_wrong_year.csv`):
  - FY2026 (period ends in 2026): Piquadro (March year end), FC Porto (June), OVS (January:
    OVS calls the year to 31 Jan 2026 "2025"); remuneration also Juventus (2025/26), Aedas Homes
    (IARC reference year ending 31/03/2026), Piquadro, FC Porto, OVS.
  - Not a report: `.html` investor-relations pages saved as annual reports (Icop, IT Way, Piraeus
    Port; Lazio and Seri Industrial were superseded by their ESEF filing) or as a remuneration
    report (Lazio); Avio's "annual report" is a 3-page press release; FinecoBank's "remuneration
    report" is Annex II on share plans.
  - Undetermined (image-only or excerpt): Met.Extra, Alpha Real Estate Services, Impresa.
  Retired and replaced later the same day (next section).
- **Reading a remuneration report's year in IT/ES**: Italian reports are titled by the policy year
  ("Relazione ... 2026") while Section II covers the fees of FY2025; the Spanish CNMV form (IARC)
  states "Fecha fin del ejercicio de referencia: 31/12/2025" (watch the "ﬁ" ligature in the PDF
  text). A table of contents saying "compensi corrisposti nell'esercizio 2024" in a report approved
  in March 2026 is a typo (Zest, ENAV, Toscana Aeroporti, Sys-Dat), not a wrong year.
- `fetch_web_annual`'s year check reads only English ("year ended ..."); the SE driver also reads the
  years on the first pages and marks a doubtful web PDF `saved (check year)`. It caught Haidemenos.
- The website lookup can pick the wrong site: Borgosesia's was the town hall's
  (comune.borgosesia.vercelli.it).

### Southern Europe: wrong files retired and replaced (25 November 2026, user's OK)

`output/se_retire_wrong.py` renamed the 15 wrong files in place, nothing deleted (log:
`output/se_retired.csv`): an FY2026 report became `..._FY2026_<Kind>.<ext>`, a non-report
`..._FY2025_<Kind>_NOT-A-REPORT.<ext>`. The index finds files by name, so a renamed file drops
out of it, and the next fetch no longer hits the "file exists" skip. A fetched file also lost
its 00_ADDITIONS row (`rl.remove_report(..., delete_file=False)`).

Replacements, each checked by its cover or Section II:
- **ESEF (free)**: Avio (31 Dec 2025), OVS (year to 31 Jan 2025), FC Porto (year to 30 Jun 2025);
  FC Porto's remuneration section was cut from it with `extract_rem_sections --only` (pages
  245-248, governance items 67-83 incl. item 77's pay table; Edge rendering took over 15 min).
- **By hand** (eMarket Storage, CNMV, company sites; no credits), recorded with `rl.add_report`:
  - Annual: Piquadro (year to 31 Mar 2025, emarketstorage 20250707_169651), Icop (icop.it IR download,
    a scan with OCR text), Haidemenos (the real Greek report was already in `_review/unsure/`).
  - Remuneration: Piquadro (June 2025, fees 2024/25), Juventus (approved 26 Sep 2025, fees 2024/25),
    OVS (May 2025, fees for the year to 31 Jan 2025), Aedas Homes (CNMV IARC no. 2025074398,
    year end 31 Mar 2025; the CNMV page needs an ASP.NET postback to reach the IRC tab),
    Lazio (Section II "esercizio chiuso al 30/06/2025", 5 pages), FinecoBank (2026 Remuneration
    Policy and Report, whose "2025 Remuneration Report" section covers FY2025 pay).
- Firecrawl: 12 credits (2 for annual reports, 10 for remuneration reports). The finder saved
  nothing (Juventus' hit was the 2012 report).
- **Still missing**: Piraeus Port (OLP) and IT Way. Both FY2025 reports exist (OLP's AGM of
  4 June 2026, Itway's of 2 September 2026), but no copy was found.

**After**: required 387, annual FY2025 358, remuneration FY2025 353, 29 missing. Many of the 29 are
large companies whose report surely exists (Fiera Milano, Biesse, Aeffe, Rai Way, Athens
International Airport): a search of eMarket Storage / CNMV / ATHEX found 6 of 8 here for free,
where the Firecrawl site search had found nothing.

## Nordics, UK, Benelux, 25 November 2026

Driver: `output/fetch_annual_nub.py <list>.csv [--web] [--replace-wrong-year] [--only ...]` (calls
`fetch_esef_annual` / `fetch_web_annual`; nothing in `extractor/` changed). Year check:
`output/nub_annual_years.py` (ESEF: latest context end date; PDF: cover phrase, a split year
"2025/26" = 2026; `BY_HAND` overrides; `EXTRA_LEI` for companies the lists lack an LEI for).
Counts: `output/nub_counts.py`; coverage files: `output/nub_annual_coverage.py <region>`.

**Wrong year on disk.** 35 Drive files named `*_FY2025_Annual.*` were the FY2026 report (March /
January year ends; the Drive named them by the year the fiscal year starts): Nordics 2, UK 27,
Benelux 6. The remuneration reports cut from them are FY2026 too (not redone here).
`--replace-wrong-year` renames the old file to `..._FY2026_Annual.<ext>` (kept on disk, out of the
index) and fetches the FY2025 report in its place; when nothing usable is found the old file is put
back. Remaining FY2026 files: RevolutionRace, Castings, Young's, Mobico (15 months to March 2026: no
period ends in 2025), Prosus, Immo MCC, Immo Moury.

**Other findings.** `BE_Immo-Moury_FY2025_Remuneration.pdf` was cut from Moury Construct's annual
report (another company). `rl.local_reports` / `target_path` have no year check, so a FY2026 file
named FY2025 counts as on disk (reported, not fixed).

| | required | annual FY2025 before | after ESEF | after web + replace | FY2026 on disk | missing | remuneration | credits |
|---|---|---|---|---|---|---|---|---|
| Nordics | 97 | 72 | 83 | 85 | 1 | 11 | 96 | 37 |
| UK | 468 | 419 | 419 | 443 | 3 | 22 | 440 | 5 |
| Benelux | 182 | 168 | 169 | 173 | 3 | 6 | 166 | 9 |

("before" = the Drive count less the wrong-year files.)
- Nordics: ESEF saved 10; web saved Addtech (2024/25 report, in place of 2025/26) and UIE.
  Missing 11: no FY2025 report on their sites (or no site: IQM). Sites to check by hand:
  CMB.TECH (searched euronav.com), SpareBank 1 Nordmøre (searched bank.no).
- UK: 23 FY2026 files replaced by the FY2025 ESEF filing, Johnson Matthey's from the web.
  The 22 missing were not web-searched again: the remuneration run already searched them
  (`../../Reports/uk_remuneration_coverage.csv`). Castings: no website found.
- Benelux: Holland Colours, Colruyt, Retail Estates replaced from ESEF; TomTom from the web.
  Missing 6: PB Holding, QEV, Azelis, Elia, Sequana, Umicore. Prosus' site has only FY2026;
  Immo Moury was searched on moury-construct.be (wrong site), Immo MCC has no LEI or website.

Per company: `../../Reports/{nordics,uk,benelux}_annual_coverage.csv`; run logs
`output/fetch_annual_{nordics,uk,benelux}.csv`.

## DACH rerun: links found by web search (26 November 2026)

The 89 DACH companies still without an FY2025 annual report (86 missing, plus Gurktaler,
Electrovac and LEM with only FY2026 on disk) were searched again, this time by hand-style web
search (search engine + IR pages, no Firecrawl) for a direct link to each report PDF. The links
went through the free link path:

```
python -m extractor.fetch_annual_reports ../../Reports/dach_remuneration_input.csv \
    --urls output/dach_hand_urls<N>.csv --no-esef --only <ids> --out output/fetch_annual_dach_urls<N>_*.csv
python output/check_web_saves.py output/fetch_annual_dach_urls<N>_*.csv     # read every save's first page
```

`skip_year_check=yes` was set for March, June and September year ends (cover titles such as
"2024/25" or "Annual Report 24 | 25"); those covers were read by hand. Every save's first pages
were read for company and year.

**Result: 61 saved, 0 Firecrawl credits for the saves.** A pilot of Firecrawl scrapes of
JavaScript-rendered IR pages (`output/dach_ir_pdf_links.py`, 10 credits) found one more link
(Curatis, on ir.curatis.com) and nothing for the rest, so no more credits were spent
(728 of the 1,000 now used).

| | required | FY2025 annual | FY2026 only | missing |
|---|---|---|---|---|
| before (25 Nov) | 373 | 284 | 3 | 86 |
| after (26 Nov) | 373 | 345 | 2 | 26 |

Checked by hand:
- **Renamed companies:** Nexum Group AG = creditshelf AG (renamed Aug 2026; report filed as
  creditshelf). C Capital Holdings AG = Youngtimers AG (renamed Jun 2026). Infomaniak SA = the
  former Perrot Duval Holding (report to 30 Apr 2025). EvoNext = former Evolva.
- **Year:** EMS-Chemie's "Geschäftsbericht 2025/2026" is calendar 2025 (BY_HAND in
  `output/annual_coverage.py`). LEM: the Drive file was the 2025/26 report; renamed to
  `CH_LEM-Holding-SA_FY2026_Annual.pdf` (log `output/dach_retired.csv`) and replaced by the 2024/25
  report (year to 31 March 2025).
- **Parts of a split report** (financial report only): Nestlé (French financial statements),
  Swiss Prime Site, Burkhalter, Givaudan (governance, compensation and financial report), Edisun,
  BVZ (25 pages), Titlis (22 pages, the financial part of the 2024/25 report).
- **Parent-only accounts:** Heid (UGB Jahresfinanzbericht; no group).

The 28 still without one (reasons in `../../Reports/dach_annual_coverage.csv`, from
`output/fetch_annual_dach_research_26nov.csv`):
- **Not published (insolvency, restructuring, delays):** BayWa, Branicks, Cherry, paragon, A.I.S.,
  Accentro, NEXR, Pferdewetten.de, TC Unterhaltungselektronik, Tiscon (in liquidation), TTL,
  Wild Bunch, Leclanché. Electrovac and Gurktaler: only the FY2026 report is on disk.
- **Report exists, the site refuses automated downloads (403):** SGS, Molecular Partners,
  Meier Tobler, Schlatter. Not worked around: download these by hand.
- **Host did not answer:** Ypsomed (2024/25 report), Delticom, Arzneiwerk.
- **No PDF reachable:** ASMALLWORLD, Cham Swiss Properties, IVF Hartmann, Highlight Event,
  Dottikon (link is a page), Vincorion (only a 13-page parent filing and an ESEF zip).
