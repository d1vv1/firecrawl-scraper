"""
STI (and LTI) plans from remuneration reports: the LTI_data_extractor handover's
remuneration benchmark schema (schemas/remuneration.py), copied word for word. Only the
imports and the SchemaPiece registration were removed, since this repo calls the model
itself. The handover wrote it for Nordic remuneration reports and ran it as a dormant
pipeline (main_remuneration.py); its instruction is not specific to a country.

  Report (1)
    +-- Plan (0..N, plan_type = LTI | STI; one STI row per bonus period)
          +-- Criterion (0..N per plan): metric, weight, levels, payout, achievement

SourceQuote, AttentionFlag and SYSTEM_PREAMBLE are the handover's schemas/_common.py,
shared with lti_schema (the same file in the handover).

tests/test_sti_schema.py checks this file against the handover original.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from .lti_schema import SYSTEM_PREAMBLE, AttentionFlag, SourceQuote, gemini_response_schema

# The handover gave this schema no version; this one names the copy (2026-11-28 zip).
SCHEMA_VERSION = "rem_handover_2026-11-28"
SECTION_KEY = "RemunerationBenchmark"      # the handover's section_key


def handover_metadata(filename: str) -> str:
    """The document metadata line main_remuneration.process_single sent."""
    return f"source=remuneration_report; filename={filename}"


# ============================================================================
# Enums
# ============================================================================

PlanType = Literal["LTI", "STI"]

TargetGroup = Literal["CEO", "Deputy_CEO", "Management", "Key_Employees"]

CriterionType = Literal[
    "EBT", "EBIT", "EBITDA_EBITA", "EPS", "NET_INCOME", "EVA",
    "CASH_FLOW", "REVENUE", "ROCE", "ROA", "ROE", "ROI",
    "aTSR", "rTSR", "ESG", "OTHER",
]


# ============================================================================
# Report (one per document)
# ============================================================================

class ReportInfo(BaseModel):
    """Report-level data that is not plan-specific."""

    company_name: str = Field(
        default="",
        description="The company name as stated in the report.",
    )
    publish_year: int = Field(
        description=(
            "The fiscal year this remuneration report covers. "
            "E.g. a report published in 2025 covering FY2024 → publish_year = 2024."
        ),
    )
    financial_development_graph: bool = Field(
        default=False,
        description=(
            "TRUE if the report includes a graphical summary of 5-year financial "
            "development (e.g. a chart showing revenue, profit, or share price over "
            "5 years). FALSE if no such graph exists."
        ),
    )
    avg_base_salary_disclosed: bool = Field(
        default=False,
        description=(
            "TRUE if the report discloses the average employee BASE salary "
            "(fixed pay). FALSE if not disclosed."
        ),
    )
    avg_variable_salary_disclosed: bool = Field(
        default=False,
        description=(
            "TRUE if the report discloses the average employee VARIABLE "
            "remuneration (bonuses, incentives). FALSE if not disclosed."
        ),
    )
    deputy_ceo_remuneration_disclosed: Optional[bool] = Field(
        default=None,
        description=(
            "TRUE if the report discloses Deputy CEO / Vice CEO remuneration. "
            "FALSE if a Deputy CEO exists but remuneration is not disclosed. "
            "Null if the company has no Deputy CEO position at all."
        ),
    )
    note: str = Field(
        default="",
        description=(
            "Free-text note for any special observations about the report "
            "(e.g. unusual structures, missing sections, one-off situations). "
            "Empty string if nothing noteworthy."
        ),
    )


# ============================================================================
# Plan (0..N per report, plan_type discriminates LTI vs STI)
# ============================================================================

class PlanRow(BaseModel):
    """One row per distinct incentive plan (LTI or STI) in the report."""

    plan_id: int = Field(
        description=(
            "Unique identifier for this plan (1, 2, 3, ...). "
            "Global numbering across both LTI and STI plans. "
            "Increment only for entirely separate incentive programs."
        ),
    )
    plan_type: PlanType = Field(
        description=(
            "LTI = Long-Term Incentive (multi-year performance/share plan). "
            "STI = Short-Term Incentive (annual bonus plan)."
        ),
    )
    plan_name: Optional[str] = Field(
        default=None,
        description=(
            "A descriptive label for this plan row. "
            "For STI with separate periods: 'STI H1 2024', 'STI H2 2024'. "
            "If a role change occurred: append role tag, e.g. 'STI H1 2024 (Ex-CEO)', "
            "'STI H1 2024 (CEO)'. Use 'Ex-' prefix for the departing executive. "
            "For LTI: use the official program name from the report, e.g. "
            "'Performance Share Plan 2024-2026'. Null if no name or label applies."
        ),
    )
    plan_year: int = Field(
        description=(
            "The year this plan instance covers. "
            "E.g. a 2024-2026 LTI plan starting in 2024 → plan_year = 2024. "
            "For STI, the bonus year (e.g. 2024 for FY2024 bonus)."
        ),
    )
    plan_period_specifications: Optional[str] = Field(
        default=None,
        description=(
            "The specific period this plan instance covers. "
            "For STI with separate half-year periods, ALWAYS state the period "
            "(e.g. 'H1 2024', 'H2 2024'). "
            "For LTI, state the performance period (e.g. '2024-2026'). "
            "Null ONLY if no period details are available."
        ),
    )
    target_group: Optional[TargetGroup] = Field(
        default=None,
        description=(
            "The primary target group for this plan if disclosed. "
            "CEO = plan specifically for the CEO. "
            "Deputy_CEO = plan specifically for the Deputy/Vice CEO. "
            "Management = plan for the broader management team. "
            "Key_Employees = plan for key employees beyond management. "
            "Null if not specified or if the plan covers multiple groups."
        ),
    )
    max_pct_of_salary: Optional[float] = Field(
        default=None,
        description=(
            "The plan's maximum opportunity as a decimal ratio of base salary. "
            "E.g. 1.5 means 150% of base salary. 0.6 means 60%. "
            "Null if not disclosed."
        ),
    )
    max_shares: Optional[int] = Field(
        default=None,
        description=(
            "The maximum number of shares/instruments in this plan. "
            "Typically only relevant for LTI plans. "
            "Null if not disclosed or not applicable."
        ),
    )
    total_achievement_pct_disclosed: Optional[bool] = Field(
        default=None,
        description=(
            "TRUE if the report discloses the overall/total achievement of this "
            "plan as a percentage (e.g. 'total payout was 85% of maximum'). "
            "FALSE if not disclosed. Null if not applicable (ongoing plan)."
        ),
    )


# ============================================================================
# Criterion (0..N per plan, linked by plan_id)
# ============================================================================

class CriterionRow(BaseModel):
    """One row per performance criterion per plan."""

    plan_id: int = Field(
        description="Foreign key -- must match a plan_id from the plans list.",
    )
    criterion_name: str = Field(
        default="",
        description=(
            "The name of the performance criterion as stated in the report. "
            "E.g. 'TSR', 'EPS', 'Revenue growth', 'Strategic targets'. "
            "Use exact wording from the source."
        ),
    )
    criterion_type: CriterionType = Field(
        default="OTHER",
        description=(
            "Classify the criterion into one of the standard categories: "
            "EBT = Earnings Before Tax. "
            "EBIT = Earnings Before Interest & Tax. "
            "EBITDA_EBITA = EBITDA or EBITA (operating profit before D&A). "
            "EPS = Earnings Per Share. "
            "NET_INCOME = Net income / net profit. "
            "EVA = Economic Value Added. "
            "CASH_FLOW = Any cash-flow metric (operating, free, etc.). "
            "REVENUE = Revenue, sales, turnover, or top-line growth. "
            "ROCE = Return on Capital Employed. "
            "ROA = Return on Assets. "
            "ROE = Return on Equity. "
            "ROI = Return on Investment / ROIC. "
            "aTSR = Absolute Total Shareholder Return. "
            "rTSR = Relative Total Shareholder Return (vs. peer group / index). "
            "ESG = Any ESG / sustainability / environmental / social metric. "
            "OTHER = Anything not fitting above (strategic targets, customer satisfaction, "
            "employee engagement, individual goals, etc.)."
        ),
    )
    is_exact_metric: Optional[bool] = Field(
        default=None,
        description=(
            "TRUE if this is a specific, measurable metric (EPS, TSR, Revenue, EBIT). "
            "FALSE if it is vague/unspecific (strategic milestones, sustainability)."
        ),
    )
    weight: Optional[float] = Field(
        default=None,
        description=(
            "The criterion's weight as a decimal ratio of the total plan. "
            "E.g. 0.5 means 50% weight, 0.3 means 30%. "
            "Null if weight is not disclosed."
        ),
    )
    ongoing_target_level: Optional[str] = Field(
        default=None,
        description=(
            "The exact target level for this criterion in the ONGOING plan "
            "as stated in the report (e.g. '200M EUR', '15%', 'median of peer group'). "
            "Null if not disclosed."
        ),
    )
    ongoing_min_level: Optional[str] = Field(
        default=None,
        description=(
            "The exact minimum/threshold level for this criterion in the ONGOING plan. "
            "Null if not disclosed."
        ),
    )
    ongoing_max_level: Optional[str] = Field(
        default=None,
        description=(
            "The exact maximum level for this criterion in the ONGOING plan. "
            "Null if not disclosed."
        ),
    )
    paid_target_level: Optional[str] = Field(
        default=None,
        description=(
            "The exact target level for this criterion in the PAID OUT plan. "
            "Null if not disclosed."
        ),
    )
    paid_min_level: Optional[str] = Field(
        default=None,
        description=(
            "The exact minimum/threshold level for this criterion in the PAID OUT plan. "
            "Null if not disclosed."
        ),
    )
    paid_max_level: Optional[str] = Field(
        default=None,
        description=(
            "The exact maximum level for this criterion in the PAID OUT plan. "
            "Null if not disclosed."
        ),
    )
    min_payout_pct: Optional[float] = Field(
        default=None,
        description=(
            "The minimum (threshold) payout multiplier for this criterion as a decimal. "
            "E.g. 0.0 means 0% payout at threshold, 0.25 means 25%. "
            "Null if not disclosed."
        ),
    )
    target_payout_pct: Optional[float] = Field(
        default=None,
        description=(
            "The target payout multiplier for this criterion as a decimal. "
            "E.g. 0.5 means 50% of maximum, 1.0 means 100% of maximum. "
            "Null if not disclosed."
        ),
    )
    max_payout_pct: Optional[float] = Field(
        default=None,
        description=(
            "The maximum payout multiplier for this criterion as a decimal. "
            "E.g. 1.0 means 100% cap, 2.0 means 200% cap (double the target). "
            "Null if not disclosed."
        ),
    )
    achievement_pct: Optional[float] = Field(
        default=None,
        description=(
            "The achievement ratio for this criterion as a decimal. "
            "E.g. 0.92 means 92% achievement, 1.05 means 105%. "
            "Null if not disclosed."
        ),
    )
    achievement_value: Optional[str] = Field(
        default=None,
        description=(
            "The exact achieved value/number for this criterion if disclosed "
            "(e.g. '2.45 EUR', '520M EUR'). Preserves units from the source. "
            "Null if not disclosed."
        ),
    )


# ============================================================================
# Top-level extraction model
# ============================================================================

class RemunerationExtraction(BaseModel):
    """Complete remuneration report extraction with relational tables."""

    report: ReportInfo = Field(
        description="Report-level data (company info, general disclosure fields).",
    )
    plans: list[PlanRow] = Field(
        default_factory=list,
        description=(
            "List of ALL incentive plans (both LTI and STI) found in the report. "
            "For STI: create a SEPARATE plan row for each distinct period (H1, H2, full year) "
            "and for each role-holder if a role change occurred (tag with Ex-CEO, CEO, etc.). "
            "For LTI: one row per distinct program/performance period. "
            "plan_id is globally unique across all types. Use plan_type to distinguish LTI vs STI."
        ),
    )
    criteria: list[CriterionRow] = Field(
        default_factory=list,
        description=(
            "List of ALL performance criteria across all plans. "
            "One row per criterion per plan. Each row's plan_id must match "
            "a plan_id from the plans list. Leave empty if no criteria are disclosed."
        ),
    )
    source_quotes: list[SourceQuote] = Field(
        default_factory=list,
        description="A direct quote from the source for every non-default field extracted.",
    )
    attention_flags: list[AttentionFlag] = Field(
        default_factory=list,
        description="Flag any field where extraction is uncertain or ambiguous.",
    )


# ============================================================================
# System instruction
# ============================================================================

_SYSTEM_INSTRUCTION = f"""{SYSTEM_PREAMBLE}

