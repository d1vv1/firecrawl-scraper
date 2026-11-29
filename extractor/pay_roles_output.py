"""The run-level files of the role-based pay extractor (pay_roles.py), and the checks that
decide which cells a gap-fill run asks about again.

From the companies/<id>.json files of one run:
  fact_pay_line.csv   one row per pay line, in the BigQuery fact_pay_line columns plus the
                      role and provenance columns; values verbatim (as printed, not scaled)
  evidence.csv        one row per filled cell: value, figure, unit and currency as printed,
                      page, chunk and the exact quote, and whether the quote was found
  role_review.csv     what a person should look at: role suggestions and unmapped titles,
                      missing required roles, totals that do not add up, unit and currency
                      warnings, quotes not found in the text
Nothing here changes a value: a check only adds a review row (and, for some, a gap).
"""
from __future__ import annotations

import csv
import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .pay_roles_schema import FIELDS
from .schemas import UNIT_MULTIPLIERS

FACT_COLUMNS = [
    "pay_line_id", "company_id", "fiscal_year", "role_title", "role_code", "role_disclosure",
    "is_aggregated", "aggregate_headcount", "aggregate_excludes", "months_in_role",
    "period_coverage", "pay_currency", "units", "base_salary", "token_salary", "benefits_value",
    "pension_contribution", "sti_paid", "sti_target_value", "sti_target_basis", "sti_max_value",
    "sti_max_basis", "lti_vested", "lti_granted", "lti_basis", "lti_units", "lti_face_value",
    "lti_fair_value", "lti_target_value", "lti_target_basis", "lti_max_value", "lti_max_basis",
    "performance_period_start", "performance_period_end", "total_remuneration"]
EXTRA_COLUMNS = ["role_detail", "cdp_role_id", "mapping_source", "mapping_confidence",
                 "person_name", "company_name", "country", "period_end", "fiscal_year_printed",
                 "source_file", "match_type", "ref_roles_version", "run_id", "review_flags"]
EVIDENCE_COLUMNS = ["pay_line_id", "company_id", "role_title", "role_detail", "field", "value",
                    "printed", "unit_printed", "unit", "currency_printed", "form", "includes",
                    "page", "chunk_id", "quote", "quote_found", "table_check", "goes_to",
                    "previous_value", "note", "source_file"]
REVIEW_COLUMNS = ["company_id", "company_name", "pay_line_id", "role_title", "kind", "field",
                  "detail", "gap"]

MONEY = [n for n, f in FIELDS.items() if f.cell.__name__ in ("PayCell", "LtiCell")]
TOTAL_PARTS = ["base_salary", "committee_fees", "meeting_fees", "benefits", "pension",
               "pension_allowance", "sti_paid", "sti_deferred", "other_pay"]
TOTAL_TOLERANCE = 0.005          # 0.5% of the total, or 1 printed unit, for rounding
TOKEN_SALARY_MAX = float(os.getenv("PAY_ROLES_TOKEN_SALARY_MAX", "1000"))   # in currency units

# The completeness rules of the Allshares role list ("When" column), per company: one of
# each group must be there. Supervisory board members count as board members.
COMPLETENESS = [
    ("CEO", {"ceo", "former_ceo"}),
    ("board chair", {"board_chair", "executive_chair"}),
    ("CFO or the executive group line", {"cfo", "executive_management_group"}),
    ("board members or the board group line",
     {"non_executive_director", "supervisory_board_member", "board_group",
      "employee_representative", "senior_independent_director", "audit_committee_chair",
      "remuneration_committee_chair", "nomination_committee_chair", "committee_chair_member",
      "board_vice_chair", "former_board_member"}),
]


@dataclass
class Finding:
    company_id: str
    company_name: str
    pay_line_id: str
    role_title: str
    kind: str
    field: str
    detail: str
    gap: bool                    # a gap-fill run asks about this cell again

    def row(self) -> dict:
        return {k: getattr(self, k) for k in REVIEW_COLUMNS}


