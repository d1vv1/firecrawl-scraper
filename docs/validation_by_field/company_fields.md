# Company fields: validation by field

As of 30 Nov 2026. Delivered workbook: `output/cdp/CDP_data_20261129.xlsx`, sheets
**Companies** (1,494 rows) and **Financials** (857 rows). See [README.md](README.md) for how to
read an entry and what hard and soft mean.

## Rules that apply to every company field

- **Source of the values.** The combined datapoints run, `output/fy2025_runs_datapoints.csv`,
  company grain only (`extractor/cdp_excel.py:210`).
- **Hard-fail filter.** A company value whose status in `_checks.csv` is "Fail (hard)" is left out
  (`extractor/cdp_excel.py:199-211`). Soft failures ("Review", "Fail") are delivered.
- **Choosing one value.** `best()` keeps the highest grade (A > B > C), then the best method
  (API/XBRL > PARSE/MANUAL > SCRAPE > DERIVED). A different runner-up is written in the note, not
  checked further (`extractor/datapoints.py:1806-1831`).
- **Placing a quote.** A value read by the AI needs a quote, or it is not stored
  (`extractor/datapoints.py:866-867`). The quote is looked up in the document. Found: grade B.
  Not found: grade C, but the value is kept (`extractor/datapoints.py:485-524`).
- **Identity check.** If the report states another country or another legal name than the
  company list, every value read from that report is graded C. XBRL tags are left alone
  (`extractor/datapoints.py:1622-1646`). Country aliases UK=GB and EL=GR are not mismatches
  (`extractor/datapoints.py:1619`).
- **Another company's report.** The whole report is rejected only when **both** the country and
  the name differ (`extractor/datapoints.py:1591-1599`, used at `:2169-2176`). A supplied report
  URL is never rejected (`:2170`).
- **Grade C is not a gate.** The workbook does not read the grade. A C value that passes the hard
  checks is delivered.
- **Legal source rules.** `extractor/source_policy.py` can drop identifiers from sources legal
  does not allow (ISIN only from GLEIF, exchange and listing status only from ESMA FIRDS or the
  annual report, nothing from OpenFIGI but the FIGI) (`extractor/source_policy.py:248-262`). It
  acts only when `LEGAL_SOURCE_RULES=true`. It was not on for the delivered run: 250 ISINs and 248
  exchanges in the run come from OpenFIGI.
- **Fiscal-year filter.** Financials and Ownership rows are written only when the company's
  fiscal year (from `fiscal_year`, else `fiscal_year_end`) is the `--year`, 2025
  (`extractor/cdp_excel.py:455-457`). The Companies sheet has no year filter.
- **Fallback to the company list.** When the run has no value (or its value failed hard), the
  Companies sheet takes `lei`, `isin`, `business_id` and `country` from the input company list
  (`extractor/cdp_excel.py:437-438`, `:483-487`). These list values are not checked.

---

## Identity

### `legal_name`, `other_names` — the company's registered name and other names

- **Delivered as:** `legal_name` is the fallback for Companies `company_name`. First choice is
  CDP's own name for the same LEI from an earlier CDP workbook (`--names-from`), then
  `legal_name`, then the name in the run (`extractor/cdp_excel.py:440-441`). `other_names` is not
  delivered.
- **Sources, in order:** GLEIF (A) (`extractor/apis.py:101-102`); a home register: Brønnøysund,
  Companies House, PRH (A) (`extractor/apis.py:230`, `:268`, `:320`); SEC EDGAR (A)
  (`extractor/apis.py:179`); the annual report via the AI (B or C). In the run, 1,038 of 1,062
  legal names come from GLEIF.
- **Checks while extracting:** identity check grades report values C on a country or name
  mismatch (`extractor/datapoints.py:1622`). A report read from a parent's consolidated accounts
  drops its own legal name, business id, other names, country and listing status
  (`extractor/datapoints.py:1650-1664`, applied at `:2026` and `:2045`).
