# Run commands: what to run, and when

Every command below is a step of `scripts/run_fy2025.ps1`, run from the repo folder in PowerShell.
The script prints the Python command it runs, so you can also copy that and run it yourself.
Input files: `templates/inputs/` (one template per mode, columns explained in its README). Why
each step exists and what to check: `docs/extraction_guide.md`.

**Rules for every step**

- Run the `-dry` step first on every new company list: no AI, no credits. Read what it prints.
- Try a few companies first: add `-Limit 5` (or `-Only id1,id2`), read the output, then run the rest.
- Use one `-Region` name per list (`uk`, `se`, `dach`, `nordics`, `benelux`). The run ids come from
  it, so later steps find earlier ones. Re-running a step with the same `-Region` resumes it:
  finished companies are skipped, and the AI's answers are cached.
- Nothing here writes to CDP. The push steps are dry runs; you run the `--apply` they print.
- The extraction scripts use the report's indexed `.md` and write per-run `not_run_review.csv`
  files. They combine these into `output\not_run_review.xlsx` after each extraction step.

## 0. Once, before the first run

| When | Run | Then check |
|---|---|---|
| new machine or new code | `.\scripts\run_fy2025.ps1 setup` | `.env` has `LOCAL_REPORTS_DIR`, the model settings, `REF_ROLES_XLSX`; decide `LEGAL_SOURCE_RULES` (guide, L1) |
| after pulling code | `.\scripts\run_fy2025.ps1 tests` | 2 known failures only (a missing golden CSV, a Windows timing test) |

## 1. Pay (task 1.2.1), per region

Input: `companies_pay_lti_sti.xlsx` (or `.csv`). Its `roles` and `fields` columns target single
companies (only those roles and/or pay fields); empty = a normal run. The steps below read them.

| Order | When | Run | Then check |
|---|---|---|---|
| 1 | new list | `.\scripts\run_fy2025.ps1 pay-dry -Region dach -Companies data\dach.csv` | each company found its report; count `no_local_report` |
| 2 | dry run looks right | `.\scripts\run_fy2025.ps1 pay-run -Region dach -Companies data\dach.csv` (add `-Model google/gemini-2.5-pro` for the Pro run) | `output\pay_roles\dach-role\summary.csv`: `ok`, `no_lines`, `error` |
| 3 | after 2 | `.\scripts\run_fy2025.ps1 pay-annual-dry -Region dach -Companies data\dach.csv`, then `pay-annual` | picks the companies of step 2 with only an annual report on disk (`annual_only:`) and reads their annual report |
| 4 | after 2 and 3 | `.\scripts\run_fy2025.ps1 pay-gapfill -Region dach` | writes `dach-role-gapfill` (and `dach-annual-gapfill`); asks again only the cells the checks flagged |
| 5 | after 4 | `.\scripts\run_fy2025.ps1 pay-fix -Region dach` | free: scale, quotes and tables checked again in place |
| 6 | when you have a golden sample | `.\scripts\run_fy2025.ps1 pay-score -Region dach -Golden data\golden_dach.csv` | bars: required roles 100%, role code ≥95%, exact ≥95%, wrong ≤2% |
| 7 | read `role_review.csv`; approve roles in `ref_roles.xlsx` | `.\scripts\run_fy2025.ps1 pay-remap -Region dach` | free: the runs' roles mapped again with the new workbook |

## 2. LTI and STI, per region

Input: the same `companies_pay_lti_sti.csv`. Any time after the reports are on disk; independent
of the pay steps.

