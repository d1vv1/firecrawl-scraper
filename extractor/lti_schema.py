"""
European LTI extraction schema, ported from the LTI_data_extractor handover.

Source modules (copied word for word; only imports and the SchemaPiece
registrations were removed, since this repo calls the model itself):
  schemas/_common.py          SourceQuote, AttentionFlag, SYSTEM_PREAMBLE
  schemas/european_lti.py     enums, PlanStructureRow, ParticipationRow,
                              PerformanceCriterionRow, EuropeanLTIExtraction,
                              INSTRUCTION (anonymised)
  schemas/european_lti_named.py  NamedParticipationRow,
                              EuropeanLTINamedExtraction, INSTRUCTION_NAMED
  schemas/gemini_schema.py    gemini_response_schema

Three relational tables linked by plan_id:
  - Plan Structure       (one row per distinct plan / yearly tranche)
  - Participation        (one row per participant group, or named person, per plan)
  - Performance Criteria (one row per metric per plan)

NOTE: the named variant's output holds executives' names. Keep its results
out of git (output/ is ignored).

tests/test_lti_schema.py checks this file against the handover originals.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

# Schema versions as in the handover config.py; written into _extraction_meta.
SCHEMA_VERSION_ANONYMISED = "eu_v1.2"
SCHEMA_VERSION_NAMED = "eu_named_v1.1"


# ============================================================================
# Shared pieces (handover schemas/_common.py)
# ============================================================================

class SourceQuote(BaseModel):
    """A source quote supporting an extracted field value."""
    field: str = Field(
        description="The exact field name this quote supports.",
    )
    quote: str = Field(
        description="Direct quote from the source document that justifies the value. "
                    "Must be long enough to verify the extraction.",
    )
    reasoning: str = Field(
        description="Brief explanation of HOW the extracted value was derived from the quote. "
                    "Especially important when the value is not a direct copy of text "
                    "(e.g. date inferred from a year range, boolean inferred from context, "
                    "category mapped from a description).",
    )


class AttentionFlag(BaseModel):
    """Flags a field that needs human review due to ambiguity."""
    field: str = Field(
        description="The exact field name that needs human review.",
    )
    reason: str = Field(
        description="Brief explanation of why this field is ambiguous or uncertain.",
    )


SYSTEM_PREAMBLE = (
    "You are an expert financial data analyst. Extract structured data from the "
    "provided document. Only use information explicitly stated in the source. "
    "If data for a field cannot be found, leave it as null or the default value. "
    "Never fabricate or infer data that is not present. "
    "Dates must be in M/D/YYYY format (no leading zeros, e.g. 1/1/2025, 12/31/2027). "
    "Integers must not use thousand separators. "
    "Percentages in text (string) fields must include the % symbol. "
    "Numeric fields that represent percentages must be plain numbers in percent "
    "form without the % symbol (e.g. 30 for 30%, never 0.3). "
    "Translate values to formal English. "
    "For source_quotes, provide a direct quote for every non-default field. "
    "For attention_flags, flag any field where the extraction is uncertain or ambiguous."
)


# ============================================================================
# Literal enums -- Gemini CANNOT output values outside these
# ============================================================================

EuroPlanType = Literal[
    "ESOP",
    "Call option",
    "PSU",
    "RSU",
    "PSU & RSU",
    "Hurdle Shares",
    "Cash-based",
    "Convertibles",
    "ESSP & ESPP",
    "No LTIP",
]

SettlementType = Literal["Shares", "Cash", "Mixed"]

InvestmentRequirement = Literal["TRUE", "FALSE", "Optional"]

AllocationUnit = Literal[
    "percent of base salary",
    "number of instruments",
    "monetary value",
]

# Investment uses lowercase values, grant types capitalized -- exactly as in
# the template dropdowns.
InvestmentType = Literal["fixed", "up to", "range", "discretionary"]

GrantAllocationType = Literal["Fixed", "Up to", "Range", "Discretionary"]

ShareReallocation = Literal["Yes", "No", "From previous LTIPS"]

PayoutScheme = Literal["Cliff", "Pro Rata", "Mixed", "Staggered"]

Modifier = Literal["Underpin", "Multiplier"]

TargetType = Literal["Absolute", "Relative", "Discretionary"]

PerformanceCurve = Literal[
    "Linear",
    "Binary",
    "Stepped",
    "Curved (Accelerated/De-accelerated)",
]

MeasurementScheme = Literal[
    "First year only",
    "Annual targets",
    "Full plan target",
    "One year only",
    "Best of Annual/Cumulative",
]

TSRType = Literal["VWAP", "Fixed"]

UndisclosedParticipants = Literal["TRUE", "FALSE", "Unknown"]

# Standardised metric categories (spec 20260831, Performance Criteria row 51).
MetricType = Literal[
    "EBIT(DA)", "EPS", "Cash flow", "Revenue", "Return",
    "aTSR", "rTSR", "ESG", "Other",
]


# ============================================================================
# Sub-models (rows in relational tables)
# ============================================================================

class PlanStructureRow(BaseModel):
    """One row per distinct incentive plan (or yearly tranche) in the report."""

    company: str = Field(
        default="",
        description="The official commercial or legal name of the company.",
    )
    plan_id: int = Field(
        description=(
            "Unique identifier for the plan (1, 2, ...). ONLY increment this "
            "number for an entirely separate incentive plan (e.g. an Option "
            "program vs a Share program) OR a separate yearly tranche with its "
            "own launch year / performance period (e.g. 'LTIP 2024' vs "
            "'LTIP 2025'). Do NOT increment for different participant groups "
            "or metrics within the same plan. Only include plans whose "
            "participants include operational executives or employees -- "
            "non-executive board members' plans must NOT be included."
        ),
    )
    plan_name: str = Field(
        default="",
        description=(
            "The official name of the plan exactly as stated in the report. "
            "Include any performance period specification in the name "
            "(e.g. 'LTIP 2026-2028') if stated."
        ),
    )
    plan_type: Optional[EuroPlanType] = Field(
        default=None,
        description=(
            "The instrument used in the LTIP. "
            "ESOP = a contractual right granted free of charge (no upfront premium) "
            "to purchase shares at a fixed strike price. "
            "Call option = a right to purchase existing shares (treasury stock or via "
            "equity swap) at a fixed strike price; no new shares, no dilution. "
            "PSU = a right to receive shares where vesting is strictly contingent on "
            "specific performance targets (EPS, TSR, ESG, ...) over a measurement period. "
            "RSU = a right to receive shares for free after a period, contingent solely "
            "on continued employment (time-based vesting, no performance targets). "
            "PSU & RSU = a combined share program with BOTH guaranteed time-based "
            "shares (RSUs) AND performance-based shares (PSUs) in the exact same plan; "
            "performance criteria apply only to the PSU portion. "
            "Hurdle Shares = a special share class (often C-shares) participating only "
            "in value growth above a specific price threshold, typically converting to "
            "ordinary shares when the hurdle is reached. "
            "Cash-based = a long-term incentive paid in cash (retention or performance "
            "bonus, or share price appreciation via Phantom Stock / SARs). "
            "Convertibles = a hybrid instrument (bond or preferred stock) convertible "
            "into a predetermined number of common shares. "
            "ESSP & ESPP = a broad-based employee share purchase/savings program, often "
            "via payroll deductions, with matching shares or a discounted price. "
            "No LTIP = the company has no long-term incentive plan; no LTIP mentioned "
            "in the documentation."
        ),
    )
    fiscal_year: Optional[int] = Field(
        default=None,
        description=(
            "The year the plan will launch / has launched. Always 4 digits "
            "(e.g. 2025). For running tranches described in the report, use "
            "each tranche's own launch year."
        ),
    )
    settlement_type: Optional[SettlementType] = Field(
        default=None,
        description=(
            "Whether the plan is settled in shares or cash (distinguishes "
            "synthetic plans). Shares = equity settlement, participant receives "
            "actual shares. Cash = synthetic settlement, participant receives a "
            "cash amount equal to the share value. Mixed = part shares, part "
            "cash (often to cover taxes)."
        ),
    )
    max_instruments_total: Optional[int] = Field(
        default=None,
        description=(
            "The absolute maximum total number of shares/instruments for the "
            "entire program, including any extra shares issued to cover social "
            "security contributions or hedging costs. Enter the absolute highest "
            "number mentioned. Often found in table format in the financial "
            "statement notes (share-based payments note)."
        ),
    )
    participant_count_total: Optional[int] = Field(
        default=None,
        description="The maximum number of participants in the LTIP.",
    )
    undisclosed_participants: Optional[UndisclosedParticipants] = Field(
        default=None,
        description=(
            "Indicates whether the plan covers participants or instruments beyond "
            "those itemized in the report. Compare the sum of "
            "instruments_itemized_total across this plan's participation rows "
            "against max_instruments_total, and the sum of group_size against "
            "participant_count_total. Choose only between: "
            "TRUE (the plan covers participants or instruments the report does not "
            "itemize -- e.g. max_instruments_total is 10,000 but the itemized "
            "participants hold only 3,000, or the text refers to a wider group such "
            "as 'other key employees' without detailing them), "
            "FALSE (the itemized participants account for the entire plan -- the "
            "itemized amounts add up to max_instruments_total, or the report "
            "explicitly states the listed participants are the only ones), "
            "Unknown (max_instruments_total is not disclosed, the grants are "
            "expressed in units that cannot be compared to it, or the two cannot be "
            "reconciled). "
            "Rule: do not guess. When the plan total is missing or the grants are not "
            "expressed in instruments, use Unknown rather than TRUE or FALSE."
        ),
    )
    plan_currency: Optional[str] = Field(
        default=None,
        description=(
            "ISO 4217 currency code for all monetary values on this plan row -- "
            "strike_price and fair_value in particular (e.g. EUR, GBP, SEK, NOK, "
            "DKK, CHF, PLN, TRY). Use the currency used in the source document. "
            "Leave null when the plan row carries no monetary value."
        ),
    )
    strike_price: Optional[float] = Field(
        default=None,
        description=(
            "The price per share a participant must pay to exercise an "
            "instrument (options) or convert a security into common shares. "
            "ONLY populate for option-style plans. For plans where shares are "
            "delivered completely for free without a purchase price (pure "
            "RSU/PSU), leave null. Extract the absolute numeric value from the "
            "conversion/strike/subscription price formula."
        ),
    )
    strike_price_description: Optional[str] = Field(
        default=None,
        description=(
            "The full verbatim context of how the purchase price is calculated, "
            "including volume-weighted trading day windows, index links, or "
            "Black & Scholes evaluation parameters. Example: '120% of the "
            "volume-weighted average of the price paid for the Company's B "
            "shares on Nasdaq Stockholm during the period from 28 August 2025 "
            "to 10 September 2025'."
        ),
    )
    exercise_window_start: Optional[str] = Field(
        default=None,
        description=(
            "Start date of the exercise window. Exercise only applies to "
            "option-style plans where the participant actively pays a strike "
            "price to buy/subscribe shares -- do not confuse with vesting. Only "
            "populate for option-style plan types. If the date is missing, "
            "leave null so the timeframe is captured in exercise_period."
        ),
    )
    exercise_window_end: Optional[str] = Field(
        default=None,
        description=(
            "End date of the exercise window when the options expire. Same "
            "instrument rules as exercise_window_start. If this date, the start "
            "date, or both are missing from the text, populate exercise_period "
            "instead and leave null here."
        ),
    )
    fair_value: Optional[float] = Field(
        default=None,
        description=(
            "The estimated fair market value PER SHARE or PER INSTRUMENT at the "
            "time of grant (or valuation), determined using an appropriate "
            "valuation model (e.g. Black-Scholes or Monte Carlo) or the "
            "underlying stock's market price. Populate for all equity-based plan "
            "types where a fair value is explicitly stated or calculated in the "
            "source document. "
            "EXTRACTION RULE: locate the section -- typically the share-based "
            "payments note in the financial statements -- defining the accounting "
            "value, grant-date fair value, or share market price used for "
            "allocation, and extract the absolute numeric value. "
            "IMPORTANT: this is a per-instrument value. When the report gives "
            "only an aggregate (e.g. 'total fair value of the PSUs was EUR 952 "
            "thousand'), divide by the number of instruments ONLY if that count "
            "is stated for the same grant; otherwise leave this null rather than "
            "recording the aggregate. Record the currency in plan_currency."
        ),
    )
    exercise_period: Optional[str] = Field(
        default=None,
        description=(
            "The period when instruments can be exercised or converted. "
            "1. If BOTH exercise_window_start AND exercise_window_end hold "
            "exact dates, this field MUST be null. If either is missing, "
            "populate this field. 2. Only populate if plan_type is ESOP, Call "
            "option, Convertibles, or Hurdle Shares. 3. Examples: '2 years', "
            "'30 trading days', '2 weeks following the Q2 report'."
        ),
    )


class ParticipationRow(BaseModel):
    """One row per participant group per plan."""

    plan_id: int = Field(
        description=(
            "Foreign key -- must exactly match a plan_id from the plans table. "
            "If a plan has 5 participant groups, output 5 rows, ALL with the "
            "exact same plan_id."
        ),
    )
    participant_group: Optional[str] = Field(
        default=None,
        description=(
            "The name of the participant group as described in the report "
            "(e.g. 'Executive Management', 'Senior managers', 'Other employees'). "
            "1. Extract ALL participant groups disclosed for the plan -- one row per "
            "distinct group. "
            "2. ANONYMITY RULE: a row must never represent fewer than 3 individuals. "
            "Roles held by a single person (CEO, CFO, 'Executive Director') must NOT "
            "get their own row -- fold them into the smallest disclosed group that "
            "reaches at least 3 individuals (e.g. 'Executive Management'), adding "
            "their amounts into that group's figures so no disclosed amount is lost. "
            "3. If no disclosed group in the plan reaches 3 individuals, output a "
            "SINGLE row with participant_group 'All participants' carrying the plan's "
            "aggregate figures. "
            "4. Never use a personal name, initials, or any other single-person "
            "identifier as the group name."
        ),
    )
    group_size: Optional[int] = Field(
        default=None,
        description=(
            "Number of individuals in the participant category -- never fewer than 3 "
            "(see participant_group). When the report itemizes participants "
            "individually, count those individuals into the group they belong to and "
            "set group_size to that count; do NOT create one row per person. Personal "
            "names must never be written into this table."
        ),
    )
    currency: Optional[str] = Field(
        default=None,
        description=(
            "ISO 4217 currency code for all monetary values in this row "
            "(e.g. EUR, GBP, SEK, NOK, DKK, CHF, PLN, TRY). Use the currency "
            "used in the source document."
        ),
    )
    instruments_itemized_total: Optional[int] = Field(
        default=None,
        description=(
            "The total number of shares/instruments the report itemizes for this "
            "participant group under this plan -- the sum of the amounts disclosed for "
            "the individuals making up the group, including any single-person roles "
            "merged into it. "
            "1. Populate only from amounts the report actually states. When "
            "participants are itemized individually (e.g. a table listing each "
            "executive's option count), add those amounts together for the group this "
            "row represents. "
            "2. This is a count of instruments. Leave empty when the grant is "
            "disclosed only as a percent of base salary or a monetary value, or when "
            "no amount is disclosed. "
            "3. Do not derive it by splitting max_instruments_total across groups, and "
            "never put the plan-wide total here -- it is only what is itemized for "
            "THIS group. "
            "4. Never write personal names into this or any other field of this table."
        ),
    )
    investment_requirement: Optional[InvestmentRequirement] = Field(
        default=None,
        description=(
            "Is a personal investment in shares required? TRUE = the investment "
            "is mandatory. FALSE = no investment is required/allowed or no "
            "investment is mentioned. Optional = there is an option to invest "
            "but it is not mandatory."
        ),
    )
    investment_unit: Optional[AllocationUnit] = Field(
        default=None,
        description="Unit the personal investment is expressed in.",
    )
    investment_type: Optional[InvestmentType] = Field(
        default=None,
        description=(
            "How the investment value is determined. fixed = a specific, "
            "non-negotiable amount/number of instruments, no variability. "
            "up to = a predefined maximum cap with no explicit minimum. "
            "range = a predefined interval with both minimum and maximum. "
            "discretionary = decided case-by-case by the Board or Remuneration "
            "Committee, not predetermined by a formula."
        ),
    )
    investment_minimum: Optional[float] = Field(
        default=None,
        description=(
            "Minimum required personal investment for this group. Rules: if "
            "investment_type is fixed, put that exact fixed amount here; if "
            "range, put the lower limit; if up to or discretionary, leave null."
        ),
    )
    investment_maximum: Optional[float] = Field(
        default=None,
        description=(
            "Maximum personal investment for this group. Rules: if "
            "investment_type is up to, put that exact cap here; if range, put "
            "the upper limit; if fixed or discretionary, leave null."
        ),
    )
    share_reallocation: Optional[ShareReallocation] = Field(
        default=None,
        description=(
            "Can participants use shares already held or from previous plans to "
            "fulfill the investment requirement? Yes = existing shareholding may "
            "be allocated as the investment. No = new shares must be purchased "
            "(also when nothing about existing shares is mentioned). From "
            "previous LTIPS = only shares from previous LTIPs may be allocated."
        ),
    )
    performance_unit: Optional[AllocationUnit] = Field(
        default=None,
        description=(
            "Unit used to express the performance-based grant. CRITICAL: MUST "
            "be populated for all plans with performance conditions (e.g. "
            "PSUs). For a pure RSU plan with no performance conditions, leave "
            "null."
        ),
    )
    performance_type: Optional[GrantAllocationType] = Field(
        default=None,
        description=(
            "How the performance grant value is determined. Fixed = specific "
            "non-negotiable amount. Up to = predefined maximum cap, no explicit "
            "minimum. Range = interval with minimum and maximum. Discretionary "
            "= decided case-by-case by Board/Remuneration Committee. If "
            "performance_unit is null, leave null."
        ),
    )
    performance_minimum: Optional[float] = Field(
        default=None,
        description=(
            "Minimum performance grant level. Populate if performance_type is "
            "Fixed or Range; else leave null."
        ),
    )
    performance_maximum: Optional[float] = Field(
        default=None,
        description=(
            "Maximum potential performance grant level. Populate if "
            "performance_type is Up to or Range; else leave null."
        ),
    )
    guaranteed_unit: Optional[AllocationUnit] = Field(
        default=None,
        description=(
            "Unit used to express the guaranteed retention-based grant. "
            "CRITICAL: MUST be populated for retention-based plans (e.g. RSU or "
            "retention cash bonuses)."
        ),
    )
    guaranteed_type: Optional[GrantAllocationType] = Field(
        default=None,
        description=(
            "How the guaranteed retention grant value is determined. Fixed / "
            "Up to / Range / Discretionary -- same definitions as "
            "performance_type. If guaranteed_unit is null, leave null."
        ),
    )
    guaranteed_minimum: Optional[float] = Field(
        default=None,
        description=(
            "Minimum guaranteed retention grant level. Populate if "
            "guaranteed_type is Fixed or Range; else leave null."
        ),
    )
    guaranteed_maximum: Optional[float] = Field(
        default=None,
        description=(
            "Maximum guaranteed retention grant level. Populate if "
            "guaranteed_type is Up to or Range; else leave null."
        ),
    )
    payout_cap: Optional[str] = Field(
        default=None,
        description=(
            "The financial cap, value ceiling, or profit limitation placed on "
            "the ultimate payout or settlement of the instruments. Include "
            "context indicating the scope of the cap: the entire plan (e.g. "
            "'Plan-wide: total pool cannot exceed MSEK 541'), the participant "
            "group (e.g. 'Group: max 4x base salary for Management'), or the "
            "individual (e.g. 'Individual: value per share unit limited to SEK "
            "237'). A collective plan-wide cap is repeated across all "
            "participant rows for that plan. Do NOT confuse with the maximum "
            "number of instruments. If no explicit value cap is mentioned, "
            "leave null."
        ),
    )
    vesting_period_start: Optional[str] = Field(
        default=None,
        description=(
            "Calendar date when the vesting period begins. Vesting = the phase "
            "where a participant must stay employed or hit targets to earn the "
            "right to the grant."
        ),
    )
    vesting_period_end: Optional[str] = Field(
        default=None,
        description=(
            "Calendar date when the vesting period concludes and the grant is "
            "locked in. Do not confuse with deferral (delay in delivery after "
            "vesting) or holding (selling ban after delivery). If this date, "
            "the start date, or both are missing, populate vesting_period "
            "instead and leave null here."
        ),
    )
    vesting_period: Optional[str] = Field(
        default=None,
        description=(
            "Total length of time required to vest (e.g. '3 years', '36 "
            "months', '1/3 annually over 3 years'). MUST be null if both "
            "vesting_period_start and vesting_period_end were found; if either "
            "date is missing, extract this relative timeframe."
        ),
    )
    deferral_period: Optional[float] = Field(
        default=None,
        description=(
            "Number of years share delivery is delayed AFTER the vesting period "
            "has ended. Deferral = shares are already earned (vested) but not "
            "yet transferred to the participant (e.g. 'earned after year 3 but "
            "delivered in installments over years 4 and 5'). If shares are "
            "delivered immediately upon vesting, leave null."
        ),
    )
    payout_scheme: Optional[PayoutScheme] = Field(
        default=None,
        description=(
            "How rewards are paid out during the deferral period. Cliff = 100% "
            "in one single installment. Pro Rata = equal installments over a "
            "set period. Mixed = a large initial chunk followed by equal "
            "installments. Staggered = a custom schedule with varying "
            "percentages."
        ),
    )
    shareholding_requirement: Optional[str] = Field(
        default=None,
        description=(
            "Ongoing requirement/policy for the participant to build and "
            "maintain company share ownership -- a career-long obligation, often "
            "a percent of salary or fixed value (e.g. 'CEO must hold shares "
            "equivalent to 200% of base salary'). Keywords: shareholding "
            "requirement, stock ownership guidelines, mandatory ownership "
            "level. Do NOT confuse with the plan-specific holding period "
            "lock-up. If no ongoing ownership requirement is mentioned for "
            "this group, leave null."
        ),
    )
    holding_requirement: Optional[str] = Field(
        default=None,
        description=(
            "The specific rule, percentage, or mechanism dictating how much of "
            "THIS plan's payout (vested shares or cash bonus) must be retained "
            "or reinvested. Keywords: lock-up rule, reinvestment obligation, "
            "'retain 50% of net shares', 'acquire shares for the net cash "
            "amount'. Distinct from vesting (earning), deferral (delivery "
            "delay), and holding_period (the ban's duration) -- this captures "
            "the exact condition or rule of the ban/reinvestment."
        ),
    )
    holding_period_start: Optional[str] = Field(
        default=None,
        description=(
            "Calendar date when the mandatory post-delivery lock-up begins. "
            "Holding = participant legally owns the shares but is banned from "
            "selling them (if they leave the company, they keep the shares but "
            "the ban remains). If missing, leave null."
        ),
    )
    holding_period_end: Optional[str] = Field(
        default=None,
        description=(
            "Calendar date when the mandatory holding/lock-up restriction "
            "expires. If this date, the start date, or both are missing, "
            "populate holding_period instead and leave null here."
        ),
    )
    holding_period: Optional[str] = Field(
        default=None,
        description=(
            "Relative duration of the mandatory post-vesting lock-up (e.g. '2 "
            "years', 'until shareholding requirement is met'). MUST be null if "
            "both holding_period_start and holding_period_end were found; if "
            "either date is missing, extract this relative timeframe."
        ),
    )


class PerformanceCriterionRow(BaseModel):
    """One row per performance metric per plan."""

    plan_id: int = Field(
        description=(
            "Foreign key -- must exactly match a plan_id from the plans table. "
            "If a plan has 3 metrics (e.g. TSR, EPS, CO2), output 3 rows, ALL "
            "with the exact same plan_id."
        ),
    )
    participant_group: Optional[str] = Field(
        default=None,
        description=(
            "Hierarchical logic rule: if the plan's metrics apply uniformly to "
            "everyone in the plan, write exactly 'All Participants'. Do NOT "
            "duplicate metric rows per participant group when the criteria are "
            "mathematically and structurally identical. Only use a specific "
            "subset name (e.g. 'CEO', 'Executive Management Team') when the "
            "text explicitly states a metric or weight applies exclusively to "
            "that cohort -- then create separate rows per distinct scope."
        ),
    )
    metric_name: str = Field(
        description=(
            "The full, original description of the explicit, measurable "
            "performance metric from the source. CRITICAL 1: do NOT extract "
            "general corporate goals, rationale, or statements like 'meeting "
            "company targets' -- a valid metric is a specific hurdle (EPS, TSR, "
            "ESG, ...) required for vesting or exercise; if no explicit targets "
            "exist (standard for RSU plans), do not create a row. CRITICAL 2: "
            "if a high-level category has multiple weighted sub-metrics, create "
            "a separate row per sub-metric; preserve original wording, using "
            "[...] to omit irrelevant parts."
        ),
    )
    metric_type: Optional[MetricType] = Field(
        default=None,
        description=(
            "Classify the criterion in metric_name into ONE standardised "
            "category. Choose between: "
            "EBIT(DA) (operating profit measures -- EBIT, EBITA, EBITDA, "
            "operating margin), "
            "EPS (earnings per share), "
            "Cash flow (free cash flow, operating cash flow, cash conversion), "
            "Revenue (sales, turnover, net revenue, organic growth), "
            "Return (return-on-capital measures such as ROCE, ROI, ROIC, ROE, "
            "ROA, RONA), "
            "aTSR (absolute total shareholder return, or share-price growth "
            "measured against the company itself), "
            "rTSR (total shareholder return measured RELATIVE to a peer group "
            "or index), "
            "ESG (environmental, social or governance targets -- emissions, "
            "safety, diversity, employee engagement, customer satisfaction), "
            "Other (anything that fits none of the above, e.g. strategic "
            "milestones, R&D pipeline, integration targets). "
            "Rules: 1. Classify from the substance of the metric, not its "
            "wording. 2. TSR always goes to aTSR or rTSR, never Other -- if the "
            "report compares TSR to a peer group or index it is rTSR. "
            "3. Pick the single best fit; never invent a category."
        ),
    )
    modifier: Optional[Modifier] = Field(
        default=None,
        description=(
            "Whether the metric is a structural adjustment to the plan payout "
            "rather than a standard standalone metric. Underpin = a strict, "
            "explicit threshold condition (e.g. 'EBITDA must be positive') "
            "required for ANY payout. Multiplier = scales/multiplies the final "
            "calculated payout (e.g. '2x multiplier', ESG scaling +-20%). "
            "Leave null for a standard metric with no modifying effect."
        ),
    )
    weight: Optional[float] = Field(
        default=None,
        description=(
            "The metric's share of the plan payout as a DECIMAL RATIO of the "
            "total plan: 0.5 means 50%, 0.3 means 30%, 0.0833 means 8.33%. "
            "Never enter percent form (50) here. Modifier rule: for an Underpin "
            "or Multiplier, the weight is how much of the total payout it "
            "affects (an underpin that can zero the whole program = 1.0; one "
            "affecting only a tranche = that portion). Standard rule: when a "
            "main metric is split into sub-metrics, calculate each sub-metric's "
            "true weight of the total plan."
        ),
    )
    target_type: Optional[TargetType] = Field(
        default=None,
        description=(
            "How the metric is evaluated. Absolute = internal corporate goals "
            "independent of external market performance (EPS growth, EBITDA "
            "margin, ESG milestones, revenue targets). Relative = "
            "peer-comparative or index-tracking benchmarks (e.g. relative TSR "
            "vs a peer group or STOXX index). Discretionary = subjective "
            "evaluation by the Board or Remuneration Committee."
        ),
    )
    threshold: Optional[str] = Field(
        default=None,
        description=(
            "The minimum floor / entry barrier of performance required for any "
            "payout or vesting to begin. Capture the full descriptive text with "
            "enough context to understand how the threshold is measured (e.g. "
            "'An average annual EPS growth (CAGR) of 5% over the three-year "
            "measurement period compared to the 2025 base year'), not just a "
            "raw number. For binary/underpin metrics, extract the full "
            "description of the single pass/fail hurdle."
        ),
    )
    payout_at_threshold: Optional[str] = Field(
        default=None,
        description=(
            "The payout/vesting level achieved immediately upon reaching the "
            "threshold floor. STRICTLY prioritize a clean percentage alone "
            "(e.g. '25%', '0%', '100%') with no extra words; only add brief "
            "context if a single percentage would be ambiguous. Should be "
            "'100%' if performance_curve is Binary."
        ),
    )
    maximum: Optional[str] = Field(
        default=None,
        description=(
            "The maximum stretch target / performance ceiling where the "
            "payout for this metric caps out. Capture the complete descriptive "
            "text (e.g. '15% or higher average annual EPS growth (CAGR) over "
            "the measurement period'). If the plan has no upper cap, capture "
            "the language indicating this. If omitted from the text, leave "
            "null. Leave null if performance_curve is Binary."
        ),
    )
    performance_curve: Optional[PerformanceCurve] = Field(
        default=None,
        description=(
            "Mathematical structure of the payout between performance levels. "
            "Linear = continuous straight-line interpolation between threshold "
            "and maximum. Binary = all-or-nothing hurdle (0% below threshold, "
            "jumps to a fixed percentage once met). Stepped = distinct blocks "
            "with no interpolation between levels. Curved "
            "(Accelerated/De-accelerated) = variable non-linear progression."
        ),
    )
    performance_period_start: Optional[str] = Field(
        default=None,
        description=(
            "Calendar date marking the beginning of the timeframe over which "
            "targets are measured (the measurement cycle for metrics such as "
            "EPS growth or relative TSR)."
        ),
    )
    performance_period_end: Optional[str] = Field(
        default=None,
        description=(
            "Calendar date marking the end of the performance measurement "
            "period. If this date, the start date, or both are missing, "
            "populate performance_period instead and leave null here."
        ),
    )
    performance_period: Optional[str] = Field(
        default=None,
        description=(
            "Relative duration over which targets are measured. MUST be null "
            "if both performance_period_start and performance_period_end hold "
            "exact dates; populate when either is missing. Examples: '3 "
            "financial years', '24 months', 'measured quarterly over 3 years'."
        ),
    )
    measurement_scheme: Optional[MeasurementScheme] = Field(
        default=None,
        description=(
            "Whether performance is measured cumulatively or via annual "
            "targets. First year only = solely on first-year results. Annual "
            "targets = independent targets per individual year. Full plan "
            "target = single cumulative goal over the entire period. One year "
            "only = one specific predefined year of the plan. Best of "
            "Annual/Cumulative = hybrid, highest of annual vs cumulative "
            "payout is selected."
        ),
    )
    tsr_start_type: Optional[TSRType] = Field(
        default=None,
        description=(
            "How the start value for TSR performance is set. VWAP = an average "
            "over a certain period. Fixed = a set level expressed in the "
            "publication or a set date. Only for TSR metrics."
        ),
    )
    tsr_start_first_date: Optional[str] = Field(
        default=None,
        description=(
            "Only when tsr_start_type is VWAP: the date when measuring the "
            "average for the TSR start value begins."
        ),
    )
    tsr_start_last_date: Optional[str] = Field(
        default=None,
        description=(
            "Only when tsr_start_type is VWAP: the date when measuring the "
            "average for the TSR start value ends."
        ),
    )
    tsr_start_period: Optional[str] = Field(
        default=None,
        description=(
            "Only when tsr_start_type is VWAP: the averaging period when no "
            "exact dates are disclosed (rough estimate is OK, e.g. '30 days "
            "after AGM', '20 days after Q4 report')."
        ),
    )
    tsr_end_type: Optional[TSRType] = Field(
        default=None,
        description=(
            "How the end value for TSR performance is set. VWAP = an average "
            "over a certain period. Fixed = a set level expressed in the "
            "publication or a set date. Only for TSR metrics."
        ),
    )
    tsr_end_first_date: Optional[str] = Field(
        default=None,
        description=(
            "Only when tsr_end_type is VWAP: the date when measuring the "
            "average for the TSR end value begins."
        ),
    )
    tsr_end_last_date: Optional[str] = Field(
        default=None,
        description=(
            "Only when tsr_end_type is VWAP: the date when measuring the "
            "average for the TSR end value ends."
        ),
    )
    tsr_end_period: Optional[str] = Field(
        default=None,
        description=(
            "Only when tsr_end_type is VWAP: the averaging period when no "
            "exact dates are disclosed (rough estimate is OK, e.g. '30 days "
            "after AGM', '20 days after Q4 report')."
        ),
    )
    relative_tsr_peer_group: Optional[str] = Field(
        default=None,
        description="List of peer companies used for relative TSR.",
    )
    relative_tsr_index: Optional[str] = Field(
        default=None,
        description="Benchmark index used for relative TSR.",
    )


# ============================================================================
# Top-level extraction model
# ============================================================================

class EuropeanLTIExtraction(BaseModel):
    """Complete European LTI extraction: three relational tables linked by plan_id."""

    plans: list[PlanStructureRow] = Field(
        default_factory=list,
        description=(
            "List of distinct incentive plans / yearly tranches. One entry per "
            "plan. Only include plans covering operational executives or "
            "employees (never non-executive board plans)."
        ),
    )
    participation: list[ParticipationRow] = Field(
        default_factory=list,
        description=(
            "List of participant group rows. One entry per group per plan. "
            "Each row's plan_id must match a plan in the plans list."
        ),
    )
    performance_criteria: list[PerformanceCriterionRow] = Field(
        default_factory=list,
        description=(
            "List of performance metric rows. One entry per metric per plan. "
            "Each row's plan_id must match a plan in the plans list. If a plan "
            "has no performance criteria (e.g. pure RSU), add no rows for it."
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

_INSTRUCTION = f"""{SYSTEM_PREAMBLE}

