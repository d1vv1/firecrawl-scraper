# Pay fields: validation by field

As of 30 Nov 2026. Delivered workbook: `output/cdp/CDP_data_20261129.xlsx`, sheet **Pay**
(2,269 rows: 1,997 individual lines, 272 group lines). See [README.md](README.md) for how to
read an entry.

**The Pay sheet does not come from the datapoints run.** It is built from the pay_roles runs
(`output/pay_roles/<run>/companies/<company_id>.json`; `extractor/cdp_excel.py:425-451`). The
datapoints run's pay rows and their output checks (XF-01, NUM-11 and so on) do not decide what
is delivered. They are summarised at the end of this file, because earlier presentations quoted
them.

Counts below marked "combined_fy2025" are from `output/pay_roles/combined_fy2025`, the default
pay run named in `extractor/cdp_excel.py:4`. The delivered workbook may have used more runs
(a later `--pay-run` wins for a company).

## The path a pay value takes

1. **AI reading** (`extractor/pay_roles.py:519-596`). One AI call per company reads the
   remuneration report from the local folder (no web). It returns one line per person or group,
   each cell with the value as printed, the printed figure, its unit, currency, quote and chunk
   (`extractor/pay_roles_schema.py`).
2. **Checks while reading** (`extractor/pay_roles.py:566-579`): unscale, printed-figure check,
   role mapping, quote grade, unit relabel, table check. Details per check below.
3. **pay_values** (`extractor/pay_values.py`): every value gets a Value check, an Outlier test,
   a CDP-range band (with `--reference`) and review flags. A Value check, an Outlier, or an
   extreme band on a full-year value keeps the value out (`extractor/pay_values.py:307-325`).
4. **Line gate** in `Pay.line` (`extractor/cdp_excel.py:254-365`).
5. **CDP rules** with `--fx` (`extractor/cdp_excel.py:382-401`, `cdp_push/cdp_rules.py`).

The delivered workbook was built with `--fx` (its held file shows "CDP rule" holds and fields
emptied by CDP rules) and with `--reference` (`output/cdp/pay_values_20261129.xlsx` has range
bands).

---

## Checks while reading (all money fields)

These run in `run_company` on every cell, in this order.

- **Unscale.** In a thousands or millions table, a value the AI stored in full is set back to
  the printed figure; the AI's number is kept as `scaled_by_ai`
  (`extractor/pay_roles_output.py:155-173`).
- **Printed-figure check.** The value must be one of the figures in `printed`. A sum of cells,
  a figure from another cell, or a divided or multiplied figure is blanked and kept as
  `not_printed_value`. A figure printed with its own unit word ("€20m") is reset to 20 millions
  (`extractor/pay_roles_output.py:192-224`).
- **Quote grade.** exact (quote in the text), close (the printed figure is in the chunk and 80%
  of the quote's words are), or missing (`extractor/pay_roles_output.py:102-124`, called at
  `extractor/pay_roles.py:647-658`). combined_fy2025 base salaries: 9,522 exact, 4,331 close,
  307 missing.
- **Unit relabel.** A "thousands" or "millions" unit taken from another table: if one person's
  figure is more than 10 times a per-person size limit in USD in that unit, but plausible in full
  units, the unit becomes "units" (rule R2). Other figures with the same printed unit in the same
  report follow (R3). Limits: base 6m USD (board 2m), STI 15m, LTI 40m, total 60m, at fixed
  approximate rates (`extractor/pay_roles_output.py:234-291`). Group lines are not relabelled.
- **Table check** (`extractor/pay_roles_tables.py:1-35`, `:249-330`). Camelot reads the pay
  tables of the PDF by column position. Each field that is one column is compared with the AI:
  agree, table_replaced (AI quote not found, table row adds up: table figure used),
  table_differs (AI quote found: AI figure kept), multi_column (the field is several columns),
  and others. It runs only when the PDF is on disk (`extractor/pay_roles_tables.py:335`) and not
  in Markdown-only mode (`extractor/pay_roles.py:707-708`). combined_fy2025: 5,178 of 16,468
  lines had a table check.
