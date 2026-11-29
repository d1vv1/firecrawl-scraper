# CDP push: the last step of the extraction

The CDP team's Excel push kit (`cdp_excel_push`, received 29 Nov 2026), kept as they sent it:
`push_to_cdp.py`, `cdp_rules.py`, `cdp_roles.py`, `cdp_role_taxonomy.json`, the template
`CDP_data.xlsx`, `FILLING_GUIDE.md` and their README (`README_cdp_team.md`). Don't edit these
files here; take a new copy from the CDP team instead.

## The steps

**1. Build the workbook from the runs** (no AI, nothing pushed)

```powershell
.venv\Scripts\python -m extractor.cdp_excel --pay-run combined_fy2025 --names-from "<earlier CDP_data.xlsx>" --fx "<fx_rates_yearly.csv>" --reference "<pushed CDP_data.xlsx>"
```

- `--pay-run`: the pay_roles runs (repeatable; a later run wins for a company).
- `--datapoints`: the combined company data (default `output/fy2025_runs_datapoints.csv`).
- `--names-from`: earlier pushed workbooks. Their Companies sheet has the names CDP holds, and pay
  rows find their company in CDP **by name**. Without it, a company CDP holds under another
  spelling gets its pay rows skipped.
- `--reference`: the CDP workbooks already pushed. Each pay value is placed in its role's range
  there (`extractor.pay_ranges`); a full-year value far outside it is kept out, others are flagged.
- `--fx`: CDP's FX table (`currency_code,year,rate_to_usd`). With it, CDP's anomaly and business
  rules are applied while building: an optional field that trips one is emptied, a row whose base
  salary trips one is held.

It writes three files in `output/cdp/`:

- `pay_values_<date>.xlsx` (`extractor.pay_values`, also runnable on its own): every pay value of
  the runs with its **Value check** (against the printed figure, sizes, totals), **Outlier** (within
  field, role and currency) and **Review flags** (ratios to base, targets, currency). A value check
  or an outlier keeps the value out of the CDP workbook; a flagged base salary holds the line.
- `CDP_data_<date>.xlsx`: the template, filled.
- `CDP_data_<date>_held.xlsx`: every pay line left out and why, the fields emptied (and why), and
  the group lines whose `aggregate_excludes` was inferred.

**2. Read the values workbook and the held file.** In `pay_values_<date>.xlsx`: Value checks,
Outliers (an outlier is a candidate, not a proven error: a value that is right can be released by
fixing the run, not by editing the workbook), Review first. In the held file: "role proposed by
the AI, to be approved" (approve in `ref_roles.xlsx`, then `pay_roles --remap`) and "Totals
without excludes".

**3. Push** (needs `pip install -r cdp_push/requirements.txt` and `gcloud auth application-default login`)

```powershell
.venv\Scripts\python cdp_push/push_to_cdp.py companies --file output/cdp/CDP_data_<date>.xlsx --project allshares-data-ingest --dataset compensation_data_prod
```

The first run is a dry run: it writes `plan-companies-<run_id>.jsonl` and changes nothing. Review
it, then run the `--apply --run-id ... --plan-hash ...` command it prints. Do the same for `pay`,
with `--uploaded-by <your email>`. The pay upload is staged; **someone else** promotes it in CDP.

Companies go first: the pay rows find their company in CDP by name.

## What the converter decides (the CDP team's rules of 28 Nov 2026)

| Line | Goes |
|---|---|
| executive with a CDP role id mapped in code | yes |
| executive whose role the AI proposed | held until approved |
| executive / key-management total with a headcount | yes, as `MGMT`, `is_aggregated` TRUE |
| total without a headcount | held |
| board seat, board total | held until the board template |
| auditor | left out |
| no clean base salary, base 0, no ISO currency, not FY2025 | held |

A cell is used only when its quote was found, the table check did not disagree, it is not
negative, and it has no value check, no outlier flag and (with `--reference`) no extreme band
against its role's range in the pay already in CDP. Amounts go in full units; targets and
maximums as a percent of base salary.

## Known issue in the push script (for the CDP team)

`push_to_cdp.board_seat` treats "Member of the Board of Management" (the German *Vorstand*, an
executive board) as a board seat, because its exception covers "executive board" and "management
board" but not "Board of Management". On the FY2025 runs that skips 30 executive lines. Ask the
CDP team to add the wording; the converter writes the title as printed and doesn't work around it.

Sector is left empty: CDP's `normalize_sector` maps every sub-sector the runs give to `other`.