You are extracting structured data from a remuneration report for benchmarking.
The document is always a remuneration report (palkitsemisraportti / ersättningsrapport /
aflønningsrapport / godtgjørelsesrapport).

OUTPUT STRUCTURE:
A relational model with three tables:
1. report    -- one object with report-level data
2. plans     -- one row per distinct incentive plan (LTI or STI)
3. criteria  -- one row per performance criterion per plan

PLAN_ID RULES:
- Start at 1. Numbering is GLOBAL across both LTI and STI plans.
- Only increment for an entirely separate incentive program.
- All criteria rows must reference a valid plan_id from the plans list.
- Use plan_type to distinguish: "LTI" for long-term, "STI" for short-term/annual bonus.

WHAT COUNTS AS A SEPARATE PLAN:
- Different incentive structures (e.g. a PSU plan AND a stock option plan = 2 LTI plans).
- Different time horizons explicitly labelled as separate programs.
- LTI and STI are always separate plans even if discussed together.
- FOR STI: each distinct PERIOD is a separate plan. If an STI has separate H1 and H2
  periods with their own targets/criteria tables, create SEPARATE plan rows for each period.
  Similarly, if a next-year partial period (e.g. H1 2025) is shown, that is a separate plan.
- ROLE CHANGES (applies ONLY to STI -- CEO, Deputy CEO, etc.):
  If a role change occurred during the year and separate targets/results are reported
  for the outgoing and incoming person for the SAME period, create a SEPARATE STI plan row
  for each. Use plan_name to indicate the role context with a tag:
    "STI H1 2024 (Ex-CEO)"  -- outgoing person's plan
    "STI H1 2024 (CEO)"     -- incoming person's plan
    "STI H2 2024 (CEO)"     -- incoming person continues
  Other tags: "Ex-Deputy CEO", "Interim CEO", "Acting CEO", etc.
  Use "Ex-" prefix for the departing executive, plain role for the continuing/new one.
  If NO role change occurred, do NOT add a role tag -- just the plan name or period.