- **Role mapping** (`extractor/pay_roles.py:297-365`, `:383-424`). The role is mapped in code
  from the printed title with the role workbook (`ref_roles`). Only when no workbook title
  matches is the AI's suggestion used (`mapping_source` "suggestion"), or the line is "unmapped".
  Lines excluded: nomination-committee-only members, internal audit "teams"
  (`extractor/pay_roles.py:304-310`). A person who left in the year gets the "former" role.

## The line gate (`Pay.line`, all fields of a line)

A line is **held** (not delivered) when any of these is true. Lines are counted in
`output/cdp/CDP_data_20261129_held.xlsx`, sheet Summary.

| Rule | Code | Held in the delivered build |
|---|---|---|
| Statutory auditor | `extractor/cdp_excel.py:262-264` | 461 left out |
| Board line or board total (no board template yet) | `:265-267` | 11,335 |
| Fiscal year ≠ `--year` | `:268-269` | 168 (2026) + 4 (none) |
| Group line without a headcount of 2 or more | `:273-275` | 213 |
| Executive group line without "excludes" | `:276-279` | not in the delivered build (added 30 Nov) |
| Individual line not disclosed with a name | `:281-286` | 517 |
| No CDP role id | `:287-288` | 173 |
| Role from the AI's suggestion, not approved | `:289-290` | 500 |
| Part-year or former executive without months in role | `:291-294` | not in the delivered build (added 30 Nov) |
| Base salary flagged by pay_values | `:296-297` | 148 |
| No clean base salary (see cell rules) | `:313-315` | 429 |
| Currency not 3 letters, or no FX rate | `:316-320` | 121 empty + 8 others |
| Base salary 0 or less | `:323-324` | 29 |
| CDP rule on base salary, year, currency or grouping | `:389`, `:397-400` | 4 |
| Exact duplicate (company, title, base, person) | `:360-363`, `:510-513` | 6 + 78 |

**Cell rules.** A cell is used only if (`extractor/cdp_excel.py:300-311`):
its quote grade is not "missing"; its table check is not `table_differs` or `multi_column`;
it is not negative; and pay_values did not flag it. A flagged optional cell is emptied and listed
in the held file ("Fields emptied", 213 cells).

**Amounts.** Each cell is multiplied by its unit (thousands ×1,000, millions ×1,000,000) and
delivered in full units with `units` = "units" (`extractor/cdp_excel.py:71`, `:321`).

The gate has two switches that the delivered build did not use: `allow_missing_details` and
`approved_roles` (`extractor/cdp_excel.py:228-234`). They were added to the code on 30 Nov
(uncommitted change in `extractor/cdp_excel.py`).

## pay_values checks (all fields)

Run on every value of the pay runs before the gate (`extractor/cdp_excel.py:425-434`).

- **Value check** (`extractor/pay_values.py:170-200`), blocking:
  - value ÷ printed figure ≥ 500: "printed ×1000+"; ≤ 0.002: "printed /1000 or less"; otherwise
    more than 2% apart: "differs from printed";
  - negative; under 100 after scaling (unit not "units");
  - one person over a size limit **in local currency, not converted**: base 6m (board 2m),
    STI 15m, LTI 40m, total 60m, benefits 1m, pension 3m (`extractor/pay_values.py:66-70`,
    `:187-189`);
  - executive base salary above 0 and under 10,000;
  - a total below one of its parts.
  In the delivered build: 269 values (94 "/1000 or less", 77 "over size limit", 48 "differs",
  17 "base under 10,000", 14 "total below a part", 11 "×1000+", 8 negative).
- **Outlier** (`extractor/pay_values.py:203-231`), blocking: outside 1.5 × IQR on log10 of the
  value, within field, role and currency; individual lines of the year; groups of 8 or more.
  1,332 values (183 extreme).
