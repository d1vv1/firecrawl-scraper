# Extraction pipeline review (15 Nov 2026)

Three read-only reviews: no edits, and no Firecrawl, LLM or network calls. The evidence is the
code, `output/*_failures.md`, `*_checks.md`, the logs, and offline scripts over 80 cached reports
and 609 report-step results. I checked the key claims against the code myself (marked ✓).

Priorities as asked: **P1** extraction from the Markdown (choosing text, prompts, LLM/Vertex calls),
**P2** everything else in extraction (finding reports, pay tables, OCR, checks), **P3** code review
of the new storage step.

---

## P1. From Markdown to the LLM's answer

### How it works today
- **Model:** Gemini 2.5 Flash on Vertex (`LLM_PROVIDER=vertex`, location `global`). Calls go
  through the OpenAI-compatible endpoint with structured output (`chat.completions.parse`, a
  pydantic schema), temperature 0, 8 retries (`llm.py:115-164`). No `max_tokens` and no thinking
  setting are passed ✓.
- **Company data:**
  - **Reports up to 200,000 words** (`REPORT_WORDS`, `datapoints.py:149`) go to the model whole,
    in one call for up to 33 facts.
  - **Longer reports:** each topic gets a keyword pick.
  - **Financials call:** a 6,000-word keyword pick, skipped when ESEF tags give the figures.
- **Pay:**
  - **A remuneration report** goes whole up to 12,000 words (`pay.py:77`).
  - **Otherwise the annual report:** an **8,000-word keyword pick** (`AR_PAY_WORDS`,
    `datapoints.py:1085`) ✓.
  - **Extra calls:** the remuneration policy, plus one Camelot column-mapping call per pay table.
- **Fallback documents:** up to 3 rounds of 3 documents, each sent whole up to 60,000 words.
- **Calls per company:** median 7, p90 15. Prompt size: median 18.6k tokens, p90 189k.
- **Chunks:**
  - Split by headings, else by page windows. Pieces are at most 1,500 words with 150 words of overlap.
  - The model sees `<chunk id=N>` but no page numbers.

### What goes wrong (measured)
1. **The annual report's pay pick is the biggest gap.**
   - `REMUNERATION_REPORT_NOT_READ` covers 879 missing values in 58 companies. These companies' pay
     comes only from that 8,000-word pick.
   - The pay keyword list includes generic accounting words: "pension", "defined benefit",
     "benefits" ✓. In 32 of 80 reports, IAS 19 pension notes took up part of the pick.
   - The list misses many Nordic role and pay words, for example "verkställande direktör",
     "koncernledning", "konsernsjef", "ledende ansatte", "direktion", "johtoryhmä", "bonus", "lön".
2. **Keywords match inside other words** (`low.count(kw)`, `sections.py:355`) ✓.

   | Keyword | Hits as part of other words | Hits as a whole word | Example |
   |---|---:|---:|---|
   | "fte" | 5,647 | 124 | "after", "often" |
   | "isin" | 4,409 | 91 | "rising" |
   | "inland" | 666 | 16 | "Finland" |

   Every keyword pick is skewed by this.
3. **Whole-report calls dilute attention.**
   - One call reads up to 500k tokens for 33 facts. A headline figure can win over the
     income-statement line.
   - Changing the list of missing fields re-asks the whole report, and the answers move (known issue 5).
4. **Long tables are cut without their header row,** so later pieces lose the years and units.
5. **Quotes:** "quote not in source" fails 1,237 times, the most common failed check. The requote
   step recovered 11 of 65 in testing.
6. **Cached answers are not tied to the model** ✓. Switching to another model silently reuses the
   old answers, so model comparisons are not possible today.

### The system prompts (`prompts/`)
- **`datapoints_system.md`:**
  - It never mentions the schema's `period_end` and has no local unit abbreviations (MSEK, TSEK,
    tkr, T€, TCHF).
  - Average employees vs FTE vs year-end headcount is ambiguous: the check "FTE above headcount"
    fails 26 times.
  - Its rules for the controlling owner conflict.
  - There is no rule for banks, which have no revenue line.
  - The 25-word single-quote rule cannot be met for breakdown tables (segment and geography have
    the worst checks).
  - No example answers, and the known fiscal year and period end are not passed in.
- **`financials_system.md`** forbids highlights and key figures, while `datapoints_system.md`
  allows them. The two prompts conflict.
- **`remuneration_system.md`:**
  - Its table-quote example doesn't match how the Markdown looks.
  - It doesn't say to apply a company-wide target or maximum ("other executives up to 40%") to
    each role it covers. Missing targets and maximums are 35% of the real pay gaps.
- **All prompts:** the field definitions live only as Python comments in `schemas.py`, which the
  model never sees.