# --- helpers ---------------------------------------------------------------------------------

def words(text: str | None) -> str:
    """Letters and digits only, lower case: how a quote is looked for in the text."""
    return re.sub(r"[\W_]+", "", (text or "").casefold())


CLOSE_COVERAGE = 0.8             # a "close" quote: this share of its words is in the chunk


def quote_found(quote: str | None, chunk_id: int | None, chunks: dict[int, str]) -> bool | None:
    """Whether the quote is in its chunk (or, failing that, any chunk). None: no quote."""
    if not quote:
        return None
    q = words(quote)
    if not q:
        return None
    if chunk_id in chunks and q in words(chunks[chunk_id]):
        return True
    return any(q in words(t) for t in chunks.values())


def quote_grade(quote: str | None, printed: str | None, chunk_id: int | None,
                chunks: dict[int, str]) -> str | None:
    """How well a cell's quote matches the text it was read from:
      exact    the quote is in the text as it stands (letters and digits);
      close    not as it stands, but the printed figure is in the quote's chunk and most of
               the quote's words are too: the AI tidied a damaged row (joined a wrapped label,
               skipped empty cells), which the prompt asks it to do;
      missing  neither: the figure may not come from the text.
    None when there is no quote (a line's own quote with no figure is graded on words)."""
    if not quote or not words(quote):
        return None
    if quote_found(quote, chunk_id, chunks):
        return "exact"
    home = [chunks[chunk_id]] if chunk_id in chunks else list(chunks.values())
    for text in home:
        body = words(text)
        figure = words(printed)
        if figure and figure not in body:
            continue
        tokens = [words(t) for t in re.split(r"[\s|]+", quote) if words(t)]
        if tokens and sum(t in body for t in tokens) / len(tokens) >= CLOSE_COVERAGE:
            return "close"
    return "missing"


def comparison_year(quote: str | None, fiscal_year: int | None) -> bool:
    """The quote shows the year before the pay year and not the pay year itself: the figure
    is likely the comparison year's (a table with one row per person and year)."""
    if not quote or not fiscal_year:
        return False
    years = set(re.findall(r"(?<!\d)((?:19|20)\d{2})(?!\d)", quote))
    return str(fiscal_year - 1) in years and str(fiscal_year) not in years


CURRENCY_WORDS = {"€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "eura": "EUR",
                  "ευρώ": "EUR", "$": "USD", "us$": "USD", "usd": "USD", "£": "GBP",
                  "gbp": "GBP", "kr": "KR", "kr.": "KR", "chf": "CHF", "fr.": "CHF",
                  "teur": "EUR", "keur": "EUR", "euroa": "EUR", "ευρω": "EUR", "ευρώ": "EUR",
                  "pound sterling": "GBP", "pounds sterling": "GBP", "sterling": "GBP",
                  "swiss francs": "CHF", "francs suisses": "CHF", "franken": "CHF",
                  "schweizer franken": "CHF", "tchf": "CHF", "kchf": "CHF"}


def currency_code(printed: str | None) -> str:
    """'€', 'Euro', 'euros' -> 'EUR'; an ISO code as it is; other text upper-cased."""
    p = (printed or "").strip().casefold()
    return CURRENCY_WORDS.get(p) or p.upper()


SCALE = {"thousands": 1_000, "millions": 1_000_000}
_NUMBER = re.compile(r"\(?-?\d[\d.,' \u00a0\u202f]*\d\)?|\d")


def unscale(cell) -> bool:
    """Values stay as printed (decided 24 Nov 2026). In a thousands or millions table the AI
    sometimes stored the full amount ("800" in a GBP 000 table read as 800000, about 5-15% of
    such cells in the FY2025 runs): set the value back to the printed figure and keep the
    AI's number as "scaled_by_ai". True when the cell was changed."""
    if not isinstance(cell, dict) or cell.get("value") is None:
        return False
    k = SCALE.get(cell.get("unit") or "")
    if not k:
        return False
    from .pay_tables import parse_figure
    v = float(cell["value"])
    for token in _NUMBER.findall(cell.get("printed") or ""):
        p = parse_figure(token)
        if p and v != p and abs(v - p * k) <= 0.005 * abs(v):
            cell["scaled_by_ai"] = cell["value"]
            cell["value"] = p
            return True
    return False


