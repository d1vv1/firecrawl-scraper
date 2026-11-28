# Converted .md reports: layout damage and value errors

*28 Nov 2026. Sources: the 1,395 `*_Remuneration.md` files in the 2025 Reports folder (scanned by
script), and the 53,920 values in `output/pay_roles/combined_fy2025`. Nothing has been changed in the
prompts or code yet; section 4 is the proposal.*

## 1. The "238 + 100 = 338 million" error

**What happens.** A table in thousands prints two cells for one field, e.g. Elecnor (Spain, "miles de €"):

```
D. RAFAEL MARTÍN DE BUSTAMANTE VEGA |258,7|18|30|294,3|...
```

`258,7` is the fixed fee as director, `294,3` is the salary for executive work. The AI did three
things in one step:

1. **added** the two cells: 258.7 + 294.3 = 553;
2. **multiplied** by the table unit: 553 × 1,000 = 553,000;
3. **kept** `unit` = thousands, and put only `258,7` in `printed`.

Our code then multiplies again by the unit: 553,000 × 1,000 = **553,000,000**. That is your
238 + 100 → 338 → 338,000 → 338,000,000 case.

**Why the code did not catch it.** `pay_roles_output.unscale` only repairs a value that equals one
printed figure × the unit (`800` read as `800000`). 553,000 is not 258.7 × 1,000 or 294.3 × 1,000,
so it is left alone. It was only fixed later by `correct_values.py` (rule R2) because it broke a size
limit. A sum that stays under the size limits is never caught.

**How often (combined FY2025 run, 53,920 values):**

| Value is not the printed figure | Cells | Wrong in CDP? |
|---|---|---|
| AI pre-multiplied one printed figure by the unit; repaired by `unscale` | 2,257 | No (repaired) |
| Sum of several printed cells (`printed` shows "a\|b\|c") | 443 | Total right only if the unit is right; breaks "one cell per field" |
| Sum where `printed` shows **one** cell and `includes` names the others (Elecnor, Aston Martin, Aquafil, BTV) | 40 | Hidden: looks like a printed figure |
| Printed figure × 1,000 or × 1,000,000 with no unit ("€20m" → 20,000,000) | 237 | Right in full units, but no longer verbatim |
| Value is the printed figure ÷ 1,000 but `unit` = units (Acciona "1,375,000 euros" → 1,375; Banca Ifis "8.187.193" → 8,187.193) | 69 | **Yes, 1,000× too small** |
| Worked out by the AI (percent converted, pro-rated, annualised: AJ Bell "200%" → 66.67) | ~580 | Often |
| `printed` is only a dash, value 0 | 778 | No (zeros kept, decision 28 Nov) |

## 2. What the conversion does to the tables

The reports are converted from PDF to markdown (pymupdf4llm) before the AI reads them. The AI only
ever sees the markdown, so damage there becomes a wrong or missing value. The scan below covers the
1,395 remuneration `.md` files. Counts come from a rough script, so treat them as orders of
magnitude; every row was checked against the examples it lists.