### Improvements, by expected gain

| # | Change | Where | Effort | Note |
|---|---|---|---|---|
| 1 | Rebuild the annual report's pay pick: find the remuneration section by its headings and send whole page ranges, or send the whole report as for company data; drop the generic pension terms; add the Nordic role and pay terms | `datapoints._pay_chunks`, `AR_PAY_WORDS`, `sections.REMUNERATION` | M | Biggest gain for Nordic pay; more tokens |
| 2 | Match whole words only (regex `\b…\b`, built once) | `sections.score_chunk` | S | Every pick improves |
| 3 | Pass the known fiscal year and period end into the prompts ("take the 2025 column, ending 2025-12-31") | `datapoints._user_prompt`, `pay.ask_pay` | S | Fewer wrong-year values |
| 4 | Put the model name in every cache key | `datapoints.py:703`, `pay.py:133`, `requote.py:175` | S | Needed before any model test |
| 5 | Prompt fixes: quote rule for breakdowns, employees vs FTE vs headcount, bank revenue, unit abbreviations, company-wide pay targets, the table-quote example, the financials conflict, 1–2 example answers | `prompts/*.md` | S each | Re-asks everything; raise `SCRAPER_VERSION` |
| 6 | Field definitions where the model sees them (`Field(description=…)`), page numbers in the chunk tags | `schemas.py`, chunk builders | M | Grounding |
| 7 | Always ask for every field and filter in code; then split the 33 facts into 2–3 themed calls over the same report | `datapoints.read_report` | S, then M | Stable answers, sharper attention |
| 8 | Keep the header row when a long table is cut | `sections._split_long` | M | Tables keep their years and units |

### Vertex / Gemini

| Idea | Change | Effort | Expected effect |
|---|---|---|---|
| A stronger model (Gemini 2.5 Pro) only for pay and table-column calls | code: model per call | S | Likely the largest model-side gain for pay; more cost and time |
| Context caching: put the report first and keep it identical across a company's calls, so Vertex's implicit prefix caching applies | code | M | Cheaper and faster repeat calls (explicit caches would need the `google-genai` SDK; not verified) |
| A floor on the 429 wait when Vertex sends no Retry-After (logs show 122 retries at 5 s) | code | S | Fewer rate-limit loops |
| `max_tokens` on pay calls; `reasoning_effort` (thinking budget) | code | S | Latency and timeouts, not accuracy (known issue 5) |
| Vertex batch prediction for the big re-run | new async flow | L | Cheaper, no quota limits; not checked with the current SDK |
| Structured output | already in use | – | No change needed |

---

## P2. Finding the reports and the other extraction steps

### How reports are found today
- **Annual report**, cheapest first:
  1. ESEF filing (by LEI)
  2. SEC EDGAR
  3. National registry (NO, DK, GB)
  4. The input website, else Wikidata, else a Firecrawl search
  5. Firecrawl maps of the site ("annual report", the native term, "integrated report", "investors")
     plus a web search
  6. A scrape of an IR page
- **Picking a candidate:** ranked by the URL only (year, PDF, English, keywords). The year comes
  from the URL. Caps: 8 credits for the report search, 10 for documents.
- **Remuneration report:**
  1. The supplied URL
  2. SEC
  3. For GB/IE, the annual report's pay section first
  4. The site's document library: a map, then a map search "remuneration report"
  5. Otherwise, the annual report's pay section
- **The CDP bucket** is used only when the input has `gs://` links. The pipeline never looks there
  by itself.

### What goes wrong (609 report results, 32 errors)
- **Fiscal year read:**
  - FY2025 for 464 companies.
  - **FY2026 for 108 (GB 103).** The pipeline reads the newest year for March year ends, not FY2025.
  - Older or none for 32. Switzerland is the worst (11% FY2024), and has 18 of the 32 errors.
- **Wrong document types:**
  - outlook teasers (VAT, Zuger KB)
  - a half-year report (Santhera)
  - a Pillar 3 report (Vekselbanken)
  - AGM results (Playtech)
- **Wrong company:**
  - SpareBank 1 Helgeland and Nordmøre both got Sør-Norge's report.
  - Julius Bär got a Hong Kong regulator's PDF.
  - Adecco got its foundation's report.
- **Wrong year:** a 2006 20-F was used because the fallback to an older filing has no age limit.
- **The identity check is noisy, and ignored on the website route.**
  - It fails on 27 results, but only about 8 are real; the rest are name forms such as
    "continental on" and "julius bar".
  - `pipeline.run` records the result and never acts on it.