def unscale_line(line: dict) -> int:
    """unscale every cell of one AI line; the number of cells changed."""
    return sum(unscale(c) for c in line.values() if isinstance(c, dict))


# A unit printed with the figure itself ("€0.854 million", "66 mila", "£20m").
_PRINTED_SCALE = [
    (re.compile(r"milli?on|millones|milioni|milh(?:ão|ões)|\bmio\b|\bmn\b|\d\s?m\b"
                r"|\bm(?:eur|€|sek|nok|dkk|chf|gbp|£)|\b(?:€|£)\s?m\b", re.I),
     "millions", 1_000_000),
    (re.compile(r"thousand|\bmila\b|\bmil\b|tausend|\btsd\b|\d\s?k\b|\btkr\b|\btdkk\b"
                r"|\b[tk](?:eur|€|sek|nok|dkk|chf|gbp|£)|(?:€|£)\s?000|\b[tk]€", re.I),
     "thousands", 1_000),
]


def check_printed(cell) -> str | None:
    """The value must be a figure printed in `printed` (docs/md_conversion_issues.md, 29 Nov).
    Run after unscale. When the AI added cells ("16 | 37" stored as 53), took a figure from
    another cell, or divided or multiplied it, the value is moved to `not_printed_value` and
    blanked, so the cell is flagged and asked again rather than sent. A figure printed with
    its own unit word and stored in full ("€20m" as 20000000) becomes 20, unit millions.
    A printed dash or nil read as 0 stays. Returns what was done, or None."""
    if not isinstance(cell, dict) or cell.get("value") is None or not cell.get("printed"):
        return None
    from .pay_tables import parse_figure
    # Swiss and other thousands separators: "75’000", "75ʼ000", "75 000" (thin spaces)
    printed = re.sub(r"(?<=\d)[’‘ʼ   '](?=\d{3})", "", str(cell["printed"]))
    figures = [p for p in (parse_figure(t) for t in _NUMBER.findall(printed)) if p is not None]
    if not figures:
        return None
    v = float(cell["value"])
    if any(abs(abs(v) - abs(p)) <= 0.005 * max(1.0, abs(p)) for p in figures):
        return None
    # the same amount in full units, rounded: "14,111" read as 14.1 in a thousands table
    # (an Italian "14,111" can be 14.111 thousand or 14,111 units: either way EUR 14,111)
    k = SCALE.get(cell.get("unit") or "")
    if k and any(p and abs(abs(v) * k - abs(p)) <= 0.01 * abs(p) for p in figures):
        return None
    for pattern, unit, k in _PRINTED_SCALE:
        if pattern.search(printed):
            for p in figures:
                if p and abs(abs(v) - abs(p) * k) <= 0.005 * abs(v):
                    cell["scaled_by_ai"] = cell["value"]
                    cell["value"], cell["unit"] = p, unit
                    return "unit_from_printed"
    cell["not_printed_value"] = cell["value"]
    cell["value"] = None
    return "value_not_printed"


def check_printed_line(line: dict) -> int:
    """check_printed on every cell of one AI line; the number of cells blanked."""
    return sum(check_printed(c) == "value_not_printed" for c in line.values() if isinstance(c, dict))


# Size limits for one person, in USD (as correct_values.py, 28 Nov). Approximate rates are
# enough: a relabel needs the figure to be 10x over the limit in the table's unit.
SIZE_LIMIT_USD = {"base_salary": 6e6, "committee_fees": 5e5, "meeting_fees": 3e5,
                  "benefits": 1e6, "pension": 3e6, "pension_allowance": 1e6, "sti_paid": 15e6,
                  "sti_deferred": 15e6, "lti_vested": 4e7, "lti_granted": 4e7,
                  "other_pay": 15e6, "total": 6e7}
