# Handoff: the data-accuracy presentation

*For Divyanshu. Prepared 30 Nov 2026 from the `firecrawl-scraper` repo, branch `lti-extraction`.*

**In the zip:** `handoff/` holds this folder plus the deck (`handoff/validation_deck.pptx`) and the per-field docs (`handoff/validation_by_field/`); `results/` holds the run reports, the data CSV and the 29 Nov delivered workbook (`results/delivered/`); `background_docs/` and `source_validation_team/` hold the reference material. Paths below are as in the repo (`docs/handoff_divyanshu/...`).

## 1. What this is for

The client will present a deck to its senior management on **how the data we deliver is checked, and on what basis a delivered value can be called accurate**. The audience is non-technical:
- main slides use plain language;
- technical detail is in the appendix;
- the voice is neutral or the client's ("our data provider checks …"), never ours.

### The problem statement the deck is built on

> For every value the client receives, management must be able to say:
> - it is about the **right company**;
> - it comes from that company's **own official document for the right year**;
> - it was **read correctly** (page and quote to prove it);
> - it is **consistent** with the company's other values and within plausible bounds;
> - it is backed by an **independently measured accuracy rate**.
>
> Where any of these cannot be shown, the value is held back, flagged or explained, never delivered silently.

The deck follows that as an **accuracy chain of five layers**:
1. Right company
2. Right documents
3. Right reading
4. Right value
5. Delivered safely

The remaining error is **measured** by hand spot checks, not assumed to be zero.

### Decisions taken with the user (30 Nov)

| Question | Decision |
|---|---|
| Audience | Client senior management; the client presents. |
| Which data the deck vouches for | **What the client receives**: the delivered workbook, not the extraction data set. |
| Gaps in the first stage | Shown openly, each with what covers it and a proposed fix. |
| Accuracy rate | Complete the hand spot checks first; the deck shows a measured rate per data area. |
| ×1,000 pay unit error | A known issue with a fix plan; not fixed in this work. |

## 2. What is in this folder

| Path | What it is |
|---|---|
| `../validation_deck.pptx` | **The deck (v2)**: 17 main slides plus a 5-slide appendix, with speaker notes on every slide. |
| `deck/build_deck.js` | Generator for the deck: `npm install`, then `node build_deck.js` (writes `docs/validation_deck.pptx`). |
| `deck/apply_theme.js`, `deck/package.json` | The theme helper (from the pptx skill) and the dependencies. |
| `diagrams/*.html`, `*.svg`, `*.png` | Four validation-flow diagrams: `accuracy_chain`, `company_flow`, `pay_flow`, `ownership_flow`. |
| `diagrams/build_diagrams.py` | Rebuilds the diagrams (diagram-design conventions, deck colours, Calibri). |
| `diagrams/export_png.ps1` | Writes the PNGs with Edge in headless mode (Playwright is not installed). |
| `../validation_by_field/` | **Per-field validation docs**: `company_fields.md`, `pay_fields.md`, `ownership_fields.md`, `README.md`. For each field: sources, checks while extracting, checks after, delivery gate and gaps, with `path:line` references. |
| `spot_check_delivered_20261129.xlsx` | **The hand spot-check sheet**: 1,479 values sampled from the delivered workbook, with result columns to fill in. |
| `tools/delivered_spot_check.py` | Draws that sample from any delivered workbook. |
| `tools/spot_check_rate.py` | Turns a filled sheet into an error rate per area, with a 95% interval. |
| `known_issue_unit_x1000.md` | The pay unit error: what, where, why the checks missed it, the proposed fix. |
| `../pipeline_flow.html` | The existing whole-pipeline diagram (hand-written HTML). Two statements in it go beyond the code: "identity is certain" for filings found by LEI, and "registered in the expected country" for the name match. |

## 3. Where every number comes from

**Delivered basis** = `output/cdp/CDP_data_20261129.xlsx` and `_held.xlsx`, built 29 Nov 2026 23:10. **It is provisional:** the final build waits for a complete exchange-rate file (`docs/cdp_conversion_todo.md`). **Re-measure everything marked "delivered" on the final build.**

