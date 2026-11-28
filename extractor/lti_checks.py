"""Checks on an LTI answer (lti_schema), from the rules the handover's instruction states.

Two severities:

  error    the answer breaks a rule the tables depend on; extractor.lti asks the deep
           model again (once per company) when the standard answer has one
           - plan_id_duplicate     a plan_id used by two plan rows
           - plan_id_orphan        a participation / criteria row whose plan_id has no plan
           - weight_percent_form   a weight over 1 ("decimal ratio... never percent form")
           - weight_sum            a plan's standard metrics (no modifier) with every weight
                                   given, not summing to about 1.0 (per participant group)
           - no_ltip_mixed         a 'No LTIP' row next to other plans, or with rows in the
                                   other tables ("leave the other tables empty")
           - no_ltip_unquoted      a 'No LTIP' row with no source quote: the instruction
                                   allows it only when the report "clearly shows" no LTIP
           - schema_invalid        the answer does not fit the schema
  warning  recorded for review, never asked again
           - currency_not_iso      plan_currency / currency not an ISO 4217 code
           - date_format           a date not in M/D/YYYY (the preamble's format)
           - date_order            a start date after its end date
           - period_with_dates     a relative period filled while both exact dates are
                                   given ("MUST be null if both ... hold exact dates")
           - fiscal_year_range     a plan year more than 10 years before or 2 after the
                                   report's fiscal year
           - quote_not_in_text     a source quote not found in the pages the AI read

`check(answer, text, report_year)` returns the flags; each names the table, row and field.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from dataclasses import asdict, dataclass

from pydantic import ValidationError

from . import lti_schema
from .validate import ISO_4217, quote_in_text

WEIGHT_TOLERANCE = 0.02             # 0.98-1.02 counts as "approximately 1.0"
YEARS_BEFORE, YEARS_AFTER = 10, 2   # plausible plan years around the report's year
_DATE = re.compile(r"^(1[0-2]|[1-9])/(3[01]|[12]\d|[1-9])/(\d{4})$")

# (table, start field, end field, relative-period field or None)
DATE_PAIRS = [
    ("plans", "exercise_window_start", "exercise_window_end", "exercise_period"),
    ("participation", "vesting_period_start", "vesting_period_end", "vesting_period"),
    ("participation", "holding_period_start", "holding_period_end", "holding_period"),
    ("performance_criteria", "performance_period_start", "performance_period_end",
     "performance_period"),
    ("performance_criteria", "tsr_start_first_date", "tsr_start_last_date", None),
    ("performance_criteria", "tsr_end_first_date", "tsr_end_last_date", None),
]
CURRENCY_FIELDS = [("plans", "plan_currency"), ("participation", "currency")]


@dataclass(frozen=True)
class Flag:
    code: str
    severity: str           # "error" | "warning"
    table: str
    row: int | None         # index in the table
    field: str | None
    message: str

    def as_dict(self) -> dict:
        return asdict(self)


def _date(value: str | None) -> dt.date | None:
    m = _DATE.match((value or "").strip())
    if not m:
        return None
    try:
        return dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def check(answer: dict, text: str | None = None, report_year: int | None = None,
          variant: str = "named") -> list[Flag]:
    """Every flag for one answer (the dict of an EuropeanLTI(Named)Extraction)."""
    flags: list[Flag] = []
    add = lambda *a: flags.append(Flag(*a))  # noqa: E731

    model = lti_schema.VARIANTS[variant][0]
    try:
        model.model_validate(answer)
    except ValidationError as e:
        add("schema_invalid", "error", "", None, None, str(e).splitlines()[0][:200])
        return flags

    plans = answer.get("plans") or []
    part = answer.get("participation") or []
    crit = answer.get("performance_criteria") or []
    quotes = answer.get("source_quotes") or []

    # --- plan links ---------------------------------------------------------------------
    ids = [p["plan_id"] for p in plans]
    for i, p in enumerate(plans):
        if ids.count(p["plan_id"]) > 1 and ids.index(p["plan_id"]) != i:
            add("plan_id_duplicate", "error", "plans", i, "plan_id",
                f"plan_id {p['plan_id']} is used by more than one plan row")
    for table, rows in (("participation", part), ("performance_criteria", crit)):
        for i, r in enumerate(rows):
            if r["plan_id"] not in ids:
                add("plan_id_orphan", "error", table, i, "plan_id",
                    f"plan_id {r['plan_id']} is not in the plans table")

    # --- No LTIP ------------------------------------------------------------------------
    no_ltip = [i for i, p in enumerate(plans) if p.get("plan_type") == "No LTIP"]
    for i in no_ltip:
        if len(plans) > 1 or part or crit:
            add("no_ltip_mixed", "error", "plans", i, "plan_type",
                "a 'No LTIP' row next to other plans or rows in the other tables")
        if not any((q.get("quote") or "").strip() for q in quotes):
            add("no_ltip_unquoted", "error", "plans", i, "plan_type",
                "'No LTIP' with no source quote showing the report says so")

    # --- weights ------------------------------------------------------------------------
    groups: dict[tuple, list[tuple[int, float | None]]] = defaultdict(list)
    for i, r in enumerate(crit):
        w = r.get("weight")
        if w is not None and w > 1:
            add("weight_percent_form", "error", "performance_criteria", i, "weight",
                f"weight {w:g} is over 1: percent form, not a decimal ratio")
        if not r.get("modifier"):
            groups[(r["plan_id"], r.get("participant_group") or "")].append((i, w))
    for (plan_id, group), rows in groups.items():
        weights = [w for _, w in rows]
        if any(w is None for w in weights) or any(w > 1 for w in weights):
            continue                  # not all disclosed, or already flagged as percent form
        total = sum(weights)
        if abs(total - 1.0) > WEIGHT_TOLERANCE:
            add("weight_sum", "error", "performance_criteria", rows[0][0], "weight",
                f"plan {plan_id} ({group or 'all'}): standard metric weights sum to {total:.3g}")

    # --- currencies ---------------------------------------------------------------------
    tables = {"plans": plans, "participation": part, "performance_criteria": crit}
    for table, field in CURRENCY_FIELDS:
        for i, r in enumerate(tables[table]):
            c = r.get(field)
            if c and c.strip().upper() not in ISO_4217:
                add("currency_not_iso", "warning", table, i, field, f"{c!r} is not ISO 4217")

    # --- dates and periods --------------------------------------------------------------
    for table, start, end, period in DATE_PAIRS:
        for i, r in enumerate(tables[table]):
            for f in (start, end):
                if r.get(f) and _date(r[f]) is None:
                    add("date_format", "warning", table, i, f, f"{r[f]!r} is not M/D/YYYY")
            a, b = _date(r.get(start)), _date(r.get(end))
            if a and b and a > b:
                add("date_order", "warning", table, i, start, f"{r[start]} is after {r[end]}")
            if period and a and b and r.get(period):
                add("period_with_dates", "warning", table, i, period,
                    f"{period} filled although both exact dates are given")

    # --- plan years ---------------------------------------------------------------------
    if report_year:
        for i, p in enumerate(plans):
            y = p.get("fiscal_year")
            if y and not report_year - YEARS_BEFORE <= y <= report_year + YEARS_AFTER:
                add("fiscal_year_range", "warning", "plans", i, "fiscal_year",
                    f"plan year {y} is far from the report's year {report_year}")

    # --- quotes -------------------------------------------------------------------------
    if text:
        for i, q in enumerate(quotes):
            if (q.get("quote") or "").strip() and quote_in_text(q["quote"], text) is None:
                add("quote_not_in_text", "warning", "source_quotes", i, q.get("field"),
                    "quote not found in the pages the AI read")
    return flags


def errors(flags: list[Flag]) -> list[Flag]:
    return [f for f in flags if f.severity == "error"]


def summary(flags: list[Flag]) -> dict[str, int]:
    """{code: count}, errors first."""
    out: dict[str, int] = {}
    for f in sorted(flags, key=lambda f: (f.severity != "error", f.code)):
        out[f.code] = out.get(f.code, 0) + 1
    return out