| Order | Run | Then check |
|---|---|---|
| 1 | `.\scripts\run_fy2025.ps1 lti-dry -Region dach -Companies data\dach.csv` | pages picked per company |
| 2 | `.\scripts\run_fy2025.ps1 lti-run -Region dach -Companies data\dach.csv` | `output\lti\dach-lti\summary.csv`: `error`, `ok_with_errors`, `*_unconfirmed` first |
| 3 | `.\scripts\run_fy2025.ps1 sti-dry ...`, then `sti-run ...` | the same, in `output\sti\dach-sti\` |

## 3. Company data and ownership (tasks 1.1, 1.3), per region

Input: `companies_datapoints.xlsx` (or `.csv`). The script uses official APIs first, then the
matched local report's `.md`. It spends no Firecrawl credits. Companies with no annual report or
without Markdown for that report are skipped and listed in the review file.

| Order | When | Run | Then check |
|---|---|---|---|
| 1 | new list | `.\scripts\run_fy2025.ps1 company-dry -Region dach -Companies data\dach_company.csv` | the steps and worst-case credits per company |
| 2 | dry run looks right | `.\scripts\run_fy2025.ps1 company-run -Region dach -Companies data\dach_company.csv` | `output\dach_datapoints.csv` |
| 3 | ownership asked for | `.\scripts\run_fy2025.ps1 company-ownership -Region dach -Companies data\dach_company.csv` | `output\dach_own_datapoints.csv` |
| 4 | after 2 (and 3) | `.\scripts\run_fy2025.ps1 company-checks -Region dach` (add `-Ranges data\ranges.json`) | `<run>_checks.md`: no Fail (hard); fill the spot-check sheet |
| 5 | checks read | `.\scripts\run_fy2025.ps1 company-combine -Region dach` | merged into `output\fy2025_runs_datapoints.csv` |
| 6 | values still missing | `.\scripts\run_fy2025.ps1 company-gaps -Region dach`, then `company-run -Companies data\rerun_dach.csv` | each company re-run only for its missing fields |

## 4. Last: the CDP workbook and the push (all regions together)

Run when every region's pay, LTI/STI and company steps are done and checked.

| Order | Run | Then check |
|---|---|---|
| 1 | `.\scripts\run_fy2025.ps1 values -PayRun dach-role-gapfill,dach-annual-gapfill,uk-role-gapfill` | `output\cdp\pay_values_<date>.xlsx`: Value checks, Outliers, Review first. Fix a wrong value in the run (re-run, `pay-fix`), not in the workbook |
| 1b | `.\scripts\run_fy2025.ps1 ranges -PayRun dach-role-gapfill,dach-annual-gapfill -Reference data\CDP_data_combined_push1_push2_push3.xlsx -Fx data\fx_rates.csv` | `output\cdp\pay_ranges_<date>.xlsx`: each role's range (by region and country) from the pay already in CDP, and where every new value falls: within quartiles, high/low, beyond range. Read Beyond range first |
| 2 | `.\scripts\run_fy2025.ps1 cdp-excel -PayRun dach-role-gapfill,dach-annual-gapfill,uk-role-gapfill -NamesFrom data\CDP_data_push1.xlsx -Fx data\fx_rates.csv -Reference data\CDP_data_combined_push1_push2_push3.xlsx` | `output\cdp\CDP_data_<date>.xlsx` and `_held.xlsx`: why each line was left out. With `-Reference`, a full-year value far outside its role's range in CDP's pay is kept out too |
| 3 | `.\scripts\run_fy2025.ps1 push-companies-dry -CdpFile output\cdp\CDP_data_<date>.xlsx` | the plan file; then run its `--apply` command yourself |
| 4 | after the companies are applied | `.\scripts\run_fy2025.ps1 push-pay-dry -CdpFile output\cdp\CDP_data_<date>.xlsx -UploadedBy <your email>` | the plan file; run its `--apply` yourself; someone else promotes the upload in CDP |

`-PayRun`: list every region's final runs; when two runs hold the same company, the later one in
the list wins. Step 2 runs step 1 again itself (the values workbook is written next to the CDP
workbook), so step 1 alone is for reviewing before you build.

## Order at a glance

```
setup, tests (once)
  └─ per region:  pay-dry → pay-run → pay-annual-dry → pay-annual → pay-gapfill → pay-fix
                  (pay-score when there is a golden sample; pay-remap after role approvals)
                  lti-dry → lti-run,  sti-dry → sti-run
                  company-dry → company-run (→ company-ownership) → company-checks → company-combine
                  (company-gaps → company-run on the gaps list)
  └─ all regions: values → ranges → cdp-excel → push-companies-dry → (apply) → push-pay-dry → (apply) → promote
```