BOARD_SIZE_LIMIT_USD = {"base_salary": 2e6, "lti_vested": 1e6, "lti_granted": 1e6}
USD_PER = {"EUR": 1.08, "GBP": 1.27, "CHF": 1.13, "SEK": 0.095, "NOK": 0.093, "DKK": 0.145,
           "ISK": 0.0072, "USD": 1.0, "PLN": 0.25, "CZK": 0.043, "HUF": 0.0027}
COUNTRY_CURRENCY = {**{c: "EUR" for c in ("AT", "BE", "DE", "ES", "FI", "FR", "GR", "IE", "IT",
                                           "LU", "NL", "PT", "CY", "MT", "EE", "LV", "LT")},
                    "GB": "GBP", "CH": "CHF", "LI": "CHF", "SE": "SEK", "NO": "NOK",
                    "DK": "DKK", "IS": "ISK", "PL": "PLN", "CZ": "CZK", "HU": "HUF"}
BOARD_ROLE_CODES = {"board_chair", "board_vice_chair", "non_executive_director",
                    "supervisory_board_member", "board_group", "employee_representative",
                    "senior_independent_director", "audit_committee_chair",
                    "remuneration_committee_chair", "nomination_committee_chair",
                    "committee_chair_member", "former_board_member", "deputy_board_member"}


def relabel_units(lines: list[dict], country: str | None) -> int:
    """A "thousands" or "millions" unit taken from another table (docs/md_conversion_issues.md
    D3: FACC's fee table in full euros read with the next table's "EUR thousand").
      R2  one person's figure is 10x over the size limit in the stated unit, but between 100
          and the limit as full units -> unit "units";
      R3  the same printed unit in the same report, a figure over the limit in that unit and
          under it as full units -> the same fix.
    The AI's unit is kept as `unit_from_ai`. Totals of a group are left alone. Returns the
    number of cells relabelled."""
    relabelled: set[tuple] = set()
    n = 0
    for second_pass in (False, True):
        for item in lines:
            line, m = item["line"], item.get("mapping") or {}
            if line.get("is_aggregate"):
                continue
            board = (m.get("role_code") in BOARD_ROLE_CODES
                     or m.get("role_detail") in BOARD_ROLE_CODES)
            for f, usd_limit in SIZE_LIMIT_USD.items():
                c = line.get(f)
                if not filled(c) or c.get("unit") not in SCALE or c.get("form") in (
                        "number_of_instruments", "accounting_expense"):
                    continue
                rate = (USD_PER.get(currency_code(c.get("currency_printed")))
                        or USD_PER.get(COUNTRY_CURRENCY.get((country or "").upper(), "")))
                if not rate:
                    continue
                lim = BOARD_SIZE_LIMIT_USD.get(f, usd_limit) if board else usd_limit
                v, k = abs(float(c["value"])), SCALE[c["unit"]]
                key = (c.get("unit_printed"), c["unit"])
                r2 = v * k * rate > 10 * lim and 100 <= v * rate <= lim
                r3 = second_pass and key in relabelled and v >= 1000 and v * rate <= lim < v * k * rate
                if r2 or r3:
                    relabelled.add(key)
                    c["unit_from_ai"] = c["unit"]
                    c["unit"] = "units"
                    c["unit_note"] = ("R2: figure only plausible in full units" if r2 else
                                      "R3: same printed unit as an R2 fix in this report")
                    n += 1
    return n


def filled(cell) -> bool:
    return isinstance(cell, dict) and cell.get("value") is not None


def fiscal_year_int(fy: str | None, period_end: str | None) -> int | None:
    if period_end and re.match(r"\d{4}-\d{2}-\d{2}$", period_end):
        return int(period_end[:4])
    short = re.match(r"((?:19|20)\d{2})\s*/\s*(\d{2})$", (fy or "").strip())   # 2024/25
    if short:
        return int(short.group(1)[:2] + short.group(2))
    years = re.findall(r"(?:19|20)\d{2}", fy or "")
    return int(years[-1]) if years else None