- FOR LTI: NEVER split by person or participant group. One plan row per distinct LTI
  program + performance period, regardless of how many executives participate.
  If the report shows different share allocations per person within the SAME LTI program
  and period, use the CEO's max_shares value (or the highest disclosed).
  Only create separate LTI plan rows for genuinely separate programs (e.g. a Performance
  Share Plan vs. a Restricted Share Plan) or separate performance periods within the
  same program (e.g. 2022-2024 vs 2024-2026).
  Tranches of a retention plan with different vesting schedules (e.g. 1-year tranche
  and 2-year tranche) ARE separate plan rows because they have distinct periods.

BOOLEAN FIELDS (non-optional):
- financial_development_graph, avg_base_salary_disclosed, avg_variable_salary_disclosed:
  TRUE if clearly present in the report. FALSE if not found. Never null.
- deputy_ceo_remuneration_disclosed: TRUE/FALSE/null (null ONLY when no Deputy CEO exists).

PLAN-LEVEL FIELDS:
- plan_year: the starting year of the plan instance (e.g. 2024 for a 2024-2026 LTI).
- plan_period_specifications: the exact period this plan covers.
  E.g. "H1 2024", "H2 2024", "2024-2026", "pro-rated from April".
  For STI with separate half-year periods, ALWAYS fill this field.
