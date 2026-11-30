# Validation by field

As of 30 Nov 2026. Basis: the delivered workbook `output/cdp/CDP_data_20261129.xlsx`
(built 29 Nov 2026, 23:10) and the code on branch `lti-extraction` on 30 Nov 2026.

These files list, field by field, every check applied to the data the client receives.
Each claim cites the code as `path:line`. Line numbers are for the code as of 30 Nov 2026.

| File | Covers |
|---|---|
| [company_fields.md](company_fields.md) | Identity, listing, country, website, sector, fiscal year, financials, headcount. Delivered in the Companies and Financials sheets. |
| [pay_fields.md](pay_fields.md) | Executive pay. Delivered in the Pay sheet, which comes from the pay_roles runs, not from the datapoints run. Also a section on pay checks in the datapoints run, which are not delivered. |
| [ownership_fields.md](ownership_fields.md) | Largest holders, controlling owner, ownership type, PE stake, ultimate parent. Delivered in the Ownership sheet. |

## Where the delivered data comes from

`extractor/cdp_excel.py` builds the workbook (module docstring, `extractor/cdp_excel.py:1-44`).

- **Companies, Financials, Ownership** come from the combined datapoints run
  (`output/fy2025_runs_datapoints.csv`) and its checks file
  (`output/fy2025_runs_datapoints_checks.csv`). A company value whose status is
  "Fail (hard)" is left out (`extractor/cdp_excel.py:199-211`).
- **Pay** comes from the pay_roles runs (`output/pay_roles/<run>/companies/*.json`), with its
  own gate (`extractor/cdp_excel.py:254-365`) and the checks in `extractor/pay_values.py`.
  The datapoints run's pay rows are not used.

The delivered workbook was built before some later code changes. Where a check was added after
29 Nov 23:10, the field entry says so.

## How to read a field entry

Each field has the same parts:

- **Delivered as:** the sheet and column in the workbook, or "not delivered".
- **Sources, in order:** where the value can come from. The first source that gives a value
  usually wins. For company data, `best()` ranks by confidence grade (A > B > C), then by
  method (API/XBRL > PARSE > SCRAPE) (`extractor/datapoints.py:1806-1831`).
- **Checks while extracting:** rules that drop, change or down-grade a value as it is read.
- **Checks after extraction:** the output checks (`extractor/output_checks.py`) run on the
  finished CSV, or `extractor/pay_values.py` for pay.
- **Delivery gate:** what `extractor/cdp_excel.py` requires before a value goes into the workbook.
- **Gaps:** what is not checked.

Confidence grades: A = exact, from a register, an API or an XBRL tag. B = read from a document
and its quote was found in the text. C = not verified (quote not found, figure not in quote,
document of another year, or possibly another company's report).

## Hard and soft checks

The output checks (`extractor/output_checks.py:693-718`) are 24 checks. Each is marked hard or
soft.

- **Hard:** a failed hard check makes the value "Fail (hard)" (`extractor/output_checks.py:735-743`).
  The workbook leaves out company values with that status. The 12 hard checks are CORE-01,
  CORE-02, CORE-03, COD-01, COD-03, COD-06, NUM-01, NUM-05, NUM-06, NUM-07, DER-03, XF-01.
- **Soft:** a failed soft check lowers the value's score (Pass at 95% or more, Review at 80% or
  more, else Fail). Soft failures do **not** keep a value out of the workbook. A "Review" or
  "Fail" value is delivered.
- **n/a:** a check that does not apply, or cannot run, is "n/a". It does not count and never
  blocks. Important case: CORE-03 (quote in the source) is n/a when the source text is not
  cached on the machine that ran the checks. In the delivered run this was the case for 3,323
  company values.

Pay has its own gate. In `extractor/pay_values.py` a "Value check" or an "Outlier" keeps a pay
value out; a "Review flag" does not (`extractor/pay_values.py:21-23`, `:307-325`).

## Counts quoted in these files

Counts come from `output/fy2025_runs_datapoints.csv`, its `_checks.csv`, the delivered workbook,
its `_held.xlsx`, and `output/cdp/pay_values_20261129.xlsx`, read on 30 Nov 2026.