def scale(cell: dict) -> float:
    """What one printed unit of this cell is in currency units (1 when the unit is unknown or
    a number of instruments)."""
    return float(UNIT_MULTIPLIERS.get(cell.get("unit") or "", 1))


def scaled(cell: dict) -> float:
    return cell["value"] * scale(cell)


def confirmed_by_gapfill(line: dict, fields: list[str]) -> bool:
    """A gap-fill asked about these cells again and the AI read the same figures (or found
    nothing else): asking once more would only repeat the answer."""
    asked = [line[f] for f in fields if isinstance(line.get(f), dict)
             and str(line[f].get("gapfill_note") or "").startswith("rechecked")]
    if not asked:
        return False
    for cell in asked:
        prev = cell.get("previous")
        if prev and prev.get("value") != cell.get("value"):
            return False
    return True


def _most(values: list[str]) -> str:
    values = [v for v in values if v]
    return Counter(values).most_common(1)[0][0] if values else ""


def _num(v) -> str:
    if v is None:
        return ""
    return str(int(v)) if float(v).is_integer() else repr(float(v))


# --- checks ----------------------------------------------------------------------------------

def check_company(doc: dict) -> list[Finding]:
    """Everything a person should look at in one company's result."""
    cid, cname = doc.get("company_id", ""), doc.get("company_name", "")
    out: list[Finding] = []

    def add(item, kind, detail, field="", gap=False):
        line = item["line"] if item else {}
        out.append(Finding(cid, cname, item["pay_line_id"] if item else "",
                           line.get("printed_title", ""), kind, field, detail, gap))

    lines = doc.get("lines", [])
    seen: dict[tuple, str] = {}
    for item in lines:
        line, m = item["line"], item["mapping"]
        title = line.get("printed_title", "")
        if m.get("excluded"):
            add(item, "excluded_line", f"left out of fact_pay_line: {m['excluded']}")
            continue
        if re.search(r"\bchair\b", title, re.I) and re.search(
                r"(?<![\w\-\u2010-\u2015])executive board member\b", title, re.I):
            add(item, "executive_chair_overlap",
                "check whether chair pay is already included in the CEO disclosure")
        if (m.get("role_code") == "executive_team_aggregate"
                and re.search(r"\bformer\b", title, re.I) and not line.get("period_quote")):
            add(item, "former_group_period",
                "verify the aggregate covers the reporting year, including any current-year payments")
        # roles
        if m["mapping_source"] == "suggestion":
            add(item, "role_suggestion", f"AI: {m.get('role_detail') or m.get('cdp_role_id')} "
                f"({m['mapping_confidence']}); reason: {line.get('suggestion_reason') or '-'}")
        elif m["mapping_source"] == "unmapped":
            add(item, "role_unmapped", m.get("note") or "no workbook title and no usable suggestion")
        elif m.get("note"):
            add(item, "role_disagree", f"title says {m['role_detail']}; {m['note']}")
        if m.get("title_part_year") and line.get("period_coverage") in ("full_year", "not_stated"):
            add(item, "period_check", f"the title marks a former holder but period_coverage is "
                f"{line.get('period_coverage')}")
        if (m.get("role_code") in {"ceo", "deputy_ceo", "cfo", "other_executive"}
                and (m.get("title_part_year") or line.get("period_coverage") in
                     ("joined_in_year", "left_in_year", "joined_and_left"))
                and not line.get("months_in_role")):
            add(item, "months_in_role", "part-year/former executive role has no month count; "
                "check the report for a stated date or duration", "months_in_role")
        if m.get("role_code") == "executive_team_aggregate" and line.get("is_aggregate"):
            if not line.get("aggregate_headcount"):
                add(item, "executive_aggregate", "executive aggregate has no reported headcount",
                    "aggregate_headcount")
            if not line.get("aggregate_excludes"):
                add(item, "executive_aggregate", "executive aggregate has no reported exclusions",
                    "aggregate_excludes")
        key = (title.casefold().strip(), (line.get("person_name") or "").casefold().strip())
        if key in seen:
            add(item, "duplicate_line", f"same title and name as {seen[key]}")
        seen[key] = item["pay_line_id"]
        # Camelot's table against the AI (pay_roles_tables.py)
        row = item.get("table_row") or {}
        for f, s in (item.get("table_check") or {}).items():
            cell = line.get(f) if isinstance(line.get(f), dict) else {}
            prev = (cell.get("previous") or {}).get("printed")
            where = f"PDF page {row.get('page')}, row '{str(row.get('label', ''))[:40]}'"
            if s == "table_replaced":
                add(item, "table_replaced", f"AI read {prev}, table has {cell.get('printed')} "
                    f"({where}); the table's figure is used", f)
            elif s == "table_added":
                add(item, "table_added", f"the table has {cell.get('printed')} ({where}); "
                    "the AI had none", f)
            elif s == "table_differs":
                add(item, "table_differs", f"AI read {cell.get('printed')} (quote found), "
                    f"table has {(item.get('table_figures') or {}).get(f)} ({where}); the "
                    "AI's figure stays", f)
            elif s == "ai_consistent":
                add(item, "table_other_split", f"the table ({where}) splits the pay another "
                    f"way; the AI's {cell.get('printed')} adds up to the same total and stays", f)
        # quotes (True/False: runs before quotes were graded)
        fy = fiscal_year_int(doc.get("fiscal_year"), doc.get("period_end"))
        for f in FIELDS:
            cell = line.get(f)
            if isinstance(cell, dict) and cell.get("not_printed_value") is not None:
                add(item, "value_not_printed", f"the AI gave {_num(cell['not_printed_value'])} "
                    f"but printed {cell.get('printed')!r}: not one printed figure (added cells, "
                    "another cell, or worked out); blanked", f, True)
            if filled(cell) and cell.get("unit_from_ai"):
                add(item, "unit_relabelled", f"{cell.get('printed')}: unit {cell['unit_from_ai']} "
                    f"-> units ({cell.get('unit_note')})", f, False)
            if not filled(cell):
                continue
            if item.get("quote_check", {}).get(f) in (False, "missing"):
                add(item, "quote_not_found", f"quote not in the text: {cell.get('quote')!r}", f, True)
            if comparison_year(cell.get("quote"), fy):
                add(item, "comparison_year", f"the quote shows {fy - 1}, not {fy}: "
                    f"{cell.get('quote')!r}", f, True)
        # units and currencies
        money = [(f, line[f]) for f in MONEY if filled(line.get(f))]
        # spellings of one currency and scale ("miles de €" / "miles €", "€" / "euros") are the
        # same: compare the currency code and the scale ("unit"), list the printed forms
        currencies = {c.get("currency_printed") for _, c in money if c.get("currency_printed")}
        units = {c.get("unit_printed") for _, c in money if c.get("unit_printed")}
        codes = {currency_code(x) for x in currencies}
        scales = {c.get("unit") for _, c in money if c.get("unit")}
        if len(codes) > 1 or len(scales) > 1:
            add(item, "currency_mix", f"currencies {sorted(currencies)}, units {sorted(units)}",
                "", False)
        for f, c in money:
            if c.get("unit") in ("thousands", "millions") and abs(c["value"]) >= 1_000_000:
                add(item, "unit_scale", f"{c.get('printed')} {c.get('unit_printed')}: looks like a "
                    "full amount in a thousands/millions table", f, True)
            if (f == "base_salary" and c.get("unit") == "units" and 0 < abs(c["value"]) < 1000
                    and not line.get("is_aggregate") and m.get("role_code") in
                    ("ceo", "cfo", "deputy_ceo", "coo", "other_executive")):
                add(item, "unit_scale", f"{c.get('printed')} {c.get('unit_printed')}: an executive "
                    "salary under 1,000 currency units; is the table in thousands?", f, True)
        # totals, compared in full currency units: a total in "EUR thousand" and parts in
        # "EUR" are the same money (the values themselves stay as printed)
        total = line.get("total")
        parts = [f for f in TOTAL_PARTS if filled(line.get(f))]
        if filled(total) and parts:
            base = sum(scaled(line[f]) for f in parts)
            sums = {"without LTI": base}
            if filled(line.get("lti_vested")):
                sums["with LTI vested"] = base + scaled(line["lti_vested"])
            if filled(line.get("lti_granted")):
                sums["with LTI granted"] = base + scaled(line["lti_granted"])
            whole = scaled(total)
            tol = max(scale(total), abs(whole) * TOTAL_TOLERANCE)
            if not any(abs(s - whole) <= tol for s in sums.values()):
                confirmed = confirmed_by_gapfill(line, ["total", *parts])
                add(item, "total_mismatch", f"total {total.get('printed')} "
                    f"{total.get('unit_printed') or ''} vs parts "
                    + ", ".join(f"{k} {_num(v)}" for k, v in sums.items())
                    + (" (full units)" if whole != total["value"] else "")
                    + ("; a gap-fill read the same figures again" if confirmed else ""),
                    "total", not confirmed)
        # an individual executive with no fixed pay at all
        if (m.get("role_code") in ("ceo", "cfo", "deputy_ceo", "coo", "other_executive")
                and line.get("role_disclosure") in ("individual", "individual_unnamed")
                and not filled(line.get("base_salary")) and not filled(total)
                and "base_salary" in doc.get("fields", FIELDS)):
            add(item, "empty_core", "no base salary and no total", "base_salary", True)

    kept = [x for x in lines if not x["mapping"].get("excluded")]
    found = ({x["mapping"].get("role_detail") for x in kept}
             | {d for x in kept for d in x["mapping"].get("also_role_details", [])})
    if doc.get("status") == "ok" and doc.get("run_mode") in ("role", "all"):
        asked = set(doc.get("roles") or []) or None
        for label, any_of in COMPLETENESS:
            if asked is not None and not (any_of & asked):
                continue                    # this request did not ask for these roles
            if not (any_of & found):
                add(None, "completeness", f"no {label}" + ("" if label.endswith("line")
                                                              else " line"))
    return out


