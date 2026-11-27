"""Checks on a company's chosen values that need no document: a value that can't be
right is left empty, with the reason, instead of being delivered (the hard-red review of
27 Nov 2026: "Value", "Scale" and "Currency").

- headcount: a whole number above zero (1888.7 is an average or FTE count; 0 is a
  holding's own staff, not its group's)
- revenue: not negative (BEVER, Kelso: a net investment result, not revenue)
- currency: revenue in a currency neither major nor of the company's countries (input,
  LEI legal address, head office) is dropped when the identity check doubted its report
  (MUR for ERG, IT: the Mauritian ERG's report); otherwise it stays, graded C, for
  review: Georgia Capital PLC (GB) reports in GEL, Tekna (NO) in CAD, and Josef Manner's
  own ESEF filing tags its euro figures FJD
- scale: revenue per employee under EUR 1,000 is a figure in thousands read as units
  (Eisen- und Hüttenwerke: EUR 144,000 for 3,199 employees); over EUR 20m with at most
  100 employees is the parent company's own staff (ACS: EUR 49.8bn, 73 employees);
  total assets under 1/100 of revenue are in thousands (CSP: 93,185 against revenue
  86.7m); revenue under 1/10,000 of total assets, at under EUR 10,000 per employee, is
  in thousands (REN: 493,000 against assets of 5.4bn)

Zero revenue stays: exploration and biotech companies report none."""

from __future__ import annotations

import re

from .apis import Found
from .validate import iso_currency

OTHER_COMPANY = "possibly another company's report"     # datapoints.identity_check's note

# Rough EUR per unit: enough to tell thousands from units, never for a value delivered.
APPROX_EUR = {
    "EUR": 1.0, "USD": 0.9, "GBP": 1.17, "CHF": 1.05, "SEK": 0.09, "NOK": 0.085,
    "DKK": 0.134, "ISK": 0.0067, "PLN": 0.23, "CZK": 0.04, "HUF": 0.0025, "RON": 0.2,
    "BGN": 0.51, "CAD": 0.65, "AUD": 0.6, "JPY": 0.006, "CNY": 0.125, "HKD": 0.115,
    "SGD": 0.68, "INR": 0.0105, "ZAR": 0.05, "TRY": 0.025, "ILS": 0.24, "GEL": 0.33,
    "EGP": 0.018, "MYR": 0.2, "BRL": 0.16, "MXN": 0.05,
}

MAJOR = {"EUR", "USD", "GBP", "CHF"}

COUNTRY_CURRENCY = {
    "AT": "EUR", "BE": "EUR", "CY": "EUR", "DE": "EUR", "EE": "EUR", "ES": "EUR", "FI": "EUR",
    "FR": "EUR", "GR": "EUR", "IE": "EUR", "IT": "EUR", "LT": "EUR", "LU": "EUR", "LV": "EUR",
    "MT": "EUR", "NL": "EUR", "PT": "EUR", "SI": "EUR", "SK": "EUR", "HR": "EUR",
    "GB": "GBP", "JE": "GBP", "GG": "GBP", "IM": "GBP", "GI": "GBP", "CH": "CHF", "LI": "CHF",
    "SE": "SEK", "NO": "NOK", "DK": "DKK", "FO": "DKK", "GL": "DKK", "IS": "ISK", "PL": "PLN",
    "CZ": "CZK", "HU": "HUF", "RO": "RON", "BG": "BGN", "RS": "RSD", "TR": "TRY",
    "US": "USD", "CA": "CAD", "MX": "MXN", "BR": "BRL", "AU": "AUD", "NZ": "NZD", "JP": "JPY",
    "CN": "CNY", "HK": "HKD", "SG": "SGD", "MY": "MYR", "IN": "INR", "IL": "ILS", "ZA": "ZAR",
    "GE": "GEL", "EG": "EGP", "AE": "AED", "SA": "SAR", "KZ": "KZT", "UA": "UAH",
    "BM": "USD", "KY": "USD", "VG": "USD", "MU": "MUR", "FJ": "FJD",
}

COUNT_POINTS = ("headcount", "fte")


def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def home_countries(country: str | None, lei_country: str | None,
                   chosen: dict[str, Found]) -> set[str]:
    """The countries a company's own currency can be of: the input's, the LEI record's
    legal address and the head office's (GLEIF's note on head_office_city)."""
    out = {c.upper() for c in (country, lei_country) if c}
    office = chosen.get("head_office_city")
    if office and (m := re.search(r"headquarters address \(([A-Z]{2})\)", office.note or "")):
        out.add(m.group(1))
    return out


def screen(chosen: dict[str, Found], countries: set[str], not_used: dict[str, str]) -> None:
    """Takes out of `chosen` the values that can't be right (see the module's doc);
    `not_used` gets each one with why."""
    def drop(point: str, why: str) -> None:
        f = chosen.pop(point, None)
        if f is not None:
            not_used.setdefault(point, f"not used: {why} ({f.source})")

    hc = chosen.get("headcount")
    staff = _num(hc.value) if hc else None
    if staff is not None and staff != int(staff):
        drop("headcount", f"{hc.value} is not a whole number: an average or full-time "
                          "equivalent, not a headcount")
        staff = None
    elif staff == 0:
        drop("headcount", "0 employees is the company's own staff, not its group's headcount")
        staff = None

    rev = chosen.get("revenue")
    sales = _num(rev.value) if rev else None
    if sales is not None and sales < 0:
        drop("revenue", f"negative revenue ({rev.value}) is a net investment or fair-value "
                        "result, not revenue")
        rev = sales = None

    currency = iso_currency(rev.unit or "").upper() if rev else ""
    home = MAJOR | {COUNTRY_CURRENCY[c] for c in countries if c in COUNTRY_CURRENCY}
    if rev and currency and currency not in home:
        where = f"not a currency of the company's countries ({', '.join(sorted(countries)) or '?'})"
        if OTHER_COMPANY in (rev.note or ""):
            drop("revenue", f"revenue in {currency}, {where}, from a report the identity "
                            "check doubted")
            drop("reporting_currency", f"its currency came with the revenue in {currency}")
            rev = sales = None
        else:
            rev.confidence = "C"
            rev.note = "; ".join(x for x in (rev.note, f"check: revenue in {currency}, {where}") if x)
    stated = chosen.get("reporting_currency")
    if rev and currency and stated and iso_currency(str(stated.value)).upper() != currency:
        drop("reporting_currency", f"{stated.value} differs from the revenue's {currency}")

    rate = APPROX_EUR.get(currency)
    per_head = sales * rate / staff if sales and rate and staff else None
    if per_head is not None and per_head < 1_000:
        drop("revenue", f"EUR {per_head:,.0f} per employee ({sales:,.0f} {currency} for "
                        f"{staff:,.0f}): likely a figure in thousands read as units")
        rev = sales = None
    elif per_head is not None and per_head > 20e6 and staff <= 100:
        drop("headcount", f"{staff:,.0f} employees for revenue of {sales:,.0f} {currency} "
                          "is the parent company's own staff, not the group's")

    ta = chosen.get("total_assets")
    assets = _num(ta.value) if ta else None
    same_unit = ta is not None and (ta.unit or "").upper() == currency
    if sales and assets and same_unit:
        if 0 < assets * 100 < sales:
            drop("total_assets", f"total assets {assets:,.0f} against revenue {sales:,.0f}: "
                                 "likely a figure in thousands read as units")
        elif sales * 10_000 < assets and (per_head is None or per_head < 10_000):
            drop("revenue", f"revenue {sales:,.0f} against total assets {assets:,.0f}: "
                            "likely a figure in thousands read as units")