| # | Damage | Example (file:line) | Files | What the AI can get wrong |
|---|---|---|---|---|
| D1 | **Wrapped row label starts a new table.** A long label wraps to two lines; the first line becomes a header row (with its own `|---|` separator) and the rest a new row | `BE_Gimv-NV:2266` "Waarderingswijzigingen op investeringen in investeringsentiteit-" / next row "dochterondernemingen" | 324 (wrapped labels), 173 (table splits) | Reads the second half as a new table, so it loses the first table's header and **unit**; links figures to the wrong label |
| D2 | **Table cut by a page break**, the header repeated on the next page and mixed with page furniture | `NL_CM-com:258` header becomes "Positio\<br\>Table of \| n Name" | 66 (page break inside a table) | Treats page 2 as a different table; the header "Table of contents" text joins the column names |
| D3 | **Unit far from the table, or only on another table.** The "in € thousand" caption is above the first table only, or belongs to the neighbouring table | `AT_Facc-AG:254`: fee table in full euros (45,000) with no unit, next to tables in thousands | ~1,100 (money tables with no unit in or just above the header) | Uses the neighbouring table's unit: FACC, Garofalo, Pharol, Naturhouse, DWS, AJAX, Basilea (R2, 31 cells) |
| D4 | **One figure cut over two cells** ("786." \| "655") | `IT_Buzzi-SpA:858` total "786.\|655"; `GR_N-Varveris:3443` "280.\|000"; `IT_El-En:1379` "11.\|500" | 6 | Reads 786 or 655 instead of 786,655 |
| D5 | **Word cut over two cells**, so the column boundary is in the wrong place | `IT_Buzzi-SpA:858` "(I)Compen\|si nella società che redig\|e il bilancio"; `BE_CFE:361` "full-tim\|e equivalent" | (in D1 count) | Figures shift one column: a value lands under the wrong header |
| D6 | **Year split over two cells** ("2024/" \| "2025") | `DE_Bertrandt-AG:8650` | 6 | Reads 2025 as a column of its own; picks the prior-year column |
| D7 | **Two figures or a figure and a footnote in one cell** (joined by `<br>` or a space) | `BE_AB-Inbev:438` "0\<br\>(2)"; `BE_Immobel:300` "925\<br\>€68.450" | ~600 (includes footnote markers, so it overstates) | Reads the footnote number as a figure, or adds the two figures |
| D8 | **Two cells for one field** (a fee split by committee or by part of the year) | `GB_Trifast-PLC:866` chair fee 8 and membership 5 → committee_fees 13 | (pattern of the table, not damage) | Adds them (R7: Trifast, Bertrandt, QinetiQ, GB Group, Liontrust "9\|5\|20\|5") |
| D9 | **Mixed or broken separators in one column** | `BE_EVS:99` "31 00,0", "29 500,", "29.500"; `BE_D-ieteren:299` "770,000" next to "728.949" | 44 | Reads "29.500" as 29.5; reads a broken figure |
| D10 | **Table flattened to text** (no pipes, names run together) | `BE_Ascencio:123` "BeguinOlivier Administrateurnon-exécutif 6.000 4 6.000 5 7.5" | 96 | Cannot tell which figure belongs to which column or person |
| D11 | **Prior-year rows interleaved** ("Prior year" under each name; only bold marks the current year) | `GB_Trifast-PLC:866` | 254 | Takes the prior-year row (Claire Balmforth: current "—", prior 45) |
| D12 | **Lost characters** (fonts with no text mapping become U+FFFD "�"), often the currency sign | `AT_Lenzing-AG` (13,383 lost characters), `GB_TP-ICAP`, `BE_CFE`, `BE_Recticel` | 103 | `currency_printed` unknown; garbled names and labels |
| D13 | **Charts converted as text** (axis numbers as a row of figures, "picture text") | `BE_Bque-Nat-Belgique` emissions chart | (in D10 count) | Reads axis values as pay figures |
| D14 | **Layout boxes as tables** (policy text in table cells, 300+ characters) | `GB_Trifast-PLC:277` policy table with "•Chair: £138,375" | 670 | Takes a policy fee level (next year's) as this year's pay |

## 3. Where each error comes from

| Value error (section 1) | Caused by |
|---|---|
| Sum of cells (443 + 40 hidden) | D8, D7, and the prompt: `pay_fields.md` base_salary still says "give the combined one" |
| Unit from another table (R2, 31) | D3, D1, D2 |
| Pre-multiplied by the unit (2,257, repaired) | The AI "helping"; the prompt already says never scale |
| ÷ 1,000 with unit "units" (69) | The AI divides "1,375,000 euros" to match a thousands table; "8.187.193" read as 8,187.193 (D9) |
| Wrong figure from a cut cell | D4, D5, D6 |

## 4. Proposed prompt rules (for `prompts/pay_base_system.md`, new section "How the tables are converted")

Draft text, to paste after "Everything verbatim":

> **How the tables are converted.** The report was converted from PDF to markdown, and the conversion
> damages tables. Before reading a figure, rebuild the table:
>
> 1. **A table can continue after a gap.** A page break (`<!-- page N -->`), a page header or footer
>    ("Annual Report 2025", a page number, "continued", "Table of contents"), or a wrapped row label can
>    cut one table into two. If the next table has the same columns, or its first row has no header and
>    continues the rows above, it is the SAME table: keep the first table's header, column names and
>    unit.
> 2. **A label can wrap into its own row.** A row with text and no figures followed by a row with an
>    empty first cell and figures is ONE row. A word cut over two cells ("Compen|si") means the column
>    boundary is shifted: line the figures up with the header by count from the right.
> 3. **A figure can be cut over two cells.** "786." followed by "655", or "280." followed by "000", is
>    ONE figure (786.655 = 786,655). A year cut as "2024/" + "2025" is ONE column header (2024/2025).
> 4. **The unit belongs to one table.** Take `unit_printed` from THIS table's header, caption or the line
>    just above it. A unit printed above a different table does not apply. If this table has none, check
>    the figures: a board fee printed "45,000" is in full units, not thousands. If you cannot tell, use
>    `unit` = units and say "unit not printed for this table" in `includes`.
> 5. **One cell per field. Never add.** If the field is printed in two or more cells (fee as director +
>    salary for executive work, chair fee + membership fee, "8|5"), do not add them: give the main cell,
>    and list the others with their figures in `includes`. `printed` must be the one cell `value` came
>    from.
> 6. **A footnote is not a figure.** "0 (2)", "4,980,927<br>(3)", "45<sup>1</sup>": the value is 0,
>    4,980,927, 45. Two real figures in one cell ("925<br>€68.450"): give null and quote both in
>    `includes`.
> 7. **Separators.** Read a figure with the separators of its own column and language: "29.500" in a
>    column of "33,500" is 29,500; "8.187.193" is 8,187,193 (not 8,187.193). A figure with broken
>    separators ("31 00,0", "29 500,") is unreadable: null, with the printed text in `includes`.
> 8. **Never divide or multiply to fit a unit.** "1,375,000 euros" in the text is value 1375000,
>    `unit` units, even when the table nearby is in thousands.
> 9. **Current year only.** When rows alternate person / "Prior year", or columns are 2025 / 2024, take
>    the 2025 row or column. Bold often marks the current year. A policy table (fees "for FY26") is not
>    pay received.
> 10. **Text that is not a table.** A row of figures without pipes (a flattened table or a chart's
>     axis) can only be used if every figure can be tied to a person and a column; otherwise null.
>     Lost characters ("�") are not a currency: take the currency from the table header or the country.

And replace in `prompts/pay_fields.md`, base_salary: "Only if the table gives no separate base figure,
give the combined one" with rule 5's wording (one cell, others in `includes`).

## 5. Code checks to add (prompts alone will not catch everything)

1. **`value_not_printed` flag** in `pay_roles_output`: a value that is not one printed figure (or that
   figure × the unit, repaired as now) is flagged in `role_review.csv` and held from the push. That
   catches the 443 sums, the 69 ÷1,000 cells and the computed values.
2. **Hidden sums:** if `includes` holds figures and value = printed + those figures, flag `summed`.
3. **Unit per table:** when `unit` = thousands but the printed figure has 4+ digits in a fee or base
   field, and the table header has no unit word, flag `unit_label_suspect` (today's R2, before the push
   instead of after).
4. **Multi-dot figures:** parse "8.187.193" as 8187193 wherever we read printed text.
5. **Lost characters:** mark the 103 reports with U+FFFD in `md_status` and read their pay pages from
   page images (`image_pages`) or with Camelot instead.

## 6. How each rule will be checked (before it is adopted)

Re-run only these companies (remuneration report, same model) before and after the prompt change, and
compare cell by cell:

| Rule | Companies | Pass |
|---|---|---|
| 1, 2 (split tables, wrapped labels) | Gimv, CM.com, Buzzi, CFE | Rows after the break keep the header and unit; CM.com COO line read |
| 3 (cut figures, split years) | Buzzi, N. Varveris, El.En., Bertrandt | Buzzi total 786,655; Bertrandt values from the 2024/2025 column |
| 4 (unit per table) | FACC, Garofalo, Pharol, Naturhouse, DWS, AJAX, Basilea | Fee-table figures with `unit` = units; no R2 correction needed |
| 5 (never add) | Elecnor, Trifast, Bertrandt, QinetiQ, GB Group, Liontrust, Aston Martin, Aquafil | `value` = one printed cell; the others in `includes`; 0 sums |
| 6 (footnotes) | AB InBev, Immobel | AB InBev ExCom values without footnote digits |
| 7, 8 (separators, no dividing) | Banca Ifis, Acciona, EVS, D'Ieteren | Banca Ifis base 8,187,193; Acciona pension 1,375,000 |
| 9 (current year) | Trifast | Claire Balmforth 2025 = "—", not the prior-year 45 |
| 10 (text, lost characters) | Ascencio, Lenzing, TP ICAP | Values only where tied to a person; currency from the header |
| No harm | 10 companies with no corrections (pilot set) | `pay_roles_score`: 0 new wrong values |

Plus `pytest tests/test_pay_roles_prompts.py tests/test_pay_roles_output.py` for the code checks.

## 7. Test of the prompt rules (29 Nov, run `md_rules_test`)

The rules from section 4 are in `prompts/pay_base_system.md` and `pay_fields.md` (not committed). Run:
39 companies (30 with known errors + the 9 golden companies), `--mode role --roles required`,
gemini-2.5-flash, against each company's earlier final run. Section 2 of the run's numbers comes
from a size-limit check (values above the section 2.3 limits, leaving out the real large pay at SEB,
Sydbank, K2A and Subsea7).

| | Before | After |
|---|---|---|
| Values over the size limit (scale errors) | 38 | 52 |
| Values ÷1,000 left in units (Acciona type) | 20 | 0 |
| Companies that failed (model ran out of output) | 0 | 2 (QinetiQ, N. Varveris) |
| Golden: exact values | 77.2% | 75.9% |
| Golden: wrong values (bar ≤ 2%) | 2.5% | 1.9% |
| Golden: companies with every required role | 7 / 9 | 6 / 9 |

**Fixed:** FACC (14 cells), Elecnor (one cell now, not 553 million), Naturhouse, Pharol, AJAX, DWS STI,
GB Group, Trifast (8 and 5 no longer added), Acciona (1,375,000 not 1,375), Basilea.

**Not fixed or worse:**
- Garofalo: 4 → 28 cells. The model now takes "Valori in migliaia di euro" from the pay-ratio table
  (line 1402) for the pay table in full euros (line 1520), the exact case rule 4 forbids.
- DWS: 2 → 19 cells. It adds the award parts of an LTI into one figure, giving one part's cell as
  `printed` (373 printed, 1,347 stored).
- Bertrandt: still adds two roles' fees (16 + 37, 10 + 40). Liontrust still adds committee fees (61).
- QinetiQ and N. Varveris: the model used its whole output budget on reasoning (63k and 66k reasoning
  tokens) and returned nothing. With temperature 0 a retry gives the same result.

**Conclusion:** the prompt rules help where the table itself is clear, but Flash does not follow
"never add" and "the unit belongs to one table" reliably. The code checks in section 5 are needed as
well: (1) `value_not_printed`: a value that is not its printed figure (or that figure × the unit) is
nulled and flagged for a gap-fill; (2) the R2 size check inside the runner (unit set to "units" when the
figure is only plausible in full units); (3) a reasoning budget for Flash so a long prompt cannot use
up the output. Do not use the new prompt for production runs until those are in and this test is
repeated.

## 8. Code checks added and tested (29 Nov, run `md_rules_test3`)

In `extractor/pay_roles_output.py`, called by the runner (`run_company`), the gap-fill and
`--fix-scale` (so older runs can be cleaned without AI):

- **`check_printed`**: a value must be a figure printed in `printed`. Accepted: the printed figure;
  the same amount in full units within 1% ("14,111" read as 14.1 thousand); a figure printed with its
  own unit word ("£20m" stored as 20,000,000 becomes 20 millions). Anything else (added cells,
  another cell, worked out, divided) is moved to `not_printed_value`, blanked, and flagged
  `value_not_printed` in `role_review.csv` with "ask again", so a gap-fill asks for it.
- **`relabel_units`**: R2 / R3 from `correct_values.py`, now inside the runner: one person's figure
  10× over the size limit in "thousands"/"millions" but plausible in full units gets unit "units"
  (the AI's unit kept as `unit_from_ai`, flag `unit_relabelled`). Group totals are left alone.
- Tests: 7 new tests in `tests/test_pay_roles_output.py` from the real cases; all 137 pay tests pass.

Same 39 companies, same AI answers (cached), so only the checks differ:

| | Before | Prompt only | Prompt + checks |
|---|---|---|---|
| Values over the size limit (scale errors) | 38 | 52 | 1 (Banca Ifis "Other MRT", a group total of €13.5m: real) |
| Values blanked and sent to a gap-fill | – | – | 93 (DWS 42, Banca Ifis 22, Buzzi 8, Bertrandt 4, Gimv 4, ...) |
| Units relabelled | – | – | 30 (Garofalo 29, DWS 1) |
| Golden: wrong values (bar ≤ 2%) | 2.5% | 1.9% | 1.9% |
| Golden: exact values | 77.2% | 75.9% | 75.9% |

The blanked cells, read by hand (40 of 93): sums of two or more cells, "total minus base fee"
calculations (DWS meeting fees), "16,000 per month × 12" (AJAX), and Gimv's "15.0" (the conversion
cut "15.000"; the AI's 15,000 was right but is not printed). The checks blank no golden cell.

**Still open:**
- QinetiQ and N. Varveris fail with the new prompt: the model spends its whole output on reasoning.
  The fix (a reasoning cap or a retry with less reasoning) belongs in the model code, which the LTI
  session is changing in this same folder (`extractor/models.py`, `llm.py`); not done here.
- Golden exact values went from 77.2% to 75.9% with the new prompt (Nilfisk's STI is now right; two
  Nilfisk committee fees and one K2A benefit are now missing). One golden company lost a required
  role. A gap-fill run on the 93 blanked cells is the next step to see how many come back right.

## 9. Gap-fill of the blanked cells (29 Nov, run `md_rules_gapfill`)

`--mode gapfill --from-run md_rules_test3`: 31 companies, 383 flagged cells asked again (the 93
blanked values plus the other flags), all 37 companies ok.

| The 93 blanked cells | Cells |
|---|---|
| Asked again, now one printed figure | 33 |
| Asked again, still not a printed figure, blanked again | 60 |

**Came back right (33):** Elecnor (143.5 and 282.5 thousand, one cell each), FACC benefits (one cell,
the other parts named in `includes`), Bertrandt's Matthias Benz (16, the 37 named), Banca Ifis
committee fees (one committee per cell), DWS executive STI and benefits, DWS board base fees read
from the printed "Aufsichtsrat" column (109,000: the base fee 100,000 plus the 9,000 meeting fees,
as the table prints it).

**Blanked again (60): the model keeps adding or working out, so these stay blank for a person to
read:** DWS LTI vested (adds the award parts, 13 people), DWS meeting fees ("total minus base fee",
8) and committee fees (6), Banca Ifis base salary (adds the office indemnity, 13), Buzzi (salary from
the company + from subsidiaries, 5), Liontrust and Bertrandt committee fees (one cell per committee,
6), Gimv (the conversion cut "15.000" to "15.0", 4), AB InBev (RSUs and PSUs added, 2),
Stora Enso (2). They are in `role_review.csv` as `value_not_printed`.

**After the gap-fill:**
- Scale errors (values over the size limit): 2, both Banca Ifis: "Other MRT" €13.5m (a group: real)
  and a committee fee "795" now read in thousands (795,000; it is 10× under the threshold that
  `relabel_units` needs, so it is not caught).
- Golden: wrong values 1.9% → 2.2% (bar ≤ 2%). The one new wrong cell is Nilfisk's leadership team
  STI: 469.9 (awarded for the year) became 131.7 (paid in the year). That is the open `sti_paid`
  definition question (awarded vs paid), not a scale error.

**What this means for production:** the checks keep wrong figures out of the push (scale errors 38 → 2),
at the cost of blank cells where the report prints a field in several cells. For those, the choice is
CDP's: send the main cell with the others named (the rule in the prompt), or keep them blank. The
cells are listed in `role_review.csv` either way.

## 10. Reasoning cap (29 Nov)

`extractor/llm.py` (`_parse_capped`, used by every `call_llm`): when a model runs out of output
(`LengthFinishReasonError`, almost always because it spent the budget on reasoning), the call is asked
again with `reasoning_effort` "medium", then "low"; only then does it fail. A call that fits is sent
exactly as before. `LLM_REASONING_EFFORT` (low / medium / high) in `.env` caps every call from the start;
empty keeps the model's default. Only Gemini and OpenAI reasoning models get the setting. Tests:
5 in `tests/test_llm_model.py`.

Rerun of the two companies that failed (into `md_rules_test3`, `--retry-failed`): both ran out once and
answered at "medium".
- **QinetiQ:** 12 lines, the same people and figures as before, and Carol Borg's LTI vested is now
  one printed cell (836k), not 162 + 836 read as 998 million. The CEO's, CFO's and former CFO's
  "cash in lieu of pension" moved from `pension` to `pension_allowance`, which is its field.
- **N. Varveris:** 7 lines, as before; the chair's 50,166 is the same, and Ρέππας's 3,000 is now a
  committee fee (was base salary) with the role non-executive director (was a second board chair).

The scan is `extras/md_scan.py` (no AI; re-run it on any folder of `.md` files):
`python extras/md_scan.py "<2025 Reports folder>" <out dir> "*_Remuneration.md"`.