# --- rows ------------------------------------------------------------------------------------

def fact_row(doc: dict, item: dict, run_id: str, flags: list[str]) -> dict:
    line, m = item["line"], item["mapping"]
    money = [line[f] for f in MONEY if filled(line.get(f))]
    row = {c: "" for c in FACT_COLUMNS + EXTRA_COLUMNS}
    row.update({
        "pay_line_id": item["pay_line_id"], "company_id": doc["company_id"],
        "fiscal_year": fiscal_year_int(doc.get("fiscal_year"), doc.get("period_end")) or "",
        "role_title": line.get("printed_title", ""), "role_code": m.get("role_code", ""),
        "role_disclosure": line.get("role_disclosure", ""),
        "is_aggregated": bool(line.get("is_aggregate")),
        "aggregate_headcount": _num(line.get("aggregate_headcount")),
        "aggregate_excludes": line.get("aggregate_excludes") or "",
        "months_in_role": _num(line.get("months_in_role")),
        "period_coverage": line.get("period_coverage", ""),
        "pay_currency": _most([c.get("currency_printed") for c in money]),
        "units": _most([c.get("unit_printed") for c in money]),
        "role_detail": m.get("role_detail", ""), "cdp_role_id": m.get("cdp_role_id", ""),
        "mapping_source": m.get("mapping_source", ""),
        "mapping_confidence": m.get("mapping_confidence", ""),
        "person_name": line.get("person_name") or "", "company_name": doc.get("company_name", ""),
        "country": doc.get("country", ""), "period_end": doc.get("period_end", ""),
        "fiscal_year_printed": doc.get("fiscal_year", ""),
        "source_file": doc.get("source_file", ""), "match_type": doc.get("match_type", ""),
        "ref_roles_version": doc.get("ref_roles_version", ""), "run_id": run_id,
        "review_flags": ";".join(sorted(set(flags))),
    })
    for name, f in FIELDS.items():
        cell = line.get(name)
        if not filled(cell) or not f.columns:
            continue
        row[f.columns[0]] = _num(cell["value"])
        if len(f.columns) == 2:
            row[f.columns[1]] = cell.get("form") or ""
    base = line.get("base_salary")
    if filled(base) and m.get("role_code") in ("ceo", "cfo", "deputy_ceo", "coo",
                                               "other_executive", "executive_chair"):
        scale = UNIT_MULTIPLIERS.get(base.get("unit") or "")
        if scale:
            row["token_salary"] = abs(base["value"]) * scale <= TOKEN_SALARY_MAX
    return row


