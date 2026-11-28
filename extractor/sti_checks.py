"""Checks on an STI answer (sti_schema), from the rules the handover's remuneration
instruction states. Flags as in lti_checks (lti_checks.Flag, errors, summary).

  error    extractor.sti asks the deep model again (once per company) when the standard
           answer has one
           - plan_id_duplicate     a plan_id used by two plan rows
           - plan_id_orphan        a criterion whose plan_id has no plan ("All criteria rows
                                   must reference a valid plan_id")
           - weight_percent_form   a weight over 1 ("weight: DECIMAL RATIO")
           - weight_sum            a plan's criteria, every weight given, not summing to
                                   about 1.0 (a weight is a share "of the total plan")
           - ratio_percent_form    max_pct_of_salary over 5 (500%), achievement_pct over 3,
                                   or a payout multiplier over 5: percent form, not the
                                   decimal ratio the instruction asks for
           - schema_invalid        the answer does not fit the schema
  warning  recorded for review, never asked again
           - na_as_text            a level or value written "N/A", "-" or the like (the
                                   instruction asks for NULL)
           - sti_period_missing    two STI rows for the same plan_year with no period given
                                   ("For STI with separate half-year periods, ALWAYS fill")
           - plan_year_range       a plan year more than 10 years before or 2 after the
                                   report's fiscal year
           - publish_year          the report's publish_year is not the report's fiscal year
           - quote_not_in_text     a source quote not found in the text the AI read
"""

from __future__ import annotations

import re
from collections import defaultdict

from pydantic import ValidationError

from .lti_checks import WEIGHT_TOLERANCE, YEARS_AFTER, YEARS_BEFORE, Flag, errors, summary
from .sti_schema import RemunerationExtraction
from .validate import quote_in_text

__all__ = ["check", "errors", "summary"]

MAX_SALARY_RATIO = 5.0         # 500% of salary: anything above is percent form
MAX_ACHIEVEMENT = 3.0          # 300%
MAX_PAYOUT = 5.0               # a payout multiplier of 5x
LEVEL_FIELDS = ("ongoing_target_level", "ongoing_min_level", "ongoing_max_level",
                "paid_target_level", "paid_min_level", "paid_max_level", "achievement_value")
_NA = re.compile(r"^\s*(n/?a\*?|-+|–|—|ei sovellettavissa|not applicable|n\.a\.)\s*$", re.I)


def check(answer: dict, text: str | None = None, report_year: int | None = None,
          variant: str = "benchmark") -> list[Flag]:
    """Every flag for one answer (the dict of a RemunerationExtraction)."""
    flags: list[Flag] = []
    add = lambda *a: flags.append(Flag(*a))  # noqa: E731

    try:
        RemunerationExtraction.model_validate(answer)
    except ValidationError as e:
        add("schema_invalid", "error", "", None, None, str(e).splitlines()[0][:200])
        return flags

    plans = answer.get("plans") or []
    crit = answer.get("criteria") or []
    quotes = answer.get("source_quotes") or []

    # --- plan links ---------------------------------------------------------------------
    ids = [p["plan_id"] for p in plans]
    for i, p in enumerate(plans):
        if ids.count(p["plan_id"]) > 1 and ids.index(p["plan_id"]) != i:
            add("plan_id_duplicate", "error", "plans", i, "plan_id",
                f"plan_id {p['plan_id']} is used by more than one plan row")
    for i, c in enumerate(crit):
        if c["plan_id"] not in ids:
            add("plan_id_orphan", "error", "criteria", i, "plan_id",
                f"plan_id {c['plan_id']} is not in the plans table")

    # --- weights ------------------------------------------------------------------------
    by_plan: dict[int, list[tuple[int, float | None]]] = defaultdict(list)
    for i, c in enumerate(crit):
        w = c.get("weight")
        if w is not None and w > 1:
            add("weight_percent_form", "error", "criteria", i, "weight",
                f"weight {w:g} is over 1: percent form, not a decimal ratio")
        by_plan[c["plan_id"]].append((i, w))
    for plan_id, rows in by_plan.items():
        weights = [w for _, w in rows]
        if any(w is None for w in weights) or any(w > 1 for w in weights):
            continue
        total = sum(weights)
        if abs(total - 1.0) > WEIGHT_TOLERANCE:
            add("weight_sum", "error", "criteria", rows[0][0], "weight",
                f"plan {plan_id}: criteria weights sum to {total:.3g}")

    # --- ratios in percent form ---------------------------------------------------------
    for i, p in enumerate(plans):
        v = p.get("max_pct_of_salary")
        if v is not None and v > MAX_SALARY_RATIO:
            add("ratio_percent_form", "error", "plans", i, "max_pct_of_salary",
                f"{v:g} times base salary: percent form, not a decimal ratio")
    for i, c in enumerate(crit):
        v = c.get("achievement_pct")
        if v is not None and v > MAX_ACHIEVEMENT:
            add("ratio_percent_form", "error", "criteria", i, "achievement_pct",
                f"achievement {v:g}: percent form, not a decimal ratio")
        for f in ("min_payout_pct", "target_payout_pct", "max_payout_pct"):
            v = c.get(f)
            if v is not None and v > MAX_PAYOUT:
                add("ratio_percent_form", "error", "criteria", i, f,
                    f"payout {v:g}: percent form, not a decimal ratio")

    # --- N/A written as text ------------------------------------------------------------
    for i, c in enumerate(crit):
        for f in LEVEL_FIELDS:
            if c.get(f) and _NA.match(c[f]):
                add("na_as_text", "warning", "criteria", i, f,
                    f"{c[f]!r} should be null (not available)")

    # --- STI periods --------------------------------------------------------------------
    sti_by_year: dict[int, list[int]] = defaultdict(list)
    for i, p in enumerate(plans):
        if p.get("plan_type") == "STI":
            sti_by_year[p["plan_year"]].append(i)
    for year, rows in sti_by_year.items():
        if len(rows) > 1:
            for i in rows:
                if not (plans[i].get("plan_period_specifications") or "").strip():
                    add("sti_period_missing", "warning", "plans", i,
                        "plan_period_specifications",
                        f"{len(rows)} STI rows for {year}; this one names no period")

    # --- years --------------------------------------------------------------------------
    if report_year:
        for i, p in enumerate(plans):
            y = p.get("plan_year")
            if y and not report_year - YEARS_BEFORE <= y <= report_year + YEARS_AFTER:
                add("plan_year_range", "warning", "plans", i, "plan_year",
                    f"plan year {y} is far from the report's year {report_year}")
        py = (answer.get("report") or {}).get("publish_year")
        if py and py != report_year:
            add("publish_year", "warning", "report", None, "publish_year",
                f"publish_year {py}, the report is for {report_year}")

    # --- quotes -------------------------------------------------------------------------
    if text:
        for i, q in enumerate(quotes):
            if (q.get("quote") or "").strip() and quote_in_text(q["quote"], text) is None:
                add("quote_not_in_text", "warning", "source_quotes", i, q.get("field"),
                    "quote not found in the text the AI read")
    return flags
