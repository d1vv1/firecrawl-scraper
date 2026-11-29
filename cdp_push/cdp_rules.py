"""CDP's upload-time normalisation and checks, applied to publish-cdp's rows.

Ports of Allshares-Centralized-Data-Hub backend code that a row uploaded through CDP's API
passes through before it reaches `uploads_staging` (publish-cdp writes there directly):

- `normalize_sector`: `app/services/sector_normalizer.py` (the contract's sector enum;
  `dim_companies` holds raw source labels such as "Financials");
- `anomalies`: `app/services/anomaly_detection.py` (heuristic USD bounds and cross-field
  checks). CDP blocks an upload until a person resolves every anomaly, so publish-cdp,
  which has no person in the loop, skips an anomalous row;
- `business_rules`: `app/services/range_validation.py` rules that apply to these rows,
  and `incentive_plausibility.py`. An error rejects the row in CDP, a warning stages it
  and is counted in `upload_metadata.warning_count`.

Rules that read fields publish-cdp never sends (year_of_employment, year_in_role_began,
vendor levels) are left out. tests/test_extract_cdp_rules.py checks the sector port
against CDP's own function (tests/fixtures/cdp_sectors.json).
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from typing import Any

# --- sector (sector_normalizer.py) ----------------------------------------------------

SECTOR_ENUM = frozenset({
    "banking", "private_equity", "asset_management", "insurance", "financial_services",
    "technology", "telecommunications", "biotech", "healthcare", "pharmaceuticals",
    "industrials", "automotive", "aerospace_defense", "materials_chemicals", "consumer_goods",
    "retail", "professional_services", "media_leisure", "energy", "utilities", "real_estate",
    "other"})
_SECTOR_SYNONYMS = {
    "finance": "financial_services", "telecom": "telecommunications", "media": "media_leisure",
    "defense": "aerospace_defense", "aerospace": "aerospace_defense",
    "aerospace & defense": "aerospace_defense", "aerospace and defense": "aerospace_defense",
    "biotechnology": "biotech", "materials": "materials_chemicals", "consumer": "consumer_goods",
    "construction": "industrials", "packaging": "industrials",
    "services": "professional_services", "distribution": "retail", "trading": "retail",
    "transport": "industrials", "logistics": "industrials", "food": "consumer_goods",
    "entertainment": "media_leisure", "real estate": "real_estate", "it": "technology",
    "information technology": "technology", "oil & gas": "energy", "oil_gas": "energy",
    "pharma": "pharmaceuticals", "financials": "financial_services",
    "financials & real estate": "financial_services", "banks": "banking",
    "consumer durables": "consumer_goods", "consumer products and services": "consumer_goods",
    "consumption & services": "consumer_goods", "food and beverage": "consumer_goods",
    "food, beverage and tobacco": "consumer_goods",
    "personal care, drug and grocery stores": "retail", "health care": "healthcare",
    "industrials & metal": "industrials", "industrial goods and services": "industrials",
    "construction and materials": "industrials", "basic resources": "materials_chemicals",
    "basic materials": "materials_chemicals", "automobiles and parts": "automotive",
    "travel and leisure": "media_leisure", "it, telecom & media": "technology",
    "all industries": "other", "unknown": "other", "consumer cyclical": "consumer_goods",
    "consumer defensive": "consumer_goods", "communication services": "telecommunications",
}


def normalize_sector(raw: str | None) -> str | None:
    """The contract's sector for a label: canonical, a known synonym, else 'other'; None
    for none."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    key = re.sub(r"[\s\-]+", "_", cleaned.lower())
    if key in SECTOR_ENUM:
        return key
    if cleaned.lower() in _SECTOR_SYNONYMS:
        return _SECTOR_SYNONYMS[cleaned.lower()]
    if key in _SECTOR_SYNONYMS:
        return _SECTOR_SYNONYMS[key]
    return "other"


# --- anomalies (anomaly_detection.py) -------------------------------------------------

CURRENCY_BOUNDS_USD = {
    "comp_base_salary": (0, 15_000_000), "comp_sti_actual": (0, 15_000_000),
    "comp_lti_actual": (0, 75_000_000), "benefits_value_total": (0, 7_000_000),
    "pension_contribution": (0, 3_000_000)}
NON_CURRENCY_BOUNDS = {"reporting_year": (2000, 2030), "fx_rate_to_usd": (0.001, 1_000)}
PERCENTAGE_FIELDS = ("comp_sti_max", "comp_lti_max", "comp_sti_target", "comp_lti_target")
PERCENTAGE_BOUNDS = (0, 10_000)
RAW_FALLBACK_UPPER = 500_000_000
LTI_RATIO_MAX = 5.0                      # settings.anomaly_lti_ratio_max default