- **Pay:** in the Nordic runs, `REMUNERATION_REPORT_NOT_READ` covers 953 values in 63 companies.
  - The remuneration search uses only the English term.
  - PDFs on IR file hosts (storage.mfn.se, cision, gcs-web) are reached only through a page that
    links them, so finding them isn't repeatable.
  - Example: Bang & Olufsen's report was found once in four runs.
- **Network:** a timeout in the PDF download isn't caught, so the company fails without trying its
  alternative candidates.

### Improvements, by impact on finding the right FY2025 reports

| # | Change | Where | Effort | Credits |
|---|---|---|---|---|
| 1 | Remuneration report search: native terms per country (ersättningsrapport, godtgjørelsesrapport, vederlagsrapport, palkitsemisraportti, Vergütungsbericht); a web search "<name> remuneration report 2025"; allow IR file hosts; remember the URL found for re-runs | `documents.DocType`/`Library._add`, `from_pay` | M | +1–3 per company once |
| 2 | Look in the CDP bucket inside every run, not only through `rerun_list` | `datapoints.process`, `gcs.py` | S | Saves the whole search |
| 3 | Check the cover before accepting a report: the year (`title_year` = target year) and the company name; act on a failed identity check | `pipeline._fetch_first_usable`, `pipeline.run` | M | 0 |
| 4 | Pin the target year (`TARGET_FY=2025`); today it moves with the date ✓ and flips to FY2026 on 1 Jan 2027 | `sought_year`, `esef.is_recent`, `report_finder` | S | 0 |
| 5 | Use ESEF tags also when a bucket or supplied report is read (today ESEF is skipped then ✓) | `pipeline.run:385` | S | 0 |
| 6 | Exclude "hy", "outlook"/"ausblick", "pillar 3", "results of annual general meeting", "foundation"/"fund"; an age limit on the older-filing fallback | `report_finder` lists, `pipeline.py:434` | S | 0 |
| 7 | Swiss and Nordic languages: "rapport annuel", "rapport de gestion", "rapporto di gestione"; fr/it/Nordic web searches | `report_finder` | S | +2 per extra search |
| 8 | Network: catch download timeouts and try the next candidate; cache every map, search and scrape so a retry doesn't pay twice | `scraper.download`, `report_finder` | S/M | Saves credits on retries |
| 9 | Exchange and OAM feeds (Oslo Børs NewsWeb, Nasdaq Nordic, SIX) as a free source, if their terms allow | new module | L | Fewer credits |
| 10 | Fewer maps: one plain map scored locally before the per-term maps | `report_finder.find_report` | M | −2 to −3 per company |

**Other steps:**
- **The identity check:** strip listing suffixes such as "O.N.", fold umlauts, use GLEIF's other names.
- **Remuneration report year:** check it before the AI call.
- **Scanned PDFs:** route website PDFs to OCR, with a page cap.
- **Pay rows without a `period_end` (26%):** fall back to the report's year.
- **Pay tables:** they read at most 6 pages, and only from PDFs.

---

## P3. Code review of the storage step

Every write uses a generation precondition, nothing is deleted, and the upload order is correct.
Fix the first two before any real `--store` run.

| Sev. | Finding | Fix |
|---|---|---|
| High | **The FY2025 search (step 2c) changes what the pay step sees.** It runs before the pay step on the same document library, so it uses up tries, credits and time there. Values then differ depending on whether `--store` is on ✓. | Run it after the pay step on its own library, limited to cached URLs |
| High | **A Google API error (429, 503, 403) escapes a storage job** ✓: no run-table row, reports left unlisted; in the stand-alone command one error stops the batch before the index rebuild | Catch it in `run_job`, always write the job file, wrap the stand-alone command's loop |
| Medium | `GcsStore.read` reads the generation and then downloads by generation. If the push tool rewrites the file in between, the read returns "missing": a company can drop out of the index, or get a second (`tmp`) folder | Download in one request |
| Medium | A job for a year other than FY2025 marks types it never searched as "not found" and flags them; the index's latest year then hides FY2025's status | One metadata write per company, coverage only for the searched year (decide) |
| Medium | The schema check runs after the uploads, so a failure leaves unlisted objects | Validate before uploading |
| Medium | A crawler ESEF `.xhtml` can supersede a curated PDF of the same year; a crawler file with no language gives a second "current" report | Don't let a non-PDF crawler file supersede; decide whether crawler files may replace push-tool files at all |
| Low | Unneeded `reload()` after upload; folder listing limited to the input's country; error text piles up in `needs_review.reason`; long Windows paths in the dry-run mirror; old cache records reused; the ID lookup reads ~1,000 files per worker; review items for other years missing from the run table | Small fixes each |
| Gaps | No tests of `GcsStore` against a mocked client, of a Google error inside a job, or of other-year coverage | Add them |
