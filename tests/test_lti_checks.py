"""LTI checks (extractor/lti_checks.py): the handover's example passes clean, and one
planted error of each kind is flagged exactly once, with nothing else flagged."""

import copy
import json
from pathlib import Path

import pytest

from extractor import lti_checks as C

EXAMPLE = json.loads((Path(__file__).parent / "fixtures" / "lti_example_named.json")
                     .read_text(encoding="utf-8"))["EuropeanLTINamedExtraction"]
TEXT = "\n".join(q["quote"] for q in EXAMPLE["source_quotes"])   # every quote is in it


def example():
    a = copy.deepcopy(EXAMPLE)
    # known dates on one row, so the date checks have something to break
    a["participation"][0].update(vesting_period_start="1/1/2025", vesting_period_end="12/31/2027",
                                 vesting_period=None)
    return a


def flagged(a, text=TEXT, year=2025):
    return C.summary(C.check(a, text, year))


def test_example_is_clean():
    assert flagged(example()) == {}
    assert flagged(EXAMPLE, None, None) == {}


def _dup(a):
    a["plans"].append(copy.deepcopy(a["plans"][0]))


def _orphan(a):
    a["participation"][1]["plan_id"] = 99


def _percent(a):
    a["performance_criteria"][0]["weight"] = 50


def _sum(a):
    a["performance_criteria"][0]["weight"] = 0.6


def _mixed(a):
    a["plans"][0]["plan_type"] = "No LTIP"


def _unquoted(a):
    a["plans"][0]["plan_type"] = "No LTIP"
    a["participation"], a["performance_criteria"], a["source_quotes"] = [], [], []


def _invalid(a):
    a["plans"][0]["plan_type"] = "Bogus"


def _currency(a):
    a["participation"][0]["currency"] = "Euro"


def _date_format(a):
    a["participation"][0]["vesting_period_end"] = "2027-12-31"


def _date_order(a):
    a["participation"][0]["vesting_period_start"] = "1/1/2028"


def _period(a):
    a["participation"][0]["vesting_period"] = "3 years"


def _year(a):
    a["plans"][0]["fiscal_year"] = 2001


def _quote(a):
    a["source_quotes"][0]["quote"] = "A sentence that is nowhere in the report text at all."


@pytest.mark.parametrize("plant, code, severity", [
    (_dup, "plan_id_duplicate", "error"),
    (_orphan, "plan_id_orphan", "error"),
    (_percent, "weight_percent_form", "error"),
    (_sum, "weight_sum", "error"),
    (_mixed, "no_ltip_mixed", "error"),
    (_unquoted, "no_ltip_unquoted", "error"),
    (_invalid, "schema_invalid", "error"),
    (_currency, "currency_not_iso", "warning"),
    (_date_format, "date_format", "warning"),
    (_date_order, "date_order", "warning"),
    (_period, "period_with_dates", "warning"),
    (_year, "fiscal_year_range", "warning"),
    (_quote, "quote_not_in_text", "warning"),
])
def test_one_planted_error_one_flag(plant, code, severity):
    a = example()
    plant(a)
    flags = C.check(a, TEXT, 2025)
    assert C.summary(flags) == {code: 1}
    assert flags[0].severity == severity and bool(C.errors(flags)) == (severity == "error")


def test_weights_not_all_disclosed_are_not_summed():
    a = example()
    a["performance_criteria"][0]["weight"] = None                 # "leave weight null"
    assert flagged(a) == {}


def test_modifiers_are_left_out_of_the_sum():
    a = example()
    extra = copy.deepcopy(a["performance_criteria"][0])
    extra.update(modifier="Underpin", weight=0.2)
    a["performance_criteria"].append(extra)
    assert flagged(a) == {}


def test_weights_sum_per_participant_group():
    a = example()
    for r in copy.deepcopy(a["performance_criteria"]):            # the CEO's own metric split
        r["participant_group"] = "CEO"
        a["performance_criteria"].append(r)
    assert flagged(a) == {}
    a["performance_criteria"][-1]["weight"] = 0.1
    assert flagged(a) == {"weight_sum": 1}


def test_a_quoted_no_ltip_is_fine():
    a = example()
    _unquoted(a)
    a["source_quotes"] = [{"field": "plan_type", "quote": "The company has no long-term "
                           "incentive plan.", "reasoning": "stated"}]
    assert flagged(a, "The company has no long-term incentive plan.") == {}