def _num(row: Mapping[str, Any], name: str) -> float | None:
    v = row.get(name)
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def anomalies(row: Mapping[str, Any]) -> list[str]:
    """CDP's anomalies for one row ("field: reason"), one per field, in CDP's order."""
    found: dict[str, str] = {}
    rate = _num(row, "fx_rate_to_usd")
    rate = rate if rate is not None and rate > 0 else None
    for name, (lo, hi) in CURRENCY_BOUNDS_USD.items():
        v = _num(row, name)
        if v is None or v < 0:
            continue
        if rate is not None:
            if not lo <= v * rate <= hi:
                found.setdefault(name, f"{name}: USD value outside {lo:,}-{hi:,}")
        elif v > RAW_FALLBACK_UPPER:
            found.setdefault(name, f"{name}: above {RAW_FALLBACK_UPPER:,} with no FX rate")
    for name in PERCENTAGE_FIELDS:
        v = _num(row, name)
        if v is not None and not PERCENTAGE_BOUNDS[0] <= v <= PERCENTAGE_BOUNDS[1]:
            found.setdefault(name, f"{name}: percent outside 0-10,000")
    for name, (lo, hi) in NON_CURRENCY_BOUNDS.items():
        v = _num(row, name)
        if v is not None and not lo <= v <= hi:
            found.setdefault(name, f"{name}: outside {lo}-{hi}")
    sti, sti_max, base = (_num(row, "comp_sti_actual"), _num(row, "comp_sti_max"),
                          _num(row, "comp_base_salary"))
    if sti is not None and sti_max is not None and base is not None and sti_max > 0 and base > 0:
        if sti > sti_max / 100.0 * base:
            found.setdefault("comp_sti_actual", "comp_sti_actual: STI actual exceeds STI max")
    lti = _num(row, "comp_lti_actual")
    if lti is not None and base is not None and base > 0 and lti / base > LTI_RATIO_MAX:
        found.setdefault("comp_lti_actual",
                         f"comp_lti_actual: LTI above {LTI_RATIO_MAX:g}x base salary")
    for name in (*CURRENCY_BOUNDS_USD, *NON_CURRENCY_BOUNDS, *PERCENTAGE_FIELDS):
        v = _num(row, name)
        if v is not None and v < 0:
            found.setdefault(name, f"{name}: negative value")
            break
    return list(found.values())


# --- business rules (range_validation.py, incentive_plausibility.py) ------------------

MAX_CONSTRAINTS = {"comp_sti_target": 10_000, "comp_sti_max": 10_000, "comp_lti_target": 10_000,
                   "comp_lti_max": 10_000, "months_in_position": 12}
NON_NEGATIVE = ("comp_base_salary", "comp_sti_target", "comp_sti_actual", "comp_sti_max",
                "comp_lti_actual", "comp_lti_target", "comp_lti_max", "pension_contribution",
                "benefits_value_total")
SENIOR_KEYWORDS = ("CEO", "CFO", "CTO", "COO", "CRO", "CPO", "CMO", "CHRO", "CIO", "CDO",
                   "PRESIDENT", "CHIEF", "MANAGING DIRECTOR", "MD", "VICE PRESIDENT", "VP ",
                   " VP", "SVP", "EVP", "DIRECTOR", "HEAD OF", "VD")
INCENTIVE_THRESHOLDS = {"comp_lti_target": (3000, "comp_lti_actual"),
                        "comp_lti_max": (3000, "comp_lti_actual"),
                        "comp_sti_target": (300, "comp_sti_actual"),
                        "comp_sti_max": (1000, "comp_sti_actual")}
CORROBORATION_FACTOR = 3.0


def incentive_implausible(row: Mapping[str, Any], name: str) -> bool:
    threshold, paid_field = INCENTIVE_THRESHOLDS[name]
    value = _num(row, name)
    if value is None or value <= threshold:
        return False
    base, paid = _num(row, "comp_base_salary"), _num(row, paid_field)
    if not base or not paid or base <= 0 or paid <= 0:
        return True
    ratio = (value / 100 * base) / paid
    return not (1 / CORROBORATION_FACTOR <= ratio <= CORROBORATION_FACTOR)


def business_rules(row: Mapping[str, Any], *, taxonomy_titles: frozenset[str] = frozenset(),
                   today: dt.date | None = None) -> tuple[list[str], list[str]]:
    """(errors, warnings) of CDP's row validation; an error keeps the row out of staging."""
    errors: list[str] = []
    warnings: list[str] = []
    year_now = (today or dt.date.today()).year
    year = row.get("reporting_year")
    if year is not None and not 2000 <= int(year) <= year_now + 1:
        errors.append(f"reporting_year outside 2000-{year_now + 1}")
    country = row.get("location_country")
    if country and not re.fullmatch(r"[A-Z]{2}", str(country)):
        warnings.append("location_country not ISO 3166-1 alpha-2")
    currency = row.get("currency_code")
    if currency and not re.fullmatch(r"[A-Z]{3}", str(currency)):
        errors.append("currency_code not ISO 4217")
    for name, ceiling in MAX_CONSTRAINTS.items():
        v = _num(row, name)
        if v is not None and v > ceiling:
            errors.append(f"{name} above {ceiling:,}")
    for name in NON_NEGATIVE:
        v = _num(row, name)
        if v is not None and v < 0:
            errors.append(f"{name} negative")
    role = (row.get("role_title_generic") or row.get("role_title_internal") or "").upper()
    if role and any(k in role for k in SENIOR_KEYWORDS):
        base = _num(row, "comp_base_salary") or 0
        fx = _num(row, "fx_rate_to_usd") or 1
        if 0 < base * fx < 30_000:
            warnings.append("senior role base salary below 30,000 USD (monthly figure?)")
    if row.get("is_aggregated") is True and row.get("aggregate_headcount") in (None, ""):
        errors.append("aggregate without aggregate_headcount")
    generic, internal = row.get("role_title_generic"), row.get("role_title_internal")
    if (not (generic and str(generic).strip()) and internal and str(internal).strip()
            and str(internal) not in taxonomy_titles):
        warnings.append("no generic role title")
    for name, (threshold, paid_field) in INCENTIVE_THRESHOLDS.items():
        if any(e.startswith(f"{name} ") for e in errors):
            continue
        if incentive_implausible(row, name):
            warnings.append(f"{name} above {threshold}% and {paid_field} does not support it")
    return errors, warnings
