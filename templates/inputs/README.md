# Input file templates, one per mode

Each file has the header the runner reads and one example row: a made-up company whose LEI
(`ZZZZ00EXAMPLE0000070`) and ISIN (`XX000EXAMPL0`) have valid check digits but belong to no one,
so the example never picks up a real company's reports. Copy the file, delete the example row,
fill in your companies. Every company list can be a CSV or an Excel file (`.xlsx`: the sheet named
*Companies*, else the first sheet). Save CSVs as **UTF-8** (Excel: *CSV UTF-8*). Columns not
listed for a mode are ignored by it.

| Mode | Template | Passed with |
|---|---|---|
| Company data + pay (`extractor.datapoints`) | `companies_datapoints.xlsx` (or `.csv`) | first argument: `python -m extractor.datapoints <file>` |
| Pay per role (`extractor.pay_roles`) | `companies_pay_lti_sti.xlsx` (or `.csv`) | `--companies <file>` |
| LTI (`extractor.lti`) | `companies_pay_lti_sti.xlsx` (or `.csv`) | `--companies <file>` |
| STI (`extractor.sti`) | `companies_pay_lti_sti.xlsx` (or `.csv`) | `--companies <file>` |
| Golden sample for scoring a pay run (`extractor.pay_roles_score`) | `golden_pay_roles.csv` | `--golden <file>` |
| Value ranges for the company-data checks (`extractor.output_checks`) | `ranges.json` | `--ranges <file>` |
| FX rates for CDP's rules and the pay ranges (`cdp_excel`, `pay_ranges`) | `fx_rates.csv` | `--fx <file>` (script: `-Fx`) |
| CDP names of companies already in CDP (`extractor.cdp_excel`) | `cdp_push/CDP_data.xlsx`, sheet Companies | `--names-from <file>` (script: `-NamesFrom`) |
| Pay already pushed to CDP, the reference for each role's pay range (`pay_ranges`, `cdp_excel`) | the pushed `CDP_data*.xlsx` workbooks (CDP template, sheet Pay) | `--reference <file>`, repeatable (script: `-Reference a.xlsx,b.xlsx`) |

Every runner also needs the reports in the local folder (`LOCAL_REPORTS_DIR` in `.env`); the
company list only says *which* companies to run.

## companies_datapoints.xlsx / .csv (datapoints)

Use the Excel version: its **Fields** sheet lists every field and group name you can type in `fields`.
The example row asks Acme for `revenue,headcount,ownership` only (8 fields).

| Column | Needed | What to put |
|---|---|---|
| `company_id` | yes (or `isin`) | your stable id for the company, e.g. `acme-holding-ag-1a2b3c4d`. Without it the id is made from the name and ISIN. Several rows with one id = one company |
| `company_name` | yes | the company's name |
| `country` | best | ISO-2 code (`DE`, `GB`, `SE`). Empty or `(none)` = unknown. `country_code` also works |
| `segment` | no | free label (e.g. `Large Cap`); `tier` also works |
| `lei` | best | 20 characters. Finds the ESEF filing, GLEIF data and the report on disk |
| `isin` | no | 12 characters; one per row |
| `business_id` | no | the register number (Companies House, Brønnøysund, PRH...) |
| `website` | no | `acme.de` or a full URL; skips the website search |
| `annual_report_url` | no | a PDF/xhtml link, a `gs://` path or a `file:` path; skips the report search |
| `remuneration_report_url` | no | as above, for the remuneration report |
| `run_required` | no | `Pay Data` (pay fields only), `Company Data` (company fields only), `Company and Pay Data`; empty = everything |
| `fields` | no | only these data points, comma-separated, in quotes when more than one: names (`"revenue,headcount"`) or groups `pay`, `company`, `ownership`, `listing`, `financials`, `staff`; `all` or empty = every field. Applies together with `run_required`: only fields both allow (`revenue` with `Pay Data` asks for nothing) |

Company-data scripts ask official APIs first; a field answered by an API is not asked again from
the report. A row that asks only API fields does not open a report. Otherwise the exact annual
report's indexed `.md` is used. Missing reports or `.md` files are listed in
`output\not_run_review.xlsx` for review. The input columns do not change.

