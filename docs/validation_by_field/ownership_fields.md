# Ownership fields: validation by field

As of 30 Nov 2026. Delivered workbook: `output/cdp/CDP_data_20261129.xlsx`, sheet **Ownership**
(790 rows). See [README.md](README.md) for how to read an entry.

The Ownership sheet has four data columns: `controlling_owner`, `owner_name`, `voting_pct`,
`has_pe_stake` (plus `company_name`, `year`, `source`). They are built in
`extractor/cdp_excel.py:468-475` from six datapoints fields. `ownership_type` and
`ultimate_parent` are read and checked but **not delivered**.

## Rules that apply to every ownership field

- Values come from the combined datapoints run, company grain, with "Fail (hard)" values left
  out (`extractor/cdp_excel.py:199-211`). Soft failures are delivered.
- A row is written only when the company's fiscal year is 2025 (`extractor/cdp_excel.py:455-457`)
  **and** `controlling_owner` has a value that maps to the template's list
  (`extractor/cdp_excel.py:468-469`). A company with only an owner name, or only a holder list,
  gets no Ownership row.
- One row per company and year; a later duplicate wins (`extractor/cdp_excel.py:508`).
- The row's `source` is the `controlling_owner` value's link (`extractor/cdp_excel.py:474`).
- Ownership facts read from a report without a date are dated with the report's year end, else
  the day they were read (`extractor/datapoints.py:3169-3175`).
- The identity check grades report values C when the report names another country or company
  (`extractor/datapoints.py:1622`). Grade C is not a gate.
- In the AI pass, ownership facts are read from the report's "ownership" topic
  (`extractor/datapoints.py:1014-1017`). The prompt defines the controlling owner as the holder
  of 20% or more of the votes, **or** one stated as the controlling, principal or majority owner,
  or the parent company (`prompts/datapoints_system.md:99-101`). The code does not test the
  stake (see Gaps).

---

### `largest_holders` — the largest shareholders as listed, with stakes

- **Delivered as:** not as a column. Used to compute `voting_pct` (below).
- **Sources, in order:** the AI pass over the annual report or fallback documents. Written as
  "Name 12.3%; Name 5%" (`extractor/datapoints.py:962-966`). A holder needs a name and a quote.
- **Checks while extracting:**
  - Only the **first** holder's quote is used to place and verify the value
    (`extractor/datapoints.py:966`: `holders[0]`). The other holders' quotes are not checked.
- **Checks after extraction:**
  - CORE-01 (hard) link present. CORE-03 (hard): the first holder's quote is in the source.
  - CORE-02 is n/a: the field counts as "a classification or summary"
    (`extractor/output_checks.py:335-336`).
  - NUM-06 (hard): every stake is 0-100 (`extractor/output_checks.py:530-533`).
  - NUM-07 (hard): stakes add up to 100.5% or less (`extractor/output_checks.py:542-546`).
  - Both use the pattern `(-?[\d.]+)%`: a stake written "7 %" (space before %) is not read.
    Values written by the current code have no space (`extractor/datapoints.py:965`).
  - CORE-04 (soft) period end present.
  - In the run: 796 Pass, 36 Fail (hard); NUM-07 failed 15 times.
- **Delivery gate:** hard-fail filter.
- **Gaps:** no check that the list is the top holders and not a partial list; no check that
  stakes are votes and not capital; no check of the 2nd and later holders against the source.

### `controlling_owner` — the kind of controlling owner

- **Delivered as:** Ownership `controlling_owner`, mapped to the template's list
  (`extractor/cdp_excel.py:83-87`): corporate → corporate; none, widely_held → widely_held;
  family, individual, founder → family_founder; state; private_equity; venture_capital;
  institutional; foundation; members, cooperative → members; other, unknown → unknown.
  **"employees" is not in the map: such a company gets no Ownership row** (one company in the run).
