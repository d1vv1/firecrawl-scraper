# Modes and scripts: what each one does

All commands run from the `firecrawl-scraper` repo folder. Pictures: `diagrams/process.png` (the
order of the steps) and `diagrams/architecture.png` (what runs where).

## The modes

| Mode | What it gives | Reads | Input template | Output |
|---|---|---|---|---|
| **Pay** (`pay_roles`) | Pay per person and role: base, bonus, LTI, pension, fees, targets | the matched remuneration report's `.md` (or annual report `.md`) | `companies_pay_lti_sti.csv` | `output\pay_roles\<run>\` |
| **LTI** (`lti`) | Long-term incentive plans, who is in them, their targets | the matched annual/remuneration report's `.md` | `companies_pay_lti_sti.csv` | `output\lti\<run>\` |
| **STI** (`sti`) | Bonus plans and their criteria | the matched remuneration/annual report's `.md` | `companies_pay_lti_sti.csv` | `output\sti\<run>\` |
| **Company data** (`datapoints`) | 41 company fields: identifiers, revenue, assets, staff, ownership... | official APIs first, then the matched annual report's `.md` | `companies_datapoints.xlsx` | `output\<region>_datapoints.csv` |
| **Values check** (`pay_values`) | Every pay value with a value check, an outlier flag and review flags | the pay runs | none | `output\cdp\pay_values_<date>.xlsx` |
| **Pay ranges** (`pay_ranges`) | Each role's pay range (min, P5, quartiles, median, P95, max, fences) by region and country, from the pay already in CDP; every new value placed in it | the pushed CDP workbooks, the pay runs | none | `output\cdp\pay_ranges_<date>.xlsx` |
| **CDP workbook** (`cdp_excel`) | CDP's Excel template filled; a list of what was held back and why | the pay runs, the combined company data | none | `output\cdp\CDP_data_<date>.xlsx` |
| **Push** (`push_to_cdp.py`) | A plan of what would be written to CDP; writes only with `--apply` | the CDP workbook | none | a plan file |

Every company list can be a CSV or an Excel file (`companies_pay_lti_sti.xlsx` lists the roles
and fields you can type).

The scripts pass `--md-only` (pay/LTI/STI) or `--local-only` (company data). Missing required
reports or `.md` files are listed in per-run `not_run_review.csv` files and combined into
`output\not_run_review.xlsx`. The scripts do not use Firecrawl.

### Pay: its ways of running

| Way | When |
|---|---|
| `role` (main) | first run of a region: all pay of the required roles |
| per company, from your list | the list's `roles` / `fields` columns: only those roles and/or pay fields for that company (e.g. `ceo,cfo` + `base_salary`); empty cells = the run's roles, every field. No script option needed: `pay-run` reads them |
| `role --source annual` | companies with no remuneration report, only an annual report |
| `gapfill` | after a role run: asks the AI again only the cells the checks flagged |
| free fixes: `--fix-scale`, `--recheck`, `--table-check`, `--remap` | after a run, no AI: fix units, re-grade quotes, compare with the tables, re-map roles after `ref_roles.xlsx` changed |

### How a value gets checked

1. **In the run:** the quote must be found in the report; a figure the AI added up is blanked;
   a value 1,000× off is fixed; Camelot's table reading is compared with the AI's.
2. **Values check:** value against its printed figure, size limits, outliers.
   **Pay ranges** (with `-Reference`): value against the same role's range in the pay already in
   CDP (country, else region, else all regions). A full-year value far outside it (extreme) is kept
   out like an outlier; below/above range, and extreme part-year values, are review flags.
3. **CDP workbook:** CDP's own rules (with `-Fx`); a flagged value is left out, a flagged base
   salary holds the whole line. Every line left out is in `_held.xlsx` with its reason.
4. **Push dry run:** CDP's rules again before anything is written.

## The scripts

### `scripts\test_one_company.ps1`: try one company first

```powershell
.\scripts\test_one_company.ps1 -Name "Aalberts NV" -Country NL
.\scripts\test_one_company.ps1 -Name "Aalberts NV" -Country NL -Real
```

1. Makes a one-row input file for the company.
2. Looks the company up in the reports folder.
3. Runs each mode as a dry run (free); with `-Real` runs it for real (one company, small cost) and
   builds the CDP workbook from it.
4. Prints one line per mode: **OK**, **CHECK** (worked, read the note) or **FAIL**.

Options: `-List <your file> -CompanyId <id>` (test that row of your list, its `roles` / `fields`
included), `-Modes pay,lti` (only these), `-Lei <LEI>` (exact match), `-MaxCredits 30` (company
data web budget).

### `scripts\run_fy2025.ps1`: run a step for a whole list

```powershell
.\scripts\run_fy2025.ps1 <step> -Region <name> -Companies <file.csv>
```

| Step | Does |
|---|---|
| `setup`, `tests` | install packages; run the tests |
| `pay-dry`, `pay-run` | pay role run (dry / real) |
| `pay-annual-dry`, `pay-annual` | pay from the annual report for the companies that need it (found automatically) |
| `pay-gapfill`, `pay-fix`, `pay-remap`, `pay-score` | ask flagged cells again; free fixes; re-map roles; score against a golden sample |
| `lti-dry`, `lti-run`, `sti-dry`, `sti-run` | LTI and STI |
| `company-dry`, `company-run`, `company-ownership` | company data, ownership fields |
| `company-checks`, `company-combine`, `company-gaps` | checks and spot check; merge into the combined file; list of values still missing |
| `values`, `ranges`, `cdp-excel` | values workbook; pay ranges against the pushes (`-Reference`); CDP workbook |
| `push-companies-dry`, `push-pay-dry` | push plans (you run the `--apply` they print) |

Useful options: `-Limit 5` (first five only), `-Only id1,id2`, `-Model google/gemini-2.5-pro`
(Pro run), `-RetryFailed`, `-PayRun a,b` (runs for the CDP steps), `-Fx`, `-NamesFrom`.

**Run names** come from `-Region`: `dach-role`, `dach-role-gapfill`, `dach-annual`, `dach-lti`...
Running a step again with the same name continues it; finished companies are skipped.

## Files you need besides the input list

| File | Where | Used by |
|---|---|---|
| Reports folder ("2025 Reports") | `LOCAL_REPORTS_DIR` in `.env` | every mode |
| `ref_roles.xlsx` (roles and titles) | `REF_ROLES_XLSX` in `.env` (default `..\..\Reports\ref_roles.xlsx`) | pay, LTI, STI |
| FX rates (`fx_rates.csv`) | `-Fx` | CDP workbook |
| Earlier CDP workbooks | `-NamesFrom` | CDP workbook (CDP's company names) |
| Pushed CDP workbooks (e.g. `CDP_data_combined_push1_push2_push3.xlsx`) | `-Reference` | pay ranges |
| Golden sample | `-Golden` | pay score |