You are extracting structured LTI (Long-Term Incentive) plan data from a
European company's ANNUAL REPORT.

DOCUMENT SCOPE:
The input contains the LTI-relevant sections of an annual report, selected by
a pre-processing step (page markers '--- Page N ---' show the original page
numbers). Typical relevant material: the remuneration report / directors'
remuneration section (narrative plan terms), the share-based payments note in
the financial statements (IFRS 2 -- instrument counts, grant tables, fair
values), and corporate governance sections. The document may be in any
European language -- always output values in formal English.

Extract ONLY long-term incentive plan data. Ignore board fees, short-term
bonuses (STI/annual bonus), pensions, benefits, and general corporate content.
Exclude plans that only cover non-executive board members.

OUTPUT STRUCTURE:
Three relational tables linked by plan_id:
1. plans                -- one row per distinct incentive plan / yearly tranche
2. participation        -- one row per participant group per plan
3. performance_criteria -- one row per performance metric per plan

PLAN_ID AND TRANCHE RULES:
- Start at 1. Increment for (a) an ENTIRELY SEPARATE incentive program (e.g.
  an option program AND a share program), and (b) each YEARLY TRANCHE of a
  recurring program that has its own launch year / performance period (e.g.
  'LTIP 2023', 'LTIP 2024', 'LTIP 2025' are three plan rows with fiscal_year
  2023/2024/2025). Extract ALL executive/employee LTI plans disclosed in the
  report, including still-running tranches launched in earlier years.