- **Sources, in order:**
  1. Companies House PSC register (UK only): the active PSC with the highest band, if 25% or more.
     A corporate PSC gives "corporate", a person gives "family". Grade B, method API
     (`extractor/apis.py:278-291`; band from the nature of control, `:336-341`).
  2. The AI pass: the controlling owner's `holder_type`, mapped by `OWNER_CATEGORY`
     (`extractor/datapoints.py:159-161`, `:947-948`).
  3. "none" when the AI gave no owner and its quote says no shareholder holds 20%
     (English or German pattern) (`extractor/datapoints.py:956-960`).
  When PSC and AI are both B, `best()` prefers the API source (`extractor/datapoints.py:1816`).
- **Checks while extracting:** a PSC with only "significant influence" (no percentage band)
  is not used (`extractor/apis.py:336-341`).
- **Checks after extraction:**
  - COD-01 (hard): value in the allowed set (`extractor/output_checks.py:97`, `:431-432`).
  - CORE-01 (hard), CORE-03 (hard) for report values; CORE-02 n/a (a classification).
  - CORE-04 (soft).
  - In the run: 821 Pass, 38 Fail (hard).
- **Delivery gate:** hard-fail filter; value must be in the OWNER map.
- **Gaps:**
  - No code check that the owner holds 20% or more. The AI's owner is stored whatever its stake
    (`extractor/datapoints.py:943-948`), and the prompt also accepts a "principal" owner below 20%. In the delivered sheet, 13 rows with an owner other
    than widely_held have `voting_pct` under 20 (for example Heineken Holding 0.03, Ackermans &
    van Haaren 1.54, Buzzi 9.99).
  - The type and the name can come from different sources (PSC type, AI name, or the reverse).
  - 65 `controlling_owner` values and 65 `ownership_type` values in the run were derived from
    `largest_holders` by older code ("derived from largest_holders" in the note). The current
    rule no longer sets "none" from a list (`extractor/datapoints.py:2816-2839`), but those saved
    values remain.

### `controlling_owner_name` — the controlling owner's name

- **Delivered as:** Ownership `owner_name`. Empty when the owner is widely_held or unknown
  (`extractor/cdp_excel.py:471`).
- **Sources, in order:**
  1. Companies House PSC name, grade A (`extractor/apis.py:288-289`).
  2. The AI's controlling owner name (`extractor/datapoints.py:944-946`).
  3. Derived from `largest_holders`: the largest named holder if it holds 20% or more; needs two
     or more named holders with stakes; group lines ("Institutional", "Free float") are skipped
     (`extractor/datapoints.py:2796-2813`, `:2816-2839`). Only the name is set; the type stays
     open.
  4. When `controlling_owner` is "none", an empty name says "not applicable"
     (`extractor/datapoints.py:2681-2688`).
- **Checks after extraction:** CORE-02 (hard): the name's words are in the quote
  (`extractor/output_checks.py:94`, `:373-378`). CORE-03 (hard). In the run: 591 Pass, 64 Fail
  (hard) (46 on CORE-02).
- **Delivery gate:** hard-fail filter. Delivered only when `controlling_owner` is delivered.
- **Gaps:** no check that the name appears in `largest_holders`; no check that its stake is
  20% or more; a PSC or AI name may be an immediate parent, not the ultimate owner.

### `voting_pct` — the controlling owner's share (computed at delivery)

- **Delivered as:** Ownership `voting_pct`.
- **How it is computed** (`extractor/cdp_excel.py:215-223`): the first 12 characters of
  `controlling_owner_name` are looked for in each part of `largest_holders`; the first part that
  contains them gives its percentage.
- **Checks:** none beyond those on the two inputs.
- **Gaps:**
  - It is the holding as listed, which may be capital, not votes.
  - A 12-character prefix can match another holder with a similar name.
  - It is computed from the raw name even when the owner is widely_held: 10 widely_held rows
    in the delivered sheet have a `voting_pct`.
  - When the name is not in the list (often with a PSC name), it is empty: 512 owner names,
    409 `voting_pct` values delivered.
  - No check that it is 20% or more for a controlling owner (13 rows below 20%).

### `ownership_type` — ownership category

- **Delivered as:** not delivered.
- **Sources:** derived from the AI's controlling owner type (`OWNERSHIP_TYPE`,
  `extractor/datapoints.py:163-167`). A company owner gives "subsidiary" only with more than 50%
  or control words in the quote (`extractor/datapoints.py:949-953`). "widely_held" with
  controlling_owner "none" (`:960`).