| Number | Slide | Source |
|---|---|---|
| 1,494 companies; 1,101 with an LEI; 1,419 with an ISIN; 29 with neither | 3 | Delivered workbook, Companies sheet (counted) |
| 946 company rows sourced from the input list; 548 linking to a register | 5, 6 | Delivered workbook, Companies `source` column (counted) |
| 1,503 listed companies; 1,420 annual reports; 1,394 remuneration reports; 49 with neither | 4 | `docs/lti_handover_todo.md:145` (29 Nov) |
| 81 values read from an older report | 4 | `output/fy2025_runs_failures.md` (26 Nov) |
| Source links by sheet: Financials 743/114, Ownership 689/101, Pay 408/864/997, Companies 548/946; 2,115 pay lines name a page | 6 | Delivered workbook `source` columns (counted) |
| Aviva CEO: delivered £1,204,000 / £5,895,000 / £55,000 / £147,000; report p.133 figures; bonus 2,464 emptied ("STI actual exceeds STI max"); targets 100/200/175/350 | 7 | Delivered Pay sheet; held file "Fields emptied"; `output/fy2025_runs_datapoints.csv` notes. 205% = 2,464 / 1,204 (my arithmetic) |
| 24 rules, 12 hard | 8, A1 | `docs/output_checks.md`, `extractor/output_checks.py` CHECKS |
| 33,996 company and ownership values; 32,294 Pass (95%), 721 Review, 85 Fail, 896 hard (3%) | 12 | `output/fy2025_runs_datapoints_checks.md` by-category table (26 Nov). **My sum** of the 8 non-pay categories (Pay policy excluded) |
| 2,269 pay lines, 1,015 companies, 1,997 named, 272 group | 13 | Delivered Pay sheet (counted) |
| 2,314 held, by reason (517 / 500 / 429 / 213 / 173 / 168 / 177 / 129 / 8) | 13 | Held file, Summary sheet. 177 = 148 + 29; 129 = all currency reasons; 8 = 4 + 4 (my grouping) |
| 11,335 board lines; 461 auditors; 213 fields emptied | 13, 16 | Held file, Summary and "Fields emptied" sheets |
| 110 of 118 and 258 of 348 (source-validation team, 12 companies) | 14, A3 | `output/protocol_score.md` (12 Nov). Both totals are **my sums** of the field rows |
| 16 of 18 and 120 of 148; 12 of 19 differences are Bang & Olufsen | 14, A3 | `output/golden_uk_nordics_check.md` (12 Nov); B&O count is mine. Year mix-ups: `docs/known_issues.md` issue 11 |
| Spot-check sample: 1,479 values (208 / 361 / 170 / 740) | 14 | `spot_check_delivered_20261129.xlsx` (drawn 30 Nov, seed 1) |
| 18,470 missing values, 1,486 companies, by reason; 7,203 not applicable; 1 without a reason | 15, A4 | `output/fy2025_runs_failures.md` (26 Nov). "Other" 318 is my sum |
| About 90 values ×1,000 too large in 10 companies | 16 | `known_issue_unit_x1000.md` (92 or 87 depending on the matching rule) |
| About 100 pay lines with LTI share counts delivered as money; Bakkafrost CEO 1,228 | 16 | Per-field review (`../validation_by_field/pay_fields.md`); the Bakkafrost line was checked in the delivered Pay sheet |
| 16 of 409 delivered owners under 20% of votes | 16 | Delivered Ownership sheet (counted) |
| 130 of 272 group lines without exclusions; legal rules off; 250 OpenFIGI ISINs | 16 notes, A5 | Delivered Pay sheet (counted); per-field review |
| Check results by rule (A2) | A2 | `output/fy2025_runs_datapoints_checks.md` by-check table (26 Nov). "Others (13)" = 119 is my sum |

### Version caveat

- The check report `output/fy2025_runs_datapoints_checks.md` (26 Nov) counts 67,635 values.
- The data CSV was changed on 29 Nov and now holds 67,477.
- The uncommitted `_checks.csv` (29 Nov) covers 62,823 values.
- Re-run the checks before quoting extraction-level numbers (command below).

## 4. Open items (blocking the final deck)