- **CDP range band** (`extractor/pay_values.py:275-287`, `extractor/pay_ranges.py:284-303`):
  each executive value against its role's range in pay already in CDP, in USD (country, else
  region, else all; 8 or more reference values). An extreme band (beyond 3 × IQR) on a full-year
  value is blocking (`extractor/pay_values.py:320-321`): 120 values. Not extreme: review only.
- **Review flags** (`extractor/pay_values.py:234-268`), **not blocking**: STI over 8× base, LTI
  vested over 20× base, benefits or pension over 2× base, target over 500%, total below the sum
  of parts, currency unusual for the country. 843 values.

**Important limit.** pay_values computes "value in full units" only when the cell has no basis
or the basis "amount" (`extractor/pay_values.py:124-126`). LTI cells carry a `form` (cash,
shares, options...), so most get no full-unit value. In `pay_values_20261129.xlsx`, 3,133 of
3,279 LTI values had none. For them the Value check, the Outlier test and the range band do not
run.

## CDP rules (with `--fx`)

`Pay.cdp_rules` (`extractor/cdp_excel.py:382-401`) runs CDP's own upload checks
(`cdp_push/cdp_rules.py`). An optional field that trips one is emptied (up to three rounds); a
row is held when base salary, year, currency or grouping trips one.

- **Anomalies** (`cdp_push/cdp_rules.py:100-136`): USD bounds per field (base 0-15m, STI 0-15m,
  LTI actual 0-75m, benefits 0-7m, pension 0-3m) (`:79-82`); percents 0-10,000; STI actual not
  above STI max × base; LTI actual not above 5 × base; no negatives.
- **Business-rule errors** (`cdp_push/cdp_rules.py:168-208`): year 2000 to next year; currency
  three capital letters; targets and maximums ≤ 10,000, months ≤ 12 (`MAX_CONSTRAINTS`, `:141-142`);
  no negatives; a group line needs a headcount. Business-rule **warnings** (senior base under
  30,000 USD, no generic title, implausible incentive) are not applied
  (`extractor/cdp_excel.py:387`, `[0]` takes errors only).
- `lti_grant_value` has no USD bound and no ratio check in these rules.

---

## Line fields

### `reporting_year`

- **Delivered as:** Pay `reporting_year`.
- **Sources:** the AI's `period_end` year, else the last year in its `fiscal_year`
  (`extractor/pay_roles_output.py:298-305`).
- **Checks:** must equal `--year` (2025) (`extractor/cdp_excel.py:268-269`); CDP rule 2000 to
  next year.
- **Gaps:** taken from the AI's answer for the whole report. No check that each line's figures
  are the current year's and not the comparison year (pay_roles_output flags `comparison_year`
  for review only, `extractor/pay_roles_output.py:127-133`).

### `role_title_internal`, `role_title_generic` — role as printed, and CDP's role

- **Delivered as:** `role_title_internal` = the printed title, or "MGMT" for a group line.
  `role_title_generic` = the CDP taxonomy name of the line's `cdp_role_id`; empty for groups
  (`extractor/cdp_excel.py:346-347`).
- **Sources:** printed title cleaned (`extractor/pay_roles.py:259`); role mapped in code (see
  Role mapping).
- **Delivery gate:** a CDP role id is required; a role from the AI's suggestion is held
  (`extractor/cdp_excel.py:287-290`).