- **Checks after extraction:** COD-01 (hard), allowed set (`extractor/output_checks.py:98`).
- **Gaps:** not tied to `controlling_owner` when that came from the PSC register.

### `pe_stake_5pct` — a private-equity holder with 5% or more

- **Delivered as:** Ownership `has_pe_stake`: TRUE when the value is "yes", else empty
  (`extractor/cdp_excel.py:473`). 30 TRUE in the delivered sheet.
- **Sources:** the AI pass. "yes" when a holder of 5% or more, or the controlling owner, has
  holder type private_equity (`extractor/datapoints.py:967-973`). The current code never writes
  "no": a partial holder list cannot prove there is none (`:974`). The run still holds 874 "no"
  values saved by earlier code versions; the workbook ignores them.
- **Checks after extraction:** COD-01 (hard): "yes" or "no". CORE-03 (hard).
- **Gaps:** the PE type is the AI's label; no list of PE firms is used. The controlling owner
  counts as PE even when its stake is not stated (`extractor/datapoints.py:969`).

### `ultimate_parent` — the top company of the group

- **Delivered as:** not delivered.
- **Sources, in order:** GLEIF level 2 parent (A), or a reporting exception: NO_KNOWN_PERSON and
  NATURAL_PERSONS give "none (top of group)"; NON_CONSOLIDATING gives "none (no consolidating
  parent)" only when signed off (`extractor/apis.py:131-166`); ESEF tag of the ultimate parent
  (A) (`extractor/datapoints.py:2771-2776`); a corporate PSC with 50% or more, which is the
  **immediate** parent (B) (`extractor/apis.py:292-294`); the AI's ultimate parent, or a company
  owner over 50% as "immediate parent" (`extractor/datapoints.py:936-938`, `:954-955`).
  In the run, 934 of about 1,030 come from GLEIF.
- **Checks while extracting:** dropped when it is the company itself
  (`extractor/datapoints.py:2308-2311`, `same_company` `:1667-1671`).
- **Checks after extraction:** CORE-02/03 (hard) for document values.
- **Gaps:** PSC and AI values may be the immediate parent. Not compared with
  `controlling_owner` or with GLEIF.

---

## Cross-field checks that exist

| Check | Fields | Where | Effect |
|---|---|---|---|
| Stakes 0-100 and total ≤ 100.5% | largest_holders | NUM-06, NUM-07, `extractor/output_checks.py:528-546` | hard fail |
| Owner name from holders: largest ≥ 20%, two or more named holders | largest_holders → controlling_owner_name | `extractor/datapoints.py:2816-2839` | name filled |
| "none" owner → name "not applicable" | controlling_owner, controlling_owner_name | `extractor/datapoints.py:2681-2688` | note only |
| Subsidiary type only with > 50% or control words | ownership_type, controlling_owner | `extractor/datapoints.py:949-953` | type not set |
| PE "yes" from holders ≥ 5% typed PE | pe_stake_5pct, largest_holders | `extractor/datapoints.py:967-973` | yes set |
| Ultimate parent is not the company itself | ultimate_parent, legal_name | `extractor/datapoints.py:2308-2311` | dropped |
| voting_pct looked up from the holder list | controlling_owner_name, largest_holders | `extractor/cdp_excel.py:215-223` | computed |

## Cross-field checks that are missing

- `controlling_owner` / `controlling_owner_name` vs `largest_holders`: the owner is in the list,
  with 20% or more. (13 delivered rows are below 20%.)
- `controlling_owner` = widely_held vs a holder of 20% or more in the list.
- `voting_pct` only for a delivered owner (10 widely_held rows have one).
- `ownership_type` vs `controlling_owner` when they come from different sources.
- `ultimate_parent` vs `controlling_owner` and vs GLEIF level 2.
- `pe_stake_5pct` vs the holder list (only the AI's holder type decides).
- Stakes as votes vs capital (dual-class shares).
- "employees" owners: dropped by the OWNER map instead of being mapped or flagged.