- A combined program with both guaranteed RSUs and performance-based PSUs in
  the SAME plan is ONE plan with plan_type 'PSU & RSU'; its performance
  criteria apply only to the PSU portion.
- Do NOT create separate plan_ids for different participant groups or metrics.
- All participation and performance_criteria rows must reference a valid plan_id.
- Always fill company and plan_name for every plan; use the exact official
  plan/program name from the source, including the performance period when
  stated (e.g. 'LTIP 2026-2028').
- If the report clearly shows the company has NO long-term incentive plan at
  all, output one plan row with plan_type 'No LTIP' and leave the other tables
  empty.

CROSS-REFERENCING THE FINANCIAL STATEMENTS:
Narrative remuneration sections rarely state total instrument counts. Check
the share-based payments note (IFRS 2) tables for max_instruments_total,
grant sizes, strike prices and participant counts, and combine them with the
narrative terms of the same plan (match by plan name and year).

DATES vs RELATIVE PERIODS:
Several timeframes have exact-date fields plus a relative-period fallback
(exercise_window_start/end vs exercise_period; vesting_period_start/end vs
vesting_period; performance_period_start/end vs performance_period;
holding_period_start/end vs holding_period). Rule: when BOTH exact dates are
found, leave the relative field null. When either date is missing, leave the
missing date(s) null and populate the relative field instead (e.g. '3 years',
'30 trading days', '2 weeks following the Q2 report').

