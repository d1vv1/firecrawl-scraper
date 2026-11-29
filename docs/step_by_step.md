# Step by step: running the FY2025 extraction

Run everything from the `firecrawl-scraper` repo folder in PowerShell. Every `-dry` step is free: no AI, no credits.
Pictures: `diagrams/process.png` (the steps) and `diagrams/architecture.png` (what runs where). What each mode and script does: `modes_and_scripts.md`.

## A. Set up (once)

1. Open PowerShell in the `firecrawl-scraper` repo folder.
2. Create the Python environment:
   ```powershell
   py -3.12 -m venv .venv
   .\scripts\run_fy2025.ps1 setup
   ```
3. Copy `.env.example` to `.env` and fill in:
   - `LOCAL_REPORTS_DIR`: the "2025 Reports" folder.
   - `LLM_PROVIDER=vertex`, `VERTEX_PROJECT`, `VERTEX_MODEL`: the AI model.
   - `REF_ROLES_XLSX`: the full path of `ref_roles.xlsx` (default `../../Reports/ref_roles.xlsx`).
   - `LEGAL_SOURCE_RULES`: `true` once legal confirms (company data only).
   - The FY2025 scripts need no `FIRECRAWL_API_KEY`; Firecrawl stays in the code but is not used.
4. Sign in to Google for the AI: `gcloud auth application-default login`.
5. Check the code: `.\scripts\run_fy2025.ps1 tests` (2 known failures are fine).

## B. Test one company first

Before any list, run one company you know:

```powershell
.\scripts\test_one_company.ps1 -Name "Aalberts NV" -Country NL
```

- **CHECK** means a mode was skipped; read its reason in the review file. **FAIL** means stop and look at the output above the table.
- When the dry runs are OK, run it for real (one company, small cost):
  ```powershell
  .\scripts\test_one_company.ps1 -Name "Aalberts NV" -Country NL -Real
  ```
- `-Modes pay,lti` tests only some modes. `-Lei <LEI>` matches more exactly.
- To test a company of your own list as you filled it (its `roles` / `fields` included):
  `.\scripts\test_one_company.ps1 -List data\dach.xlsx -CompanyId <its company_id>`

## C. Make your input file

