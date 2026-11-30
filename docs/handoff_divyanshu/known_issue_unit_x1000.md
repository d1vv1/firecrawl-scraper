# Known issue: pay figures 1,000 times too large in the extraction data set

*Found 30 Nov 2026 while picking the worked example for the validation deck. Not fixed yet.*

## What happens

Some remuneration reports print pay in full currency units ("690,000"). For those tables the AI said the unit was "thousands", so every amount was multiplied by 1,000. Example, ATOSS Software SE, CEO, FY2025:

| Field | Stored | Correct |
|---|---:|---:|
| base_salary | 690,000,000 EUR | 690,000 EUR |
| total_remuneration | 1,131,458,000 EUR | 1,131,458 EUR |
| sti_target (from page 8, "200,000 €") | 200,000,000 EUR | 200,000 EUR |

The quotes are correct and are found in the source, so the evidence checks pass. The value is still wrong.

## How far it goes (in `output/fy2025_runs_datapoints.csv`)

About **90 pay values in 10 companies**. Matching "printed X thousands" with value = X × 1,000 gives 92 (65 Pass, 8 Review, 12 Fail (hard), 7 not checked); a stricter pattern used in `docs/validation_by_field/pay_fields.md` gives 87 (60 Pass, 8 Review, 12 Fail (hard)). Both are in the data; the difference is the matching rule.

The companies are ATOSS Software, Medartis, Weir, Pharma Mar, APG SGA, Basilea Pharmaceutica, RS Group, MindMaze Therapeutics, Harena Rare Earths and Kendrick Resources. ATOSS also has 12 target and maximum amounts inflated the same way.

How these were found:
- Every pay amount was converted to EUR, and amounts above €20m were read by hand.
- The 92 are the amounts whose note says "printed X thousands" and whose value is X × 1,000.

Not part of this issue:
- **Severfield:** a different misread (£335m, from a quote that does not match). It is already Fail (hard).
- **Schweiter:** its values are right; only the "printed" figure in its note is wrong.

## What the client receives

The delivered Pay sheet is built from the pay-roles runs, not from this data set, so its figures are **correct** for the five affected companies it includes:

| Company | Base salary in `output/cdp/CDP_data_20261129.xlsx` |
|---|---:|
| ATOSS (CEO) | 690,000 EUR |
| Medartis | 700,000 CHF |
| APG SGA | 442,000 CHF |
| Basilea | 634,608 CHF |
| Kendrick Resources (executive director) | 18,000 GBP |

Weir, RS Group, MindMaze, Harena and Pharma Mar are not in the delivered Pay sheet.

So the error affects:
- the extraction data set;
- the dashboard;
- the check counts quoted from `output/fy2025_runs_datapoints_checks.md`.

It does not affect the 29 Nov delivered workbook.

## Why the checks missed it

1. **`unit_named_wrongly`** (`extractor/datapoints.py:2650`) catches a single amount more than 50 times the role's stated total. Here the total is inflated by the same factor, so the parts still add up.
2. **NUM-04** (`extractor/output_checks.py:105-112`, `DEFAULT_RANGES`) uses limits in local currency, set very wide so that currencies like JPY and ISK fit:
   - total pay passes anything up to 5×10¹⁰;
   - target and maximum amounts have no limit at all;
   - it is a soft rule, so failing it only lowers the score.
3. **XF-01 and XF-02** compare parts with the total, and both are inflated the same way.

## Proposed fix (not built)

1. **A new hard output check: "pay amount within what a role is paid."**
   - **Scope:** pay amounts in an ISO currency, and target or maximum amounts given in a currency.
   - **Conversion:** to EUR with `extractor/fx.py` `eur_rate(currency, period_end)`; n/a when the ECB has no rate.
   - **Per-person caps:** base salary €15m, benefits €15m, pension €10m, STI paid and STI target/max €30m, LTI and LTI target/max €150m, total €200m.
   - **For group rows** (`role_disclosure = aggregate`), multiply the cap by `aggregate_headcount`, or by 50 when the headcount is unknown.
   - **Effect on the companies seen:** this keeps UBS's "Key Risk Takers" (755 people, USD 1.55bn) and HSBC's senior management, and catches all 10 companies above. Kendrick's total (£48m) is under the cap, but its base salary (£30m) fails.
2. **At extraction:** when a table is said to be in thousands but a figure carries its own currency sign ("£1,608,462", "3,125,807 €"), or one person's amount is above about €50m after scaling, treat the whole table as full units, targets included.
3. **Housekeeping:**
   - `output_checks.saved()` groups saved results by `len(CHECKS)`, and `report()` reads results by position. Adding a check breaks reading older `_checks.csv` files, so group by the first check ID and look results up by check ID instead.
   - Then refresh the 10 companies from saved results (no new downloads) and re-run `python -m extractor.output_checks output/fy2025_runs_datapoints.csv`.
