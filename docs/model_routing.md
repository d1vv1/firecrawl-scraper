# Model routing: which model answers which question

Every AI question in the extractor goes through `extractor/models.py`. Each question is a
**task**, each task has a **tier**, and a tier is a model set in `.env`. When an answer
comes back without what the document should hold, the question is asked once more on the
next tier up, as long as the task's **ceiling** allows it.

## The three tiers

| Tier | Default model (`.env` setting) | Used for |
|---|---|---|
| **small** | `google/gemini-3.5-flash-lite` (`LLM_MODEL_SMALL`) | easy tasks, **once a task passes the agreement check below** (none has yet) |
| **standard** | `VERTEX_MODEL`, today `google/gemini-2.5-flash` (`LLM_MODEL_STANDARD`) | every task's first answer today |
| **deep** | `google/gemini-3.1-pro-preview` (`LLM_MODEL_DEEP`) | complex cases only: retries, hard input |

With `LLM_PROVIDER=foundry` every tier is the one Foundry deployment.

## Easy, standard and complex: the definitions

**Easy**: all of these hold:
- the answer is a pick from a fixed list, or a short label or mapping;
- the input is short: a cover page, one table, one description;
- no sums and no linking between tables;
- code can check the answer straight away.

An easy task may run on **small** only after it passes the agreement check: on at least
30 real inputs, the small model gives the standard model's answer at least 95% of the time.

**Standard**: reading many values, as printed, from selected pages of one company.

**Complex (deep)**: one of these holds:
1. **Not found**: a standard answer came back empty where the document should have the
   data (no LTI plan, no executive pay, core facts missing).
2. **Failed checks**: the answer fails the code checks (a quote not in the text, weights
   that don't add up, a plan stated without a target).
3. **Hard input from the start**: scanned pages, or linked tables built from more than
   about 60 pages. The caller passes `start_tier="deep"`. No mode does this today: none
   of the 1,926 annual-report PDFs in the local folder is scanned (checked 2026-11-29),
   and the LTI runner starts on standard and moves up as the handover's Pro fallback did.

## Every task, mode by mode

| Mode | Task | Tier | Ceiling | Moves up when |
|---|---|---|---|---|
| sector | `sector`: pick a class from the taxonomy | standard (easy) | standard | (on small: no class, or not in the taxonomy) |
| from_reports | `report_identity`: whose report, from the cover | standard (easy) | standard | (on small: no company or no fiscal year) |
| pay_tables | `pay_columns`: map a pay table's columns | standard (easy) | standard | (on small: a pay table whose mapping can't be used) |
| pay_roles_tables | `board_columns`: map a board pay table | standard (easy) | standard | (on small: no rows, a column twice or outside the table) |
| requote | `requote`: the passage as printed for a quote | standard (easy) | standard | (on small: fewer than half the quotes placed) |
| lti page finder | `lti_pages`: pick the LTI pages from a per-page digest | standard (easy) | standard | never; no pages → the whole report is read |
| ocr | `ocr`: copy page text from page images | standard | standard | never (two tries per call, as before) |
| pipeline / extract | `financials` | standard | deep | neither revenue nor total assets found (and no XBRL tag) |
| pipeline / extract | `qualitative` | standard | deep | never (no check) |
| datapoints | `datapoints`: company facts | standard | deep | an annual report answer misses more than half the core facts asked (revenue, total assets, legal name, fiscal year end, currency): deep is asked for the missing ones only, and they are merged in |
| pay | `pay`: pay per role, with page images | standard | deep | no executive pay found |
| pay | `opportunities`: STI/LTI targets | standard | deep | a plan stated but no target found |
| pay_roles | `pay_roles`: pay per role from reports on disk | standard | deep | no pay line found (not in a gap-fill run) |
| lti | `lti`: plans, participation, criteria | standard | deep | no plans found, or an error-level LTI check (`lti_checks`: plan links, weights, the No LTIP rules); warnings never move up |

The easy tasks have a ceiling of standard. So today they cost exactly what they did
before routing, and they never use up the company's one deep call before the main
question can.

## Limits that keep the cost known

- **One step up per question**: small → standard, or standard → deep. Never two.
- **One deep call per company per mode**: `pay_roles.run_company`, `pay_roles.run_gapfill`,
  `datapoints.collect` and `batch.process_company` each run inside `models.company()`.
  When the company's deep call is used up, the standard answer is kept.
- **Switches**:
  - `--model X` (`VERTEX_MODEL_OVERRIDE`) puts every tier on X and turns moving up off.
  - `LLM_NO_ESCALATE=1` turns moving up off and keeps the tiers.

## What is recorded

Each cached answer saves the model that gave it (`"model"`) and the route (`"route"`:
task, tier, model, moved up from, reason). pay_roles also writes `model_route` into each
company's JSON.

**Cache reuse**: a cached answer is used when it came from the task's tier or a higher one.
Answers saved before routing count as standard, so nothing already paid for is asked
again. A small answer never serves a standard task.

## Results of the agreement check (2026-11-29)

Small (`gemini-3.5-flash-lite`) against standard (`gemini-2.5-flash`), 30 real inputs per
task, the same input to both:

| Task | Inputs | Small agrees | Decision |
|---|---|---|---|
| sector | cached descriptions, input rebuilt exactly, against the cached standard answer | 19/30 = 63% | stays standard |
| pay_columns | cached table grids (no page text, the same for both) | 22/30 = 73% | stays standard |
| board_columns | cached board table grids (same) | 21/30 = 70% | stays standard |
| report_identity | first 6 pages of 30 random reports in the local folder | 14/30 = 47% | stays standard |
| requote, lti_pages | not tested (inputs not in the cache) | — | stays standard |

What the disagreements were:
- **pay and board tables:** small called 6 real pay or board tables "not a table". Those
  tables would be lost without any move up.
- **sector:** small picked a neighbouring class (31.09 against 31.01) or none at all.
- **report identity:** small gave wrong years (2026 for FY2025) and once the wrong document
  type. Standard, for its part, often left the country empty where small filled it.

Agreement is not accuracy: the standard answer is not always right either. But under the
95% rule, none of these tasks moves.

The check was a one-off script and is not in the repo. To check again (for example with a
newer small model), ask the same questions of both models on the same inputs. A task moves
only if it reaches 95%.

## Checking a change to the tiers

`tests/test_models.py` covers:
- the tier table and the `.env` settings;
- moving up once, and the deep limit per company;
- the ceiling;
- the cache rule;
- every task's move-up check;
- a test that no module calls `llm.call_llm` directly (a call, or `.retry_with`).