1. Copy a template from `templates\inputs\` (columns explained in its README):
   - pay, LTI, STI: `companies_pay_lti_sti.xlsx` (company_id, company_name, country, lei, roles, fields);
   - company data: `companies_datapoints.xlsx` (its `fields` column works the same way).
2. Delete the example rows and add your companies. Keep it as Excel, or save as **CSV UTF-8**.
   - To get only some roles or pay fields for a company, fill its `roles` and/or `fields` cells
     (names from the Roles and Pay fields sheets), e.g. `ceo,cfo` and `base_salary`. Leave them
     empty for a normal run. The pay run reads them per company.
3. Use one short region name per file, e.g. `dach`. Run ids come from it.

## D. Pay (per region)

1. `.\scripts\run_fy2025.ps1 pay-dry -Region dach -Companies data\dach.csv`
   Check: each company found its report.
2. `.\scripts\run_fy2025.ps1 pay-run -Region dach -Companies data\dach.csv -Limit 5`
   Check `output\pay_roles\dach-role\summary.csv`. Then run again without `-Limit` (done companies are skipped).
   For the Pro run add `-Model google/gemini-2.5-pro`.
3. `.\scripts\run_fy2025.ps1 pay-annual -Region dach -Companies data\dach.csv`
   Reads the annual report of companies with no remuneration report.
4. `.\scripts\run_fy2025.ps1 pay-gapfill -Region dach`
   Asks again only the flagged cells.
5. `.\scripts\run_fy2025.ps1 pay-fix -Region dach`
   Free checks of scale, quotes and tables.
6. Read `role_review.csv` in each run folder. If you approve roles in `ref_roles.xlsx`:
   `.\scripts\run_fy2025.ps1 pay-remap -Region dach`
7. With a golden sample: `.\scripts\run_fy2025.ps1 pay-score -Region dach -Golden data\golden_dach.csv`

## E. LTI and STI (per region)

1. `.\scripts\run_fy2025.ps1 lti-dry -Region dach -Companies data\dach.csv`
2. `.\scripts\run_fy2025.ps1 lti-run -Region dach -Companies data\dach.csv`
   Check `output\lti\dach-lti\summary.csv`: `error`, `ok_with_errors` first.
3. Same for STI: `sti-dry`, then `sti-run` (`output\sti\dach-sti\`).

## F. Company data and ownership (per region)

Uses official APIs first, then the exact local annual report's indexed `.md`. No Firecrawl or web
search is used. Missing reports or missing `.md` files are listed for review.

1. `.\scripts\run_fy2025.ps1 company-dry -Region dach -Companies data\dach_company.csv`
   Check the planned steps and the review file.
2. `.\scripts\run_fy2025.ps1 company-run -Region dach -Companies data\dach_company.csv`
3. If ownership is needed: `.\scripts\run_fy2025.ps1 company-ownership -Region dach -Companies data\dach_company.csv`
4. `.\scripts\run_fy2025.ps1 company-checks -Region dach`
   Read `output\dach_datapoints_checks.md` and fill the spot-check sheet.
5. `.\scripts\run_fy2025.ps1 company-combine -Region dach`
6. For values still missing: `.\scripts\run_fy2025.ps1 company-gaps -Region dach`, then
   `company-run -Companies data\rerun_dach.csv`.

## G. Last: CDP workbook and push (all regions together)

1. Build:
   ```powershell
   .\scripts\run_fy2025.ps1 cdp-excel -PayRun dach-role-gapfill,dach-annual-gapfill -NamesFrom data\CDP_data_push1.xlsx -Fx data\fx_rates.csv -Reference data\CDP_data_combined_push1_push2_push3.xlsx
   ```
   List every region's runs after `-PayRun`.
2. Compare with the pay already in CDP (role ranges by region and country):
   ```powershell
   .\scripts\run_fy2025.ps1 ranges -PayRun dach-role-gapfill,dach-annual-gapfill -Reference data\CDP_data_combined_push1_push2_push3.xlsx -Fx data\fx_rates.csv
   ```
   Open `output\cdp\pay_ranges_<date>.xlsx`: Beyond range first, then By region.
   A full-year value past a fence needs a look; part-year values are often low.
3. Read the three files in `output\cdp\`:
   - `pay_values_<date>.xlsx`: Value checks, Outliers, Review first.
   - `CDP_data_<date>_held.xlsx`: lines left out and why.
   - `CDP_data_<date>.xlsx`: what will be sent.
   Fix a wrong value in the run (re-run, `pay-fix`), never in the workbook.
4. `.\scripts\run_fy2025.ps1 push-companies-dry -CdpFile output\cdp\CDP_data_<date>.xlsx`
   Review the plan file, then run the `--apply` command it prints.
5. `.\scripts\run_fy2025.ps1 push-pay-dry -CdpFile output\cdp\CDP_data_<date>.xlsx -UploadedBy <your email>`
   Review, run its `--apply`. Someone else promotes the upload in CDP.

## If something fails

- **Company not found:** test it with `test_one_company.ps1`; add the LEI to the input file.
- **A step stopped halfway:** run the same command again; it resumes.
- **`error` rows:** run the same step again with `-RetryFailed` (pay-run, lti-run, sti-run).
- More detail: `docs/run_commands.md` (every step), `docs/extraction_guide.md` (what to check and why).

## Review file

Each local extraction writes `not_run_review.csv` in its run folder. After each script step,
`output\not_run_review.xlsx` combines those rows. It lists companies skipped because the required
report or its indexed `.md` is missing, with the report filename when one was found. No web search
is started for those companies; check the file and resolve the report issue before rerunning.