- **Checks after extraction:** CORE-01 (hard), link present (`extractor/output_checks.py:298`).
  CORE-02 (hard), for report values only: every word of the name is in the quote
  (`extractor/output_checks.py:373-378`). CORE-03 (hard), quote is on the linked page
  (`extractor/output_checks.py:382`). API values: CORE-02 and CORE-03 are n/a.
- **Delivery gate:** hard-fail filter. A CDP name from `--names-from` replaces it.
- **Gaps:** no check that the GLEIF name belongs to the company in the list when the LEI came
  from a name search (`extractor/lei.py:258`, `:316`). The delivered name is not compared with the
  LEI record.

### `lei` — Legal Entity Identifier

- **Delivered as:** Companies `lei`. Fallback: the company list's LEI.
- **Sources, in order:** only GLEIF (`API_ONLY`, `extractor/datapoints.py:132`). The LEI used is
  the input's; with none, GLEIF is searched by ISIN or register number
  (`extractor/datapoints.py:2444-2458`), then by name in the report step. The stored value is the
  LEI of the GLEIF record (`extractor/apis.py:101`).
- **Checks while extracting:** a GLEIF 404 gives no value (`extractor/apis.py:84-86`, `:96-97`).
- **Checks after extraction:** COD-03 (hard): 20 characters and ISO 17442 mod-97 check digits
  (`extractor/output_checks.py:205-209`, `:472-473`). All 1,976 COD-03 results in the run passed.
- **Delivery gate:** hard-fail filter. Duplicate companies are merged by LEI, then by name
  (`extractor/cdp_excel.py:491-502`).
- **Gaps:** an LEI from the company list (fallback) is not checked. No check that the LEI's
  entity is the listed company and not a subsidiary or parent.

### `business_id` — national register number

- **Delivered as:** Companies `business_id`. Fallback: the company list.
- **Sources, in order:** GLEIF `registeredAs` (A) (`extractor/apis.py:110-112`); home register
  (A); the report (B/C).
- **Checks while extracting:** dropped when read from a parent's accounts
  (`extractor/datapoints.py:1650`).
- **Checks after extraction:** CORE-02/03 (hard) for report values only. No format check.
- **Delivery gate:** hard-fail filter.
- **Gaps:** no format or check-digit test for any country.

### `country_code` — country of registration

- **Delivered as:** Companies `country_code`, upper-cased. Fallback: the company list's country,
  then the pay run's country (`extractor/cdp_excel.py:485`).
- **Sources, in order:** GLEIF legal-address country (A) (`extractor/apis.py:104-106`); home
  register (A); the report, only when it is two letters (`extractor/datapoints.py:933-935`).
  In the run, 1,038 of 1,062 come from GLEIF.
- **Checks while extracting:** feeds the identity check (`extractor/datapoints.py:1622`).
- **Checks after extraction:** COD-01 (hard): in the ISO 3166 list
  (`extractor/output_checks.py:433-434`).
- **Delivery gate:** hard-fail filter.
- **Gaps:** the fallbacks (company list, pay run) are not checked against ISO 3166.

### `head_office_city` — head-office city

- **Delivered as:** Companies `hq_city`.
- **Sources, in order:** GLEIF headquarters city, else legal-address city (A)
  (`extractor/apis.py:107-109`); home register; SEC EDGAR business address; the report.
- **Checks after extraction:** CORE-02/03 (hard) for report values.
- **Delivery gate:** hard-fail filter.
- **Gaps:** no check that the city is in the country delivered.

### `website` — the company's own web domain

- **Delivered as:** Companies `website`, reduced to the bare domain (no scheme, no `www.`, no
  path) (`extractor/cdp_excel.py:141-144`).
- **Sources, in order:** only the AI pass over the report or fallback documents. In the run all
  values come from documents (annual report 500, ESEF 349, others).