PARTICIPANT ANONYMITY (STRICT -- applies to all three tables):
- The plans, participation and performance_criteria tables must NEVER contain a
  personal name, initials, or any other identifier of an individual, and must
  never contain a category that is held by a single person.
- ANONYMITY FLOOR: no participation row may represent fewer than 3 individuals.
  Single-person roles (CEO, CFO, COO, 'Executive Director', 'Managing Director')
  must NOT get their own row. Fold such a role into the smallest disclosed group
  that reaches at least 3 individuals (e.g. 'Executive Management'), adding its
  amounts into that group's figures so no disclosed amount is lost. Widen the
  min/max grant fields to span the merged members.
- FALLBACK: if no disclosed group in the plan reaches 3 individuals, output a
  SINGLE participation row with participant_group 'All participants' holding the
  plan's aggregate figures.
- When the report itemizes participants individually (a remuneration table with
  one line per executive), aggregate those individuals into their group: set
  group_size to the number of individuals counted, and sum their disclosed
  instrument amounts into instruments_itemized_total for that group.
- source_quotes and attention_flags are the audit trail and MAY quote the report
  verbatim, including personal names. The restriction above applies only to the
  three data tables.

PLAN-LEVEL VALUES:
- fair_value is PER INSTRUMENT. The share-based payments note usually states
  it directly ("grant date fair value per share/option"). If only an aggregate
  is given, divide by the instrument count for that same grant when that count
  is stated; otherwise leave fair_value null rather than storing an aggregate.
