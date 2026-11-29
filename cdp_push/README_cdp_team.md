# Excel → CDP push

Files:
- `CDP_data.xlsx`: one workbook with the sheets **Companies**, **Financials**, **Ownership** and **Pay**. The notes sheets give every column's rule. Delete the grey EXAMPLE rows.
- `push_to_cdp.py`: reads the workbook and writes it to CDP.
- `cdp_rules.py`: CDP's anomaly and row rules, ported from CDP.
- `cdp_roles.py` + `cdp_role_taxonomy.json`: the role normalisation the pipeline uses. It ports CDP's upload-wizard matcher onto CDP's role taxonomy.
- `FILLING_GUIDE.md`: how to fill in the workbook (also its first sheet).

## Setup
```
pip install -r requirements.txt
gcloud auth application-default login
```

## Order: companies first, then pay
Pay rows find their company by its name in CDP, so the companies must be in CDP first.

```
# 1. Companies: a dry run writes a plan file and changes nothing
python push_to_cdp.py companies --file CDP_data.xlsx --project allshares-data-ingest --dataset compensation_data_prod
#    review plan-companies-<run_id>.jsonl, then run the command it prints:
python push_to_cdp.py companies --file ... --project ... --dataset ... --apply --run-id <run_id> --plan-hash <plan_hash>

# 2. Pay: a dry run, then apply. The rows are staged in CDP's Upload Log.
python push_to_cdp.py pay --file CDP_data.xlsx --project ... --dataset ... --uploaded-by <email>
python push_to_cdp.py pay --file ... --project ... --dataset ... --uploaded-by <email> --apply --run-id <run_id> --plan-hash <plan_hash>

# 3. Promote the upload in CDP. The promoter must be someone other than --uploaded-by.
```

## What it writes
| Table | Rule |
|---|---|
| dim_companies | A new company gets a row, with CDP's id rule. An existing company is **fill-only**: values CDP already holds are kept |
| ref_company_identifiers | Insert-only: an LEI or ISIN CDP doesn't hold yet. A pair held by two live companies is marked `held_reason` |
| ref_company_financials | Insert-only: years CDP holds no row for |
| ref_company_ownership | Sheet `Ownership`: the controlling owner (the holder of 20%+ of the votes, else `widely_held`), plus CDP's legacy `ownership_type`, the listing status and `method = extracted`. Only years where CDP names no controlling owner yet; the pipeline's own MERGE |
| uploads_staging + upload_metadata | One upload with status `staged`, the same as a CDP API upload. Nothing reaches `fact_compensation` until it is promoted |

## Safeguards
- **Matching a company:** the `company_id` given, else the LEI or ISIN, else the exact CDP name.
- **Near-duplicate names** are held back, never created. To create one anyway, put the CDP id in the row or use `--create-anyway <excel row>`.
- **`--apply`** makes the plan again and writes only if its `plan_hash` matches the plan you reviewed.
- **Pay rows** are skipped, with a reason, if any of these is true: the company isn't in CDP; there's no base salary or currency; CDP has no FX rate; a CDP anomaly or rule is broken; the row duplicates another; or the row is already staged.
- **Same conversions as the pipeline:**
  - amounts scaled by `units`;
  - targets and maximums turned into % of base (`*_basis`: amount, or % / multiple of target);
  - currency words read as ISO codes (€, Swiss francs);
  - a headcount above 1 makes a group line, and group lines are sent as `MGMT`;
  - sectors normalised to CDP's names.
- **Pay rows also skipped:** board seats (board of directors or supervisory board; an executive or management board is kept), token salaries (under 1,000 USD), and companies whose CDP name doesn't normalise to its `normalized_name` (CDP's promote couldn't find them).
- **New-company names:** a name that looks like a share line or a bare label ("BIJOU BRIGITTE O.N.") is not created. Type the legal name instead.
- **Generic role titles:** an empty `role_title_generic` is set from the printed title, the same way the pipeline does. The wizard matcher's auto-accept answer is corrected by the C-suite role the title names (CEO, Deputy CEO, CFO, COO); otherwise the row gets Executive Committee Member. A group line gets Management Team Member. A given value must be a CDP taxonomy name. The plan says how each title was set (`generic_from`).
- **Source:** everything is written with `source = allshares_excel`, and `source_ref` holds the run id and the Excel row.