- **Gaps:** a workbook match with "medium" confidence (a group title on a person's line) is
  treated as "auto" and delivered (`extractor/pay_roles.py:399-405`).

### `is_aggregated`, `aggregate_headcount`, `aggregate_excludes` — group lines

- **Delivered as:** Pay columns of the same names. 272 group lines; 142 have `aggregate_excludes`.
- **Sources:** the AI's `is_aggregate`, `aggregate_headcount`, `aggregate_excludes`. Excludes
  can be inferred: "excl. CEO" in the title gives "the CEO"; "other members" gives the CEO or
  Executive Chair reported individually (`extractor/cdp_excel.py:367-380`).
- **Delivery gate:** headcount 2 or more (`extractor/cdp_excel.py:273-275`). Since 30 Nov, an
  executive group line also needs excludes (`:276-279`); the delivered build did not have this
  rule, so 130 group lines were delivered without excludes.
- **Gaps:** no check that the headcount matches the people listed; no check that a group total
  and its individual lines are not both counted.

### `months_in_position`

- **Delivered as:** Pay `months_in_position` (37 rows).
- **Sources:** the AI, only when the text states months.
- **Checks:** CDP rule ≤ 12.
- **Gaps:** the hold for a part-year executive without months was added on 30 Nov, after the
  delivered build.

### `currency_code`

- **Delivered as:** Pay `currency_code`.
- **Sources:** the base salary's printed currency, else the line's `pay_currency`; mapped by
  `currency_code` ("€" → EUR); "KR" by country (`extractor/cdp_excel.py:316-318`,
  `extractor/pay_roles_output.py:136-148`).
- **Delivery gate:** three capital letters, and an FX rate when `--fx` is given
  (`extractor/cdp_excel.py:319-320`).
- **Gaps:** one currency per line, taken from the base salary. Other cells of the line are not
  checked for the same currency (the datapoints run's NUM-12 is not applied here). Not checked
  against the ISO 4217 list.

### `source`

- **Delivered as:** a link to the report (original URL from the report library, else Drive link)
  with the base salary's page (`extractor/cdp_excel.py:341-354`).
- **Gaps:** the page is the base salary's chunk's first page; other cells may be on other pages.

---

## Money fields

The line gate, cell rules, pay_values checks and CDP rules above apply to each. The rows below
add what is specific to the field.

### `base_salary` — fixed salary (or board fee)

- **Delivered as:** Pay `comp_base_salary`, full units.
- **Specific checks:** must be clean, above 0, and not flagged by pay_values, or the line is held
  (`extractor/cdp_excel.py:296-297`, `:313-315`, `:323-324`). Executive base under 10,000 local
  units is a Value check. CDP: 0-15m USD.
- **Gaps:** the 10,000 and 6m size tests in pay_values are in local currency, not converted.
  6m SEK or NOK is about USD 0.55m, so a large Nordic salary can be blocked as "over size
  limit", while 6m GBP or CHF is a much higher bar. One delivered row has a base under 10,000.

### `sti_paid` — annual bonus paid for the year

- **Delivered as:** Pay `comp_sti_actual`.
- **Specific checks:** CDP anomaly: not above STI max % × base; 0-15m USD. Review flag over 8×
  base (not blocking).
- **Gaps:** `sti_deferred` is a separate field and is not delivered or added; whether
  `sti_paid` includes a deferred part depends on the AI's reading.

### `lti_vested`, `lti_granted` — long-term incentive realised, and granted

- **Delivered as:** `lti_vested` → `comp_lti_actual`; `lti_granted` → `lti_grant_value`.
- **Specific checks:** CDP: `comp_lti_actual` 0-75m USD and not more than 5 × base.
  `lti_grant_value` has no CDP bound.
- **Gaps (important):**
  - `Pay.line` does not read the LTI cell's `form`. A cell whose form is
    `number_of_instruments` (a count of shares) is delivered as a money amount. combined_fy2025
    has 241 such cells. A match on base salary and figure finds about 100 delivered rows with
    such a count, for example Bakkafrost CEO `lti_grant_value` 1,228 (printed "1,228 shares")
    and Ashtead Technology CEO 117,782 (printed as shares).
  - Most LTI values skip the pay_values checks (see "Important limit" above).
  - Form `accounting_expense` (IFRS 2 cost) is delivered as if it were a vested or granted
    value.

### `benefits`, `pension` — benefits in kind, pension contribution

- **Delivered as:** `benefits` → `benefits_value_total`; `pension` → `pension_contribution`.
- **Specific checks:** CDP: benefits 0-7m USD, pension 0-3m USD. Review flag over 2× base (not
  blocking).
- **Gaps:** `pension_allowance` (cash in lieu of pension), `committee_fees`, `meeting_fees` and
  `other_pay` are read but not delivered or added.

### `total` — total remuneration

- **Delivered as:** not delivered.
- **Checks:** Value check "total below one of its parts" blocks the total only
  (`extractor/pay_values.py:193-199`). The parts stay delivered.
- **Gaps:** no check at delivery that the delivered parts add up to the reported total.

---

## Target fields

### `sti_target`, `sti_max`, `lti_target`, `lti_max` — targets and maximums as % of base

- **Delivered as:** `comp_sti_target`, `comp_sti_max`, `comp_lti_target`, `comp_lti_max`, each
  with `_basis` = "pct_of_base" (`extractor/cdp_excel.py:350-356`).
- **Conversion** (`extractor/cdp_excel.py:120-133`, `:327-338`): pct_of_base as is; amount ÷
  base × 100; months of salary ÷ 12 × 100; a maximum as % of target × the target. A cell with no
  form is taken as pct_of_base (`:331`). pct_of_max, number_of_shares and other forms give no
  value.
- **Checks:** result 0-1000% or dropped (`extractor/cdp_excel.py:333`); cell rules; CDP
  percent bounds 0-10,000. Review flag over 500% (not blocking).
- **Gaps:** no check that a target is not above its maximum in this path (the datapoints run
  has one, `extractor/pay.py:469-492`). An amount-basis target uses the base salary's unit when
  its own unit is not printed (`extractor/cdp_excel.py:332`). Target cells usually have no
  printed money figure, so the pay_values Value check does not apply to them.

---

## Known issue: ×1,000 unit error in the datapoints run (not delivered)

In the datapoints run (`output/fy2025_runs_datapoints.csv`), the AI named "thousands" for pay
figures printed in full. About 92 pay values in 10 companies were inflated 1,000 times: ATOSS,
Medartis, Weir, Pharma Mar, APG SGA, Basilea, RS Group, MindMaze, Harena Rare Earths and
Kendrick Resources (earlier review). A re-count on 30 Nov with a simple pattern ("printed N
thousands", N ≥ 1,000, value = N × 1,000) finds 87 values in these 10 companies: 60 Pass,
8 Review, 12 Fail (hard).

Why the checks passed them:

- `unit_named_wrongly` (`extractor/datapoints.py:2650-2675`) corrects a part only when it is
  more than 50 times the role's stated total. Here the total was inflated in the same way, so the
  parts looked consistent.
- XF-01 and XF-02 compare parts with the total: both inflated, both pass.
- NUM-04's ranges are in local currency and very wide (base 0-1e9, total 0-5e10)
  (`extractor/output_checks.py:105-112`).

Example: ATOSS CEO base salary 690,000,000 EUR in the datapoints run.

What the client received: the Pay sheet comes from the pay_roles path, where unscale, the
printed-figure check and the unit relabel apply. In `CDP_data_20261129.xlsx`:

- ATOSS: CEO base EUR 690,000. Medartis, APG SGA and Basilea: CHF figures in the normal range
  (Medartis CEO 700,000; APG SGA CEO 442,000; Basilea CEO 634,608).
- Weir, Pharma Mar, RS Group, MindMaze, Harena Rare Earths: not in the Pay sheet.
- Kendrick Resources: **in** the Pay sheet, one line ("executive Director", GBP 18,000 base).
  It is not the inflated datapoints figure (the datapoints run had 30,000,000 and 6,000,000).

---

## Pay checks in the datapoints run (not delivered)

The datapoints run also reads executive pay, as role rows (`grain` = role). These rows are
scored by `extractor/output_checks.py` like company values, but `cdp_excel.py` does not use them
(`extractor/cdp_excel.py:203-204`, `:210`).

**During extraction** (`extractor/datapoints.py:3082-3176`, `refresh`):

- Totals saved as a role, duplicate group lines, accounting lines removed (`:3094-3095`, `:3102-3106`).
- `unit_named_wrongly`: see above (`:2650-2675`).
- `no_pay_for_year`, `no_variable_pay`, and (when signed off) `included_in_other`,
  `zero_from_total` (`:3137-3143`).
- `misread_targets`: a maximum read as % of target but under 100% is re-read as % of base; a
  target equal to its maximum from one quote, or above its maximum, is dropped
  (`extractor/pay.py:469-492`, applied at `extractor/datapoints.py:3153-3160`).

**Output checks on role rows** (`extractor/output_checks.py`), with results in the run:

| Check | Hard | What it tests | Line | Fails in the run |
|---|---|---|---|---|
| CORE-01/02/03 | yes | link, figure in quote, quote in source | `:298`, `:327`, `:382` | (all fields) |
| COD-01 | yes | target unit is a target form or ISO currency | `:456-458` | |
| NUM-01 | yes | money has an ISO 4217 currency | `:495` | |
| NUM-02 | no | printed figure and unit recorded | `:505` | |
| NUM-04 | no | within DEFAULT_RANGES, local currency | `:512` | 95 (all fields) |
| NUM-06 | yes | target 0-1000 (% of base), 0-100 (% of max) | `:528-539` | |
| NUM-09 | no | LTI says what it measures (always passes) | `:569` | |
| NUM-11 | no | STI paid not above its max (% of base) | `:580-589` | 72 |
| NUM-12 | no | a role's amounts share currency and period | `:592-606` | 18 |
| DER-03 | yes | derived value recalculates | `:619` | |
| XF-01 | yes | parts not above the stated total (+2%) | `:664-675` | 164 |
| XF-02 | no | total equals its parts (2%) | `:678-689` | 618 |

These results describe the datapoints run's pay reading. They are not the checks that decided
the delivered Pay sheet.

---

## Cross-field checks that exist (delivered path)

| Check | Fields | Where | Effect |
|---|---|---|---|
| Value against its printed figure (×1000, /1000, other) | every money cell | `extractor/pay_values.py:173-179` | value out |
| Total not below one of its parts | total vs parts | `extractor/pay_values.py:193-199` | total out (not delivered anyway) |
| AI figure vs Camelot's table column | each one-column field | `extractor/pay_roles_tables.py:249-330` | cell out on table_differs / multi_column |
| Unit relabel by per-person USD limit | money cells of a report | `extractor/pay_roles_output.py:252-291` | unit changed |
| Group line needs headcount ≥ 2 | is_aggregated, aggregate_headcount | `extractor/cdp_excel.py:273-275` | line held |
| STI actual ≤ STI max × base | sti_paid, sti_max, base | `cdp_push/cdp_rules.py:122-126` | STI emptied |
| LTI actual ≤ 5 × base | lti_vested, base | `cdp_push/cdp_rules.py:127-130` | LTI emptied |
| Outlier within field, role, currency | every value | `extractor/pay_values.py:203-231` | value out |
| Range against CDP's existing pay | executive values | `extractor/pay_values.py:275-287` | extreme full-year value out |

## Cross-field checks that are missing (delivered path)

- LTI `form` vs the money columns (instrument counts delivered as money).
- Target ≤ maximum.
- Delivered parts vs the reported total.
- One currency for all cells of a line (only the base salary's currency is used).
- Per-person size limits in a common currency in pay_values (they are in local currency); only
  CDP's USD bounds normalise, and only with `--fx`.
- A group line vs the individual lines it covers (double counting).
- `lti_grant_value` vs base salary or any bound.
- `reporting_year` per line vs the comparison year in its quote.
- Pay currency vs the company's reporting currency (Financials sheet).