def evidence_rows(doc: dict, item: dict) -> list[dict]:
    line, m = item["line"], item["mapping"]
    # a line merged in from another run (combined dataset) carries that run's chunk pages
    pages = item.get("chunk_pages") or doc.get("chunk_pages", {})
    out = []
    for name, f in FIELDS.items():
        cell = line.get(name)
        if not filled(cell):
            continue
        cid = cell.get("chunk_id")
        out.append({
            "pay_line_id": item["pay_line_id"], "company_id": doc["company_id"],
            "role_title": line.get("printed_title", ""), "role_detail": m.get("role_detail", ""),
            "field": name, "value": _num(cell["value"]), "printed": cell.get("printed") or "",
            "unit_printed": cell.get("unit_printed") or "", "unit": cell.get("unit") or "",
            "currency_printed": cell.get("currency_printed") or "", "form": cell.get("form") or "",
            "includes": cell.get("includes") or "",
            "page": ",".join(map(str, pages.get(str(cid), []))) if cid is not None else "",
            "chunk_id": "" if cid is None else cid, "quote": cell.get("quote") or "",
            "quote_found": item.get("quote_check", {}).get(name, ""),
            "table_check": (item.get("table_check") or {}).get(name, ""),
            "goes_to": "+".join(f.columns) or "evidence only",
            "previous_value": _num((cell.get("previous") or {}).get("value")),
            "note": "; ".join(x for x in (cell.get("gapfill_note"), cell.get("table_note")) if x),
            "source_file": doc.get("source_file", ""),
        })
    return out