## companies_pay_lti_sti.xlsx / .csv (pay_roles, lti, sti)

Use the Excel version: its **Roles** and **Pay fields** sheets list every name you can type.
Either file works with `--companies`.

| Column | Needed | What to put |
|---|---|---|
| `company_id` | best | as above. Empty: an id `noid-<name>-<cc>` is made (and logged) |
| `company_name` | yes | used to find the report on disk when there is no LEI match |
| `country` | yes | ISO-2 code; `--countries SE,NO` filters on it |
| `lei` | best | the most exact way to find the company's reports on disk |
| `roles` | no | only these roles for this company, comma-separated: role codes (`ceo`, `cfo`, `board_member`...) or detailed roles (`exco_member`, `former_ceo`...). Empty = the run's roles (the required roles) |
| `fields` | no | only these pay fields for this company, comma-separated (`base_salary`, `sti_paid`, `lti_vested`...). Empty = every field |

| `roles` | `fields` | The pay run asks for this company |
|---|---|---|
| empty | empty | the run's roles, every field (a normal run) |
| `cfo,deputy_ceo` | empty | only the CFO and deputy CEO, every field |
| empty | `base_salary,sti_paid` | every pay line, only base salary and STI paid |
| `ceo,cfo` | `base_salary` | only the CEO's and CFO's base salary |

A wrong name stops the run before it starts and names the company. `roles` and `fields` change
only the pay run; LTI and STI read the same file and ignore them. Other columns are ignored too
(gs:// links and `run_required` included: these modes read the reports on disk only).

## golden_pay_roles.csv (pay_roles_score)

One row per pay line a person read from the report, **verbatim**. Only the companies in the
file are scored.

| Column | What to put |
|---|---|
| `company_id` | as in the run |
| `role_title` | the title as printed |
| `person_name` | as printed; the run's line is paired by name first |
| `role_detail`, `role_code` | from `ref_roles.xlsx` (sheet `role_details`, `roles`), e.g. `ceo` |
| `role_disclosure` | from `ref_roles.xlsx` sheet `disclosure` (e.g. `individual`) |
| `is_aggregated`, `aggregate_headcount` | `TRUE` with a number for a group line ("other members") |
| `period_coverage`, `months_in_role` | from `ref_roles.xlsx` sheet `period_coverage` (e.g. `full_year`); months only for part of the year |
| `pay_currency`, `units` | as printed: `EUR`, `thousands` |
| pay columns (`base_salary` ... `total_remuneration`) | the figures as printed, in `units`; empty when the report has none |
| `sti_target_value` ... `lti_max_basis` | the figure and its basis: `pct_of_base`, `amount`, `pct_of_target`, `months_of_salary` |
| `page` | the PDF page (1 = first page of the file) |
| `note` | anything to explain |

## ranges.json (output_checks)

`{"field": [min, max]}` in full units of the local currency; replaces the defaults for the
fields given (defaults: `extractor/output_checks.py`, `DEFAULT_RANGES`).

## fx_rates.csv (cdp_excel, pay_ranges)

`currency_code,year,rate_to_usd`: USD per one unit of the currency, one row per currency and
year. Use CDP's own table (`fx_rates_yearly`) so the checks here match CDP's. The pay ranges
compare roles across currencies in USD, so they need it too.

## Reference workbooks (pay_ranges, cdp_excel)

No template: these are the `CDP_data*.xlsx` workbooks you already pushed to CDP (same layout as
`cdp_push/CDP_data.xlsx`). Their Pay sheet is the reference pay each role's range is built from
(by region and country). Give every pushed workbook: `-Reference push1.xlsx,push2.xlsx,push3.xlsx`.

## Before running

- Each runner has `--dry-run`: it reads your file and the reports and says what it would do,
  without AI calls or credits. Run it first on a new file.
- `pay_roles`, `lti` and `sti` also need the role workbook `ref_roles.xlsx` (`REF_ROLES_XLSX` in
  `.env`); it is not a per-run input.