- **Checks while extracting:** the domain must be printed in the AI's quote; "available at the
  company's website" is not enough (`extractor/datapoints.py:930-932`).
- **Checks after extraction:** CORE-02 (hard): the domain's words are in the quote. CORE-03
  (hard): quote in the source.
- **Delivery gate:** hard-fail filter.
- **Gaps:** no check that the domain belongs to the company. The scoring in
  `extractor/website.py:93-186` (name in domain, blocked portals) is used to find a site to read
  documents from, not on the delivered value. A report printing an investor-relations or
  agency domain passes (for example `investors.4imprint.com` is delivered).

---

## Listing and market

### `isin` — share ISIN(s)

- **Delivered as:** Companies `isin`, commas turned to semicolons, spaces removed
  (`extractor/cdp_excel.py:483`, `:486`). Fallback: the company list.
- **Sources, in order:** ESMA FIRDS, issuer-requested active listing on the home exchange (A)
  (`extractor/listing.py:183-200`, `:341-344`); for GB and CH companies, OpenFIGI on the home
  exchange (A) (`extractor/listing.py:302-326`); the report (B/C). In the run: FIRDS 651,
  OpenFIGI 250, documents about 33, GLEIF 9.
- **Checks while extracting:** a document ISIN that is in GLEIF's ISIN-to-LEI map is upgraded to
  A (`extractor/datapoints.py:1861-1866`). With legal rules on, an ISIN from another source than
  GLEIF is dropped (`extractor/datapoints.py:1858-1860`); not on for this run.
- **Checks after extraction:** COD-03 (hard): ISO 6166 format and Luhn check digit for every
  ISIN in the value (`extractor/output_checks.py:212-221`, `:474-479`). CORE-02/03 for
  document values.