- target_group: CEO, Deputy_CEO, Management, or Key_Employees. Null if not specified
  or if the plan covers multiple groups without singling one out.
- max_pct_of_salary: the maximum opportunity as a DECIMAL RATIO of base salary.
  E.g. 1.5 for 150%, 0.6 for 60%. Null if not disclosed.
- max_shares: the maximum number of shares/instruments. Integer. Null if not disclosed.
- total_achievement_pct_disclosed: TRUE if overall plan achievement % is stated.

CRITERIA EXTRACTION:
- Extract ALL criteria mentioned for each plan.
- One row per distinct criterion per plan.
- is_exact_metric: TRUE for measurable metrics (EPS, TSR, Revenue, EBIT, ROIC).
  FALSE for vague ones (strategic milestones, sustainability, individual targets).
- weight: DECIMAL RATIO of the total plan. E.g. 0.5 for 50%, 0.3 for 30%.
- "Ongoing" = currently active plans not yet completed/vested.
- "Paid out" = plans that completed their performance period and were paid.
- target/min/max levels: the exact value AS STATED in the report, preserving units
  (e.g. "200M EUR", "15%", "median of peer group"). Use str, not a number.
  If the report shows "N/A", "N/A*", "-", "ei sovellettavissa", or any variant meaning
  the value is not available/applicable, output NULL (not the text "N/A").
- achievement_pct: DECIMAL RATIO. E.g. 0.92 for 92%, 1.05 for 105%.
  If not disclosed or marked N/A, output NULL.
- achievement_value: the exact achieved number with units (e.g. "2.45 EUR", "520M EUR").
  If not disclosed or marked N/A, output NULL.

PUBLISH_YEAR:
- The fiscal year the report covers, NOT the publication date.
- E.g. a report published in spring 2025 about FY2024 → publish_year = 2024.
"""


INSTRUCTION = _SYSTEM_INSTRUCTION

__all__ = ["RemunerationExtraction", "ReportInfo", "PlanRow", "CriterionRow", "INSTRUCTION",
           "SCHEMA_VERSION", "SECTION_KEY", "handover_metadata", "gemini_response_schema"]