1. **Spot checks:** reviewers fill in `spot_check_delivered_20261129.xlsx`.
   - In the `result` column, enter Correct, Wrong, Missing or Not in source; add `expected` and `comment` for wrong values.
   - Then run `python docs/handoff_divyanshu/tools/spot_check_rate.py <filled>.xlsx` and put the rates on slide 14 and the closing slide.
   - Prioritise Ownership and Pay.
   - If the final workbook differs a lot, redraw the sample first: `python docs/handoff_divyanshu/tools/delivered_spot_check.py output/cdp/CDP_data_<final>.xlsx`.
2. **Final delivered workbook:** built once the full exchange-rate file arrives (`docs/cdp_conversion_todo.md`). Then re-count every "delivered" number in the table above.
3. **LTI share counts delivered as money:** about 100 pay lines. This is a defect in the client file; fix it or hold those lines before delivery (`../validation_by_field/pay_fields.md`).
4. **997 pay lines cite a file name only:** map them to their public or shared address. Also confirm whose Google Drive the 864 Drive links are in and that the client can open them.
5. **Legal source rules:** they were off for the 29 Nov build (`LEGAL_SOURCE_RULES`, `extractor/source_policy.py`). Decide with legal; slide A5 says so.
6. **×1,000 unit error** in the extraction data set: `known_issue_unit_x1000.md`.
7. **Ownership cross-checks:** owner vs holder list and the 20% stake; owner type "employees" is dropped at delivery (`../validation_by_field/ownership_fields.md`).
8. **First-stage gaps** (slide 5):
   - no website-ownership check;
   - the identity check only downgrades a report;
   - LEIs from the input list are trusted;
   - hand-supplied reports are not name-checked.

## 5. Commands

Run these from the repo root. They are offline and use no AI calls or credits:

| What | Command |
|---|---|
| Re-run the value checks | `python -m extractor.output_checks output/fy2025_runs_datapoints.csv` (CORE-03 needs `cache/`, otherwise it shows n/a) |
| Missing-value report | `python -m extractor.failures output/fy2025_runs_datapoints.csv` |
| Compare with the source-validation team | `python -m extractor.protocol_score output/fy2025_runs_datapoints.csv <path to VaidationFolders>` |
| Spot-check sheet on the extraction data set | `python -m extractor.spot_check output/fy2025_runs_datapoints.csv --share 0.1 --seed 1` |
| Spot-check sheet on the delivered workbook | `python docs/handoff_divyanshu/tools/delivered_spot_check.py output/cdp/CDP_data_<date>.xlsx` |
| Accuracy rate from a filled sheet | `python docs/handoff_divyanshu/tools/spot_check_rate.py <filled>.xlsx` |
| Delivered workbook | `python -m extractor.cdp_excel --pay-run ... --datapoints output/fy2025_runs_datapoints.csv --year 2025 --fx <fx.csv> --out output/cdp/CDP_data_<name>.xlsx` (see `docs/cdp_data_conversion_guide.md`) |
| Diagrams | `python docs/handoff_divyanshu/diagrams/build_diagrams.py`, then `powershell -ExecutionPolicy Bypass -File docs/handoff_divyanshu/diagrams/export_png.ps1` |
| Deck | `cd docs/handoff_divyanshu/deck`, `npm install`, `node build_deck.js` |

**These need AI or Firecrawl** (see `docs/run_commands.md`): `company-run`, `pay-run`, `lti-run`, `sti-run` and `pay-gapfill` via `scripts/run_fy2025.ps1`. No step of the deck work needs them.

**No generator script** exists for `output/golden_uk_nordics_check.md`.

## 6. Background docs included in the zip

| Doc | What it covers |
|---|---|
| `docs/output_checks.md` | The rules and scoring |
| `docs/known_issues.md` | Known extraction issues |
| `docs/extraction_guide.md` | Why each step exists |
| `docs/pipeline_flow.html` | The whole pipeline |
| `docs/run_commands.md`, `docs/step_by_step.md` | How to run each step |
| `docs/cdp_data_conversion_guide.md` | How the delivered workbook is built |
| `docs/protocol_schema_mapping.md` | The validation protocol's field IDs |
| `docs/improvement_log.md` | History |
| `docs/model_routing.md` | Which AI model is used where |

Also included:
- the source-validation team's folder (`VaidationFolders/`: `PROTOCOL.md`, `SUMMARY.md`, CSVs);
- the earlier client-facing results page (`allshares_part1_validation.html`);
- the 29 Nov delivered workbook and its held file.