- **Delivery gate:** hard-fail filter (one ISIN failed hard and was replaced by the list's).
- **Gaps:** an ISIN not in GLEIF's map is still delivered. The list fallback is not checked.

### `exchange` — primary exchange

- **Delivered as:** Companies `exchange_primary`, as a MIC code. The name is mapped by a fixed
  list of regular expressions (`extractor/cdp_excel.py:89-94`, `:136-138`). A name that matches
  none is delivered empty.
- **Sources, in order:** ESMA FIRDS home exchange (A) (`extractor/listing.py:345-346`); OpenFIGI
  for GB/CH (A) (`extractor/listing.py:320-321`); the report via the AI, with a MIC looked up by
  name (`extractor/datapoints.py:927-928`). SEC EDGAR's exchange only for US companies
  (`extractor/datapoints.py:2006-2008`).
- **Checks after extraction:** COD-01 (hard): the name maps to a MIC in the ISO 10383 list
  (`extractor/output_checks.py:437-447`). CORE-02/03 for document values.
- **Delivery gate:** hard-fail filter; then the regex mapping.
- **Gaps:** the regex mapping in `cdp_excel.py` is separate from COD-01's MIC lookup. It knows
  about 23 exchanges. It does not use the MIC already in the value's note. A growth market maps
  to its main exchange's MIC ("First North Stockholm" becomes XSTO).

### `ticker`

- **Delivered as:** Companies `ticker`.
- **Sources, in order:** OpenFIGI (B, Bloomberg style without spaces)
  (`extractor/listing.py:367-376`); documents. When a document gives the same ticker with a
  space, its spelling is used (`extractor/datapoints.py:1818-1825`).
- **Checks after extraction:** CORE-02/03 (hard) for document values only.
- **Delivery gate:** hard-fail filter.
- **Gaps:** no check of the ticker against the exchange.

### `listing_status` — listed or unlisted

- **Delivered as:** Companies `company_type`: "listed" → listed, "unlisted" → private. With no
  value the sheet writes **listed** by default (`extractor/cdp_excel.py:489`).
- **Sources, in order:** ESMA FIRDS (A); OpenFIGI (A); the report; SEC EDGAR ticker; Brønnøysund
  "ASA" form (A, `extractor/apis.py:243-245`). Set to "listed" when a ticker, exchange or ISIN
  exists (`extractor/datapoints.py:1867-1874`).
- **Checks after extraction:** COD-01 (hard): value is "listed" or "unlisted"
  (`extractor/output_checks.py:96`, `:431-432`).
- **Delivery gate:** hard-fail filter.
- **Gaps:** the default "listed" is written without a source. An ISIN alone (bonds also have
  ISINs) is taken as proof of a listing.

### `exchange_segment`, `listing_date`, `shares_outstanding`, `share_price`, `market_cap_band`

These are **not delivered**. Short summary:

- `exchange_segment`: FIRDS MTF venue or Nasdaq Nordic cap segment (`extractor/listing.py:349-359`);
  a stock index named by the AI is rejected (`extractor/datapoints.py:926`). COD-01 is n/a.
- `listing_date`: FIRDS first trading date, graded C; system dates and dates before 2000 are
  dropped (`extractor/listing.py:62-64`, `:203-215`). COD-06 (hard) date format
  (`extractor/output_checks.py:488-491`).
- `market_cap_band`: shares outstanding × year-end price, in EUR at the ECB rate; not derived when
  the price is dated more than 366 days from the year end (`extractor/datapoints.py:1912-1948`,
  date test `:1924-1928`).

---

## Sector

### `sector_code`, `sub_sector` — industry class

- **Delivered as:** not delivered. The Companies `sector` column is empty in all 1,494 rows;
  `cdp_excel.py` does not fill it.
- **Sources:** one AI call picks a NACE Rev. 2 class from the business description; code checks
  the class is in the taxonomy and asks a larger model when it is not
  (`extractor/sector.py:82-88`, `:156-185`). Register codes stay in the note.
- **Checks after extraction:** COD-01 (hard) NACE class in the list
  (`extractor/output_checks.py:448-455`); COD-02 (soft) scheme named (`:462-467`).

---

## Reporting basis

### `fiscal_year`, `fiscal_year_end` — the year the figures are for, and its end date

- **Delivered as:** Financials `fiscal_year` and Ownership `year`, as the year the fiscal year
  ends in (`extractor/cdp_excel.py:455`; `extractor/datapoints.py:1212-1221`). They also act as
  the year filter for both sheets.
- **Sources, in order:** the report step's period end and year (`extractor/datapoints.py:670-679`);
  the year end the report states; the year in the report's title
  (`extractor/datapoints.py:2077-2096`).
- **Checks while extracting:**
  - A period end after the day it was read is dropped, with the year
    (`extractor/datapoints.py:657-663`, and again on saved rows `:3032-3048`).
  - A fiscal-year label that does not fit the stated year end is corrected, and values dated
    with the wrong end are re-dated (`extractor/datapoints.py:2542-2574`).
  - A document read for pay whose year end does not fit the pay year is not used
    (`extractor/datapoints.py:1155-1160`).
- **Checks after extraction:** `fiscal_year_end`: COD-06 (hard), a valid ISO date
  (`extractor/output_checks.py:486-487`). `fiscal_year`: CORE-01 only; CORE-02 is n/a for
  report-level facts (`extractor/output_checks.py:331-332`).
- **Delivery gate:** a row is written only when the year is 2025.
- **Gaps:** no output check compares `fiscal_year` with `fiscal_year_end` (the fix above runs
  during extraction only). No check that the year end is the same across revenue, assets and
  headcount.

### `reporting_currency`

- **Delivered as:** used as Financials `currency` only when revenue and total assets carry no
  currency (`extractor/cdp_excel.py:460`).
- **Sources:** the currency of the revenue or total-assets figure (`extractor/datapoints.py:680-683`);
  the AI. Codes normalised ("US$" → USD) (`extractor/datapoints.py:2577-2584`).
- **Checks after extraction:** COD-01 (hard), ISO 4217 (`extractor/output_checks.py:435-436`).
- **Gaps:** see Financials currency below.

---

## Financials

### `revenue`, `total_assets` — revenue and total assets for the year

- **Delivered as:** Financials `revenue_m` and `total_assets_m`, divided by 1,000,000 and rounded
  to 3 decimals (`extractor/cdp_excel.py:463-464`). The Financials `currency` is the revenue's
  currency, else the total assets', else `reporting_currency`, and must be three capital letters
  (`extractor/cdp_excel.py:460-461`). The row's `source` is the revenue's link.
- **Sources, in order:** an XBRL tag in the ESEF filing, SEC EDGAR or a register (A)
  (`extractor/datapoints.py:607-618`); the report step's reading (PARSE, B/C)
  (`:619-629`); the AI pass over the report (B/C) (`:879-887`); fallback documents. In the run,
  494 revenues are XBRL (A), 425 B, 77 C.
- **Checks while extracting:**
  - A revenue whose printed figure is not in its quote is dropped
    (`extractor/datapoints.py:883`). A total assets figure not in its quote is graded C
    (`:870-873`).
  - A total assets quote that is "net invested capital" is rejected (`extractor/datapoints.py:817-831`).
  - A revenue read off a profit line ("Operating profit", "Ergebnis") is dropped. A revenue equal to
    the EBITDA: the EBITDA is dropped and the revenue graded C
    (`extractor/datapoints.py:837-856`).
  - Value stored in full units from the printed figure and unit
    (`extractor/datapoints.py:884-886`).
  - From a fallback document of an earlier year: graded C (`extractor/datapoints.py:1559-1570`).
  - Identity check grades report values C (`extractor/datapoints.py:1622`).
  - When the filing also tags "revenue and operating income", the IFRS revenue line is kept and
    the other noted (`extractor/datapoints.py:635`, `:645-655`).
- **Checks after extraction:**
  - CORE-01 (hard) link, PDF link with a page (`extractor/output_checks.py:298-306`).
  - CORE-02 (hard): the printed figure is in the quote (`extractor/output_checks.py:340-362`).
  - CORE-03 (hard): the quote is on the linked page or the one before (`:382-406`).
  - CORE-04 (soft) period end present; CORE-05 (soft) a number.
  - NUM-01 (hard): currency is ISO 4217 (`extractor/output_checks.py:495-502`).
  - NUM-02 (soft): printed figure and unit recorded (`:505-509`).
  - NUM-04 (soft): within 0..1e14 (revenue) or 0..1e15 (total assets) in local currency
    (`extractor/output_checks.py:105-112`, `:512-519`).
  - DER-03 (hard) for derived values only (`:619-641`).
  - In the run: revenue 842 Pass, 64 Review, 22 Fail (hard); total assets 849, 61, 21.
- **Delivery gate:** hard-fail filter; fiscal year 2025; a 3-letter currency.
- **Gaps:**
  - The Financials row has one `currency`, taken from revenue. Total assets in another currency
    would be delivered under the revenue's currency. No check.
  - NUM-04's ranges are so wide (0 to 100 trillion) that a ×1,000 error passes.
  - No check against the prior year, against total assets, or against market cap.
  - No bounds on Financials at delivery (the CDP anomaly rules apply to Pay only).
  - Values where CORE-03 was n/a (source not cached) were delivered without a quote check.

### `ebitda`

- **Delivered as:** not delivered.
- **Summary:** XBRL tag, report AI, or ESEF "EBITDA else operating profit" (`extractor/datapoints.py:2738-2766`).
  An operating profit from a non-report document is not used (`:1098-1110`). Checks as for revenue,
  NUM-04 range −1e13..1e13.

### `headcount`, `fte` — employees and full-time equivalents

- **Delivered as:** `headcount` → Financials `employees`, as an integer
  (`extractor/cdp_excel.py:465`). `fte` is not delivered.
- **Sources, in order:** employees in a filed register account (A) (`extractor/datapoints.py:685-691`);
  Brønnøysund Aa-register count (A) (`extractor/apis.py:240-242`); the report AI (B/C);
  fallback documents.
- **Checks while extracting:**
  - An FTE value needs an FTE label in its quote (`extractor/datapoints.py:819-834`, applied at `:897`).
  - A headcount saved as derived from FTE is emptied (FTE is not a head count)
    (`extractor/datapoints.py:2609-2617`).
  - A count stated as "about" or "approximately" in a non-report document is graded C
    (`extractor/datapoints.py:1092-1094`, `:1111-1113`).
  - A count printed "in thousands" is scaled (`extractor/datapoints.py:899-903`).
- **Checks after extraction:** NUM-05 (hard): a whole number (`extractor/output_checks.py:522-525`).
  NUM-04 (soft): 1..5,000,000 (headcount), 0.5..5,000,000 (FTE). NUM-13 (soft): FTE not more than
  1.10 × headcount (`extractor/output_checks.py:609-616`). CORE-02/03 (hard) for document values.
  In the run: headcount 778 Pass, 73 Review, 55 Fail (hard).
- **Delivery gate:** hard-fail filter; fiscal year 2025.
- **Gaps:** no check of the date of the count (year end, average, or the day a register was read).
  A Brønnøysund count is "null when 0-4" and is the register's current count, not a year-end
  count. NUM-13 is soft.

### `revenue_by_segment`, `staff_by_segment`, `revenue_by_country`, `staff_by_country`

- **Delivered as:** not delivered.
- **Summary:** a breakdown that does not add up to the company total within 5% is emptied
  (`extractor/datapoints.py:2842-2862`). NUM-08 (soft) tests the same 5%
  (`extractor/output_checks.py:549-566`). A breakdown printed as percentages is not stored
  (`extractor/datapoints.py:994-998`).

---

## Cross-field checks that exist

| Check | Fields | Where | Effect |
|---|---|---|---|
| Identity check: report country and legal name vs company list | all report values | `extractor/datapoints.py:1622` | grade C (not a gate) |
| Reject another company's report: country **and** name differ | all report values | `extractor/datapoints.py:1591`, `:2169` | values not used |
| Revenue ≠ EBITDA; revenue not a profit line | revenue, ebitda | `extractor/datapoints.py:837` | drop |
| ISIN in GLEIF's map for the LEI | isin, lei | `extractor/datapoints.py:1861` | grade A |
| Fiscal-year label fits the year end | fiscal_year, fiscal_year_end | `extractor/datapoints.py:2542` | corrected |
| Year end not in the future | fiscal_year_end, fiscal_year | `extractor/datapoints.py:3032` | cleared |
| FTE ≤ 1.10 × headcount (NUM-13, soft) | fte, headcount | `extractor/output_checks.py:609` | score only |
| Breakdown adds up to the total (5%) | breakdowns, revenue, headcount | `extractor/datapoints.py:2842`; NUM-08 | emptied |
| Price within 366 days of the year end | share_price, fiscal_year_end | `extractor/datapoints.py:1924` | no band |
| Ultimate parent is not the company itself | ultimate_parent, legal_name | `extractor/datapoints.py:2308-2311` | dropped |

## Cross-field checks that are missing

- Revenue and total assets in the same currency (Financials has one `currency` column).
- `reporting_currency` vs the currency of the figures.
- Revenue vs total assets vs market cap (scale errors between them).
- `fiscal_year` vs `fiscal_year_end` as an output check.
- Country delivered vs the country of the exchange, ISIN prefix, or head-office city.
- LEI vs ISIN when the ISIN is not in GLEIF's map.
- Website domain vs company name.
- Company-list fallbacks (LEI, ISIN, business id, country) vs anything.
- Any bounds on Financials values at delivery.