def load_companies(run_dir: Path) -> list[dict]:
    docs = []
    for p in sorted((run_dir / "companies").glob("*.json")):
        if not p.name.endswith(".error.json"):
            docs.append(json.loads(p.read_text(encoding="utf-8")))
    return docs


def export(run_dir: Path) -> dict[str, int]:
    """Write fact_pay_line.csv, evidence.csv and role_review.csv for one run."""
    run_id = run_dir.name
    facts, evidence, review = [], [], []
    for doc in load_companies(run_dir):
        findings = check_company(doc)
        review += [f.row() for f in findings]
        by_line: dict[str, list[str]] = {}
        for f in findings:
            by_line.setdefault(f.pay_line_id, []).append(f.kind)
        for item in doc.get("lines", []):
            if item["mapping"].get("excluded"):
                continue                    # listed in role_review.csv as excluded_line
            facts.append(fact_row(doc, item, run_id, by_line.get(item["pay_line_id"], [])))
            evidence += evidence_rows(doc, item)
    for name, cols, rows in (("fact_pay_line.csv", FACT_COLUMNS + EXTRA_COLUMNS, facts),
                             ("evidence.csv", EVIDENCE_COLUMNS, evidence),
                             ("role_review.csv", REVIEW_COLUMNS, review)):
        with (run_dir / name).open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    return {"lines": len(facts), "cells": len(evidence), "review": len(review),
            "gaps": sum(1 for r in review if r["gap"])}