- plan_currency is the currency of strike_price and fair_value. Populate it
  whenever either of those is populated.

PERFORMANCE CRITERIA CLASSIFICATION:
- metric_type maps the free-text metric_name onto one standard category so
  criteria are comparable across companies. TSR metrics always resolve to
  aTSR or rTSR -- rTSR whenever performance is measured against a peer group
  or index -- and never to Other.

PARTICIPATION EXTRACTION:
- Extract ALL participant groups disclosed for the plan, subject to the
  anonymity rules above. One row per group per plan.
- Do NOT create participation rows for non-executive board members / outside
  directors, even when they take part in a plan alongside executives.
- instruments_itemized_total: only what the report actually itemizes for THIS
  group. Never split max_instruments_total across groups to fill it, and leave
  it null when grants are stated only as a percent of salary or a cash value.
- undisclosed_participants (plans table): compare the itemized instrument
  totals against max_instruments_total.
  * TRUE when the plan clearly covers participants or instruments the report
    does not itemize -- either the itemized amounts fall short of
    max_instruments_total, or the text points to a wider population
    ('other key employees', 'selected employees') that it never details.
  * FALSE when the report accounts for the whole plan: either the itemized
    amounts reconcile with a disclosed max_instruments_total, or the report
    defines the participating population exhaustively (e.g. 'PSUs are awarded
    to the members of the Board of Management') and every part of that
    population is itemized. A missing max_instruments_total does NOT by itself
    rule out FALSE.
  * Unknown when neither can be established -- no plan total AND no clear
    statement of who participates, or figures that cannot be compared (e.g.
    grants given only as a percent of salary against an instrument total).
  Do not guess -- when the participating population is described vaguely,
  prefer Unknown over FALSE.
- investment_requirement: TRUE if mandatory, FALSE if none mentioned,
  Optional if voluntary.
- GRANT SPLIT: performance_* fields describe the performance-based grant and
  MUST be populated for PSU, ESOP, Call option and Hurdle Shares grants.
  guaranteed_* fields describe the guaranteed retention-based grant and MUST
  be populated for RSU grants and retention cash bonuses. A 'PSU & RSU' plan
  populates both. Leave the non-applicable group null.
- holding_requirement / holding_period: post-vesting lock-up rule and
  duration -- NOT the vesting period.
- shareholding_requirement: ongoing career-long ownership guideline, SEPARATE
  from the plan-specific holding fields.

PERFORMANCE CRITERIA EXTRACTION:
- Only extract explicit, measurable metrics required for vesting or exercise.
- Do NOT extract general corporate goals, rationale, or vague statements.
- participant_group: use exactly 'All Participants' when the metrics apply
  uniformly to the whole plan; only name a specific cohort when the text
  explicitly scopes a metric or weight to it.
- If a high-level metric has weighted sub-metrics, create separate rows and
  calculate each sub-metric's true weight of the total plan.
- modifier: 'Underpin' for a strict gate condition required for ANY payout,
  'Multiplier' for criteria that scale the final payout. Null for standard
  metrics.
- weight is a DECIMAL RATIO of the total plan payout (0.5 = 50%, 0.0833 =
  8.33%). Never output percent form here. The weights of a plan's standard
  metrics (rows without a modifier) should sum to approximately 1.0; if the
  document does not disclose a metric's share of the plan, leave weight null
  instead of guessing 1.0.
- For TSR metrics, also populate the tsr_start_*/tsr_end_* fields describing
  how the start and end TSR values are set (VWAP window or fixed), and
  relative_tsr_peer_group / relative_tsr_index for relative TSR.
- If a plan type has no performance criteria (pure RSU, ESSP), add no rows.
"""


# ============================================================================
# Participation -- inherits every field from the anonymised row, then adds the
# identity fields and overrides the two definitions that differ.
# ============================================================================

class NamedParticipationRow(ParticipationRow):
    participant_group: Optional[str] = Field(
        default=None,
        description=(
            "The group the participant belongs to, as described in the report "
            "(e.g. 'CEO', 'Management Team', 'Executive Committee', 'Other "
            "employees'). "
            "1. Extract ALL participant groups disclosed for the plan. "
            "2. This field is populated on EVERY row, including rows that "
            "describe one named individual -- it is what allows individuals to "
            "be grouped together. A person who is the CEO gets participant_group "
            "'CEO'; a member of the management team gets 'Management Team' with "
            "their specific role in participant_title. "
            "3. Use the report's own wording for the group; do not invent a "
            "grouping the report does not make."
        ),
    )
    group_size: Optional[int] = Field(
        default=None,
        description=(
            "Number of individuals in the participant group named in "
            "participant_group. When rows are itemized per named individual, "
            "this is the size of the WHOLE group and the SAME value repeats on "
            "every row belonging to that group -- it is not 1 per person. When "
            "totalling headcount for a plan, de-duplicate by participant_group "
            "first."
        ),
    )
    participant_name: Optional[str] = Field(
        default=None,
        description=(
            "Full name of the individual participant exactly as printed in the "
            "report (e.g. 'Luc Vandenbulcke'). "
            "1. Populate whenever the report itemizes a plan's participants by "
            "name; create ONE row per named individual per plan. "
            "2. Leave empty for rows describing an unnamed collective group "
            "(e.g. 'Other employees'). Keep such collective rows alongside the "
            "named rows so participants the report does not name are still "
            "represented. "
            "3. Copy the name as printed -- do not reformat, translate, "
            "abbreviate or complete it, and never infer a name the report does "
            "not state."
        ),
    )
    participant_title: Optional[str] = Field(
        default=None,
        description=(
            "Role or title of the named individual exactly as stated in the "
            "report (e.g. 'CEO', 'Chief Financial Officer', 'Executive "
            "Director', 'Member of the Executive Committee'). "
            "1. Populate only on rows where participant_name is populated. "
            "2. Prefer the title given in the remuneration or LTI section; if "
            "the role appears only elsewhere (e.g. board or management "
            "biographies), that title may be used. "
            "3. Leave empty when the report names the person without stating a "
            "role. Do not infer a title from the participant group."
        ),
    )
    instruments_itemized_total: Optional[int] = Field(
        default=None,
        description=(
            "Number of shares/instruments the report itemizes for THIS row. "
            "1. On a row describing one named individual, this is that "
            "person's own itemized instrument count. "
            "2. On a collective row, it is the total itemized for that group. "
            "3. Populate only from amounts the report actually states. Leave "
            "empty when the grant is given only as a percent of base salary or "
            "a monetary value, or when no amount is disclosed. "
            "4. Never derive it by splitting max_instruments_total, and never "
            "put the plan-wide total on an individual's row."
        ),
    )


class EuropeanLTINamedExtraction(BaseModel):
    """Identified counterpart of EuropeanLTIExtraction."""

    plans: list[PlanStructureRow] = Field(
        default_factory=list,
        description="One row per distinct LTI plan / yearly tranche disclosed.",
    )
    participation: list[NamedParticipationRow] = Field(
        default_factory=list,
        description=(
            "One row per named individual per plan, plus one row per unnamed "
            "collective group. Linked to plans by plan_id."
        ),
    )
    performance_criteria: list[PerformanceCriterionRow] = Field(
        default_factory=list,
        description="One row per performance metric per plan. Linked by plan_id.",
    )
    source_quotes: list[SourceQuote] = Field(
        default_factory=list,
        description="Verbatim evidence for the extracted values.",
    )
    attention_flags: list[AttentionFlag] = Field(
        default_factory=list,
        description="Fields that are ambiguous or contradictory in the report.",
    )


# ============================================================================
# Instruction -- reuse the anonymised instruction, swapping the participant
# handling. Anchored on the exact block; a change there fails loudly here
# rather than silently shipping the wrong rules.
# ============================================================================

_ANON_BLOCK_START = "PARTICIPANT ANONYMITY (STRICT -- applies to all three tables):"
_ANON_BLOCK_END = "PARTICIPATION EXTRACTION:"

_NAMED_BLOCK = """PARTICIPANT IDENTIFICATION:
- This variant records participants AS THE REPORT PRESENTS THEM. When the
  report itemizes a plan's participants by name, create ONE participation row
  per named individual, with participant_name and participant_title filled.
- participant_group is filled on EVERY row, named or not, and is what groups
  individuals together: the CEO gets participant_group 'CEO'; a management
  team member gets 'Management Team' (or the report's own wording) with their
  specific role, such as 'CFO', in participant_title.
- group_size is the size of the whole group and REPEATS on every row of that
  group -- it is not 1 per person.
- instruments_itemized_total on a named row is that person's own itemized
  instrument count; on a collective row it is the group total.
- Keep collective rows (e.g. 'Other employees') alongside the named rows so
  participants the report does not itemize are still represented.
- Copy names and titles exactly as printed. Never infer, translate or
  complete a name or role the report does not state.
- Do NOT create participation rows for non-executive board members / outside
  directors, even when they take part in a plan alongside executives.

"""


def _build_instruction() -> str:
    start = _INSTRUCTION.find(_ANON_BLOCK_START)
    end = _INSTRUCTION.find(_ANON_BLOCK_END)
    if start == -1 or end == -1 or end <= start:
        raise RuntimeError(
            "european_lti_named: could not locate the participant-anonymity block "
            "in the base instruction. The base module changed -- update "
            "_ANON_BLOCK_START / _ANON_BLOCK_END before running this variant."
        )
    return _INSTRUCTION[:start] + _NAMED_BLOCK + _INSTRUCTION[end:]


_INSTRUCTION_NAMED = _build_instruction()


# ============================================================================
# Variants used by extractor.lti
# ============================================================================

VARIANTS: dict[str, tuple[type[BaseModel], str, str, str]] = {
    # variant: (response model, system instruction, output top-level key, schema version)
    "named": (EuropeanLTINamedExtraction, _INSTRUCTION_NAMED,
              "EuropeanLTINamedExtraction", SCHEMA_VERSION_NAMED),
    "anonymised": (EuropeanLTIExtraction, _INSTRUCTION,
                   "EuropeanLTIExtraction", SCHEMA_VERSION_ANONYMISED),
}


# ============================================================================
# Gemini response schema (handover schemas/gemini_schema.py)
# ============================================================================

def gemini_response_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Return a Gemini-compatible JSON schema without Pydantic defaults."""
    schema = model.model_json_schema()
    return _strip_unsupported_schema_keys(schema)


def _strip_unsupported_schema_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip_unsupported_schema_keys(item)
            for key, item in value.items()
            if key != "default"
        }
    if isinstance(value, list):
        return [_strip_unsupported_schema_keys(item) for item in value]
    return value
