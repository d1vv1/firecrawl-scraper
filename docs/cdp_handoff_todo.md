# CDP handoff pack: to-do list

*Written 28 Nov 2026 from `Staging Data\Pay Data\CDP_handoff_pack.zip` (87 files). The pack's own plan is
`00_README_HANDOVER_AND_PLAN.md`; section numbers below (§) point into it.*

**Goal (from the pack):** more correct values going into CDP. Pay data for 1,188 pay-required companies,
company data for 885, LTI from the separate extractor (see `docs/lti_handover_todo.md`).

## Checked against this repo on 28 Nov

| Pack says | Found here |
|---|---|
| `origin/main` is 31 commits ahead of `pay-roles-build` | Confirmed: 31 |
| `uncommitted_pay_roles_output.patch` to apply | **Already applied** in the working tree (`git apply -R --check` passes); still uncommitted |
| `--fast-pdf` in `pay_roles.py` is not ours | It is the uncommitted 5-line change in `extractor/pay_roles.py` |
| "Run the six pay test files (145 tests)" | There are now **8** pay test files in `tests/` |
| ids in `..\handoff\rerun_ids\` | That folder does not exist; the ids are only in the zip |
| 342 companies "financials/ownership blank" | `rerun_ids/...financials_ownership_blank.txt` has **341** ids |

## How each step is verified (the loop)

Each step has a **Verify** line: a check with a pass bar, run after the step.

1. **Do** the step (dry run first wherever the tool has one).
2. **Verify**: run the check, write date + numbers + pass/fail in **Result**.
3. **Fail**: fix the cause, go back to 2. The next step does not start.
4. **Pass**: tick it.

Two standing rules from the pack apply to every step: nothing is committed without your OK and nothing is
pushed without asking (§2.1.9); close every Excel file before a rebuild (a locked workbook stops it).
When a later step changes an earlier step's input (prompts, role workbook, code), re-run that earlier check.

---

## Phase 0: set up

- [ ] **0.1 Unpack the pack to a durable place** (`Scrapper\handoff\`), so the commands' `..\handoff\rerun_ids\`
  paths work.
  - Verify: 87 files; each `rerun_ids/*.txt` id count matches the pack (116, 597, 92, 43, 12, 351, 289, 60, 21,
    310, 341, 169, 64); the 341 vs 342 difference explained or fixed.
  - Result:
- [ ] **0.2 Commit what is ours.** The applied patch (`evidence_rows`, currency names) as its own commit, after
  your OK. Not `--fast-pdf`, not datapoints / documents / esef / README / `.env.example` / output csv.
  - Verify: `git apply -R --check <patch>` fails afterwards (it is in HEAD); `git status` still shows the user's
    files modified and nothing of ours left.
  - Result:
- [ ] **0.3 Merge `origin/main`** into `pay-roles-build` (§6). Only `extractor/config.py` conflicts.
  - Verify: `git rev-list --count HEAD..origin/main` = 0; `pytest tests/test_pay*.py` all pass (≥145, record the
    number); `python -m extractor.pay_roles --mode role --roles required --only <3 ids> --dry-run` runs.
  - Result:
- [ ] **0.4 Model access** in `allshares-data-ingest`.
  - Verify: a one-company call each with `gemini-2.5-flash` and `google/gemini-3.1-pro-preview` returns an
    answer (and `gemini-3.5-flash` for the LTI work).
  - Result:

## Phase 1: prompt changes (§7.1)

Set up once: a fixed **regression set** of companies that showed each error, plus 10 that were correct (so a fix
doesn't break them). The errors: Elecnor, FACC, Garofalo, Pharol, Naturhouse, GB Group, DWS, JD Sports, Nilfisk,
a "10|40" committee-fee company, and 3 companies with an aggregate line.

- [ ] **1.1 Base salary**: no adding two printed cells (`pay_fields.md`).
  - Verify: Elecnor base = the single printed cell, not 553,000,000; `includes` names the other cell.
- [ ] **1.2 Unit per table, not per report** (`pay_base_system.md`).
  - Verify: FACC, Garofalo, Pharol, Naturhouse, GB Group, DWS fee-table figures come back with `unit` = units.
- [ ] **1.3 One cell per field** ("a|b" → null + reason).
  - Verify: the "10|40" / "8|5" cases return null with a reason, not a sum.
- [ ] **1.4 Zero vs null.**
  - Verify: a printed "-" / 0 for a person paid elsewhere returns 0; an absent column returns null.
- [ ] **1.5 Aggregate headcount and excludes required.**
  - Verify: the 3 aggregate companies return a headcount or "not stated" and an excludes text on every aggregate line.
- [ ] **1.6 `sti_paid` definition**: waits on your decision (open item D2).
  - Verify: Nilfisk gives the agreed figure (474.4 awarded or 67.0 paid), with `includes` saying which.
- [ ] **1.7 `lti_vested`**: no IFRS 2 expense.
  - Verify: no `lti_vested` value with `form` = accounting_expense in the regression run.
- [ ] **1.8 CEO titles** in `pay_mode_role.md`.
  - Verify: a role-only CEO run on 10 of the 33 former-only CEO companies finds the current CEO where the
    report names one.
- [ ] **1.9 Board prompt**: waits on the CDP board template (open item D5).
- **Phase verify:** `pytest tests/test_pay_roles_prompts.py` passes; the regression set passes 1.1–1.8; the 10
  correct companies' values are unchanged (`pay_roles_score` against the previous run, 0 new wrong values).
  - Result:

## Phase 2: code changes (§7.2)

- [ ] **2.1 Value checks inside the runner**: rules R1, R5, R6, R7 from `correct_values.py` into
  `pay_roles_output.unscale`; flags `value_not_printed`, `unit_label_suspect` in `role_review.csv`; no automatic
  change for R2 / R3.
  - Verify: unit tests, one per rule; replaying the 49 cells in `data/value_corrections.csv` through the runner
    code gives the same corrected value for every R1/R5/R6/R7 row, and a flag (no change) for every R2/R3 row.
  - Result:
- [ ] **2.2 Currency**: "KR" by country (SE/NO/DK/IS); HK$, S$, NIS, CA$ to ISO.
  - Verify: test per case; re-running the push build leaves 0 rows held for "currency not usable" except those
    CDP has no FX rate for (record them).
  - Result:
- [ ] **2.3 `source_url` and `page` on every line** (public link from the sources workbook, else gs://).
  - Verify: in a rebuilt push file, the 440 rows that had only a file name now have a URL or gs:// link and a page;
    rows with neither = 0, or each listed.
  - Result:
- [ ] **2.4 Role matching** (`ref_roles.py` + `ref_roles.xlsx` 0.2.4-draft): plurals, bare "Member" / "Mitglied"
  / "Präsident" in board tables, "Chairman of the Management/Executive Board" = CEO, plus the §7.1 CEO titles.
  - Verify: unit test per new title; then 3.1 below.
  - Result:
- [ ] **2.5 `build_combined.py` run list**: add every new run folder (annual2, rerun, ceo) to `REGIONS` / extra runs.
  - Verify: the combined output lists each new run_id with its company count; a run folder on disk missing from
    the list = 0.
  - Result:

## Phase 3: no-AI passes

- [ ] **3.1 `--remap` every run** with the new role matching.
  - Verify: share of AI-suggested roles drops below the current ~18% (about 2,700 lines); the 590 executive lines
    waiting for approval drop; a sample of 30 changed mappings read by hand has 0 wrong; companies with a CEO
    figure go up from 935 (record the new number) and none goes down.
  - Result:
- [ ] **3.2 Approve the remaining suggested roles** (`role_mapping_review_fy2025.xlsx`).
  - Verify: every executive line is `auto` or `approved`; the count still waiting = 0 or listed with a reason.
  - Result:

## Phase 4: reports

- [ ] **4.1 Find the 60 `find_report` pay companies** and the 83 required companies with no annual report
  (sources: `2025 report sources - final.xlsx`, the tracker).
  - Verify: each company has a report saved and indexed (`python -m extractor.report_library --company ...`
    finds it) or a recorded reason (not published, wrong document...). Unresolved without a reason = 0.
  - Result:
- [ ] **4.2 Re-run the 21 `rerun_company` companies** (`--retry-failed`; check for scanned PDFs / wrong document).
  - Verify: each has pay lines now, or a written reason (OCR failed, not a pay document). Also the 2 Benelux
    annual-run errors and the 19 no-line companies (§9.7).
  - Result:

## Phase 5: annual-report pass (AI, costs money)

- [ ] **5.1 Dry run** for the 116 (`pay_annual_pass_ceo_chair_board.txt`), `PAY_WORDS=30000`, Pro model (§3 commands).
  - Verify: 116 companies found with an annual report; 0 "no report" (else back to 4.1); prompt-token estimate
    recorded (~55k per company).
  - Result:
- [ ] **5.2 Pilot 10 of the 116**, then check before running the rest.
  - Verify: Phase 1 / 2 flags show no scale errors; the values of 5 companies checked against the PDF page;
    tokens and cost from Vertex billing per company recorded.
  - Result:
- [ ] **5.3 Run the rest of the 116**, then `--retry-failed`.
  - Verify: every company is done or has an error file with a reason; yield recorded (roles found / roles asked).
  - Result:
- [ ] **5.4 Decide on the 597** (CFO / other executives; earlier yield about 11%) from 5.3's yield and cost.
  - Verify: decision written here with the cost estimate.
  - Result:

## Phase 6: rebuild (order from §3, step 5)

Each step reads the previous one's output, so verify each before the next.

- [ ] **6.1 `build_combined.py`**. Verify: company and line counts ≥ before; every run in the list loaded.
- [ ] **6.2 `correct_values.py --apply`**. Verify: corrections log written; after 2.1 the number of corrections
  needed falls (new runs come out clean); no raw run file changed (file hashes unchanged).
- [ ] **6.3 `build_pay_roles_workbook.py`**. Verify: role coverage sheet vs §1.2 baseline (CEO 935, CFO 522,
  other 720, chair 1,019, board 1,083): nothing lower.
- [ ] **6.4 `build_values_workbook.py`**. Verify: value count ≥ 53,935; every value has a page and a quote.
- [ ] **6.5 `check_values.py`**. Verify: flagged count recorded; the 28 ambiguous scaled cells and 148
  "Review first" values read against the PDF and resolved.
- [ ] **6.6 `value_statistics.py`**. Verify: the 211 extreme outliers reviewed (kept or corrected, with a note).
- [ ] **6.7 `push_remaining.py`**. Verify: nothing already in push 1/2 is in the remaining set (same company,
  role, base).
- [ ] **6.8 `push_file_checks.py`**. Verify: 0 failures.
- [ ] **6.9 `build_cdp_push_file.py`**. Verify: every row meets §2.4 (fiscal year 2025, base > 0, ISO currency
  with FX rate, CDP role id, or a total with `is_aggregated` = TRUE, title `MGMT` and headcount ≥ 2); targets and
  maxima converted with CDP's `target_pct`, none above 1,000%; held-row reasons add up to the total; no Jev rows.
- [ ] **6.10 Review workbooks** (rebuild after 6.1): `company_fill_rates.py`, `role_mapping_review.py`,
  `missing_role_reasons_all.py`. Verify: each file is newer than the combined output; the missing-role reasons
  cover every gap in `01_pay_rerun_by_role.xlsx` "All gaps".
  - Result (6.1–6.10):

## Phase 7: push to CDP (needs CDP access)

- [ ] **7.1 Dry run** `push_to_cdp.py companies`, then `pay`.
  - Verify: row counts equal the push file; 0 errors; the plan hash recorded.
  - Result:
- [ ] **7.2 `--apply`** with the plan hash. **Ask before running.**
  - Verify: CDP row counts went up by exactly the dry-run plan; one read-back query on 10 random rows matches
    the push file.
  - Result:
- [ ] **7.3 Promote** (a second person).
  - Verify: the promoted counts equal 7.2; `CDP_all_pushes.xlsx` refreshed.
  - Result:

## Phase 8: company data (§4)

- [ ] **8.1 API fields only** for the 169 (`--fields lei,business_id,ticker,exchange,head_office_city`), no
  report or AI. Dry run first.
  - Verify: fill rate of business_id, hq_city, ticker, exchange_primary for these 169 before vs after; 10 values
    checked against GLEIF / the register.
  - Result:
- [ ] **8.2 Financials and ownership** for the 341/342 (`--fields financials,ownership,company --local-reports ...`).
  - Verify: a pilot of 10 checked against the annual report (revenue, total assets, employees, owner); the existing
    `output_checks` pass; fill-rate gain recorded.
  - Result:
- [ ] **8.3 The 64 without an annual report**: API fields now, the rest after 4.1.
  - Verify: each of the 64 has API fields filled or a reason.
  - Result:
- [ ] **8.4 Push company data** through Phase 7 (companies, financials, ownership).

## Phase 9: board pay (after the CDP board template arrives)

- [ ] **9.1 Map our board role codes** (board_chair, board_vice_chair, non_executive_director,
  employee_representative, supervisory_board_member) to the CDP board role list; finish 1.9.
  - Verify: every held board line (11,365) has a CDP board role or a reason; auditors (459) stay out.
  - Result:
- [ ] **9.2 Value-check and build the board push file**, then Phase 7.
  - Verify: as 6.5–6.9, with the board size limits (fee 2m, committee 500k, meeting 300k).
  - Result:

## Phase 10: LTI extractor

Its own list: `docs/lti_handover_todo.md`. The pack adds these decisions and changes (from `08_LTI_extractor_review.md`):

- Project decided: `GOOGLE_CLOUD_PROJECT=allshares-data-ingest` in the personal `.lti_extractor.env`.
- Schema changes before use: `performance_target`, `page` on source quotes, `performance_unit` as printed plus
  `performance_basis`, a role mapping column from `ref_roles.xlsx`.
- Reports from our library through the hand-collected-batch route (`07_report_paths_required_companies.csv`).
  First check whether our `.md` files carry `--- Page N ---` markers.
- pay_roles stays the source of CDP Pay STI/LTI amounts; the LTI extractor fills only blanks (`comp_lti_max`,
  later `comp_lti_target`).
- Verify (pilot of 10): where both exist, the extractor's percent-of-base maximum equals pay_roles `lti_max`.

## Known and left as they are (no step)

- 111 group totals without `aggregate_excludes` already in CDP, and the 440 file-name-only sources already sent:
  "leave as is" (28 Nov). Step 2.3 and 1.5 only fix new rows.
- Spain senior management (IAGC report) and Greek / Spanish CFO pay are not in the documents.
- 893 annual reports have no `.md` beside them (`md_to_convert.xlsx`): the runner converts them itself; converting
  ahead only saves time.
- Skip Jev (standing decision).

## Decisions waiting on you or the CDP team (§9)

| # | Decision | Blocks |
|---|---|---|
| D1 | LTI target: only `comp_lti_target` / `comp_lti_max`, or also the Hub plan tables; is `gemini-3.5-flash` enabled | Phase 10 |
| D2 | `sti_paid`: awarded for the year or paid in the year | 1.6 |
| D3 | Former executives and part-year lines in the CDP Pay file or not | 6.9 |
| D4 | Which extra annual-report fields CDP wants a column for | 8.2 scope |
| D5 | Board template and role list (CDP team, Monday) | 1.9, Phase 9 |
| D6 | FX rates for HK$, S$, NIS, CA$ | 2.2, 8 held lines |
| D7 | Push `pay-roles-build` after the merge | 0.3 |
