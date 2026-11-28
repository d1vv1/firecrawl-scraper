"""STI checks (extractor/sti_checks.py): a clean answer has no flag, and one planted error
of each kind is flagged exactly once, with nothing else flagged."""

import copy

import pytest

from extractor import sti_checks as C
from tests.test_sti_schema import answer as clean_answer

QUOTE = "The CEO's annual bonus is capped at 60% of base salary."


def answer():
    a = copy.deepcopy(clean_answer())
    a["source_quotes"] = [{"field": "plans.max_pct_of_salary", "quote": QUOTE, "reasoning": "x"}]
    return a


def flagged(a, text=QUOTE, year=2025):
    return C.summary(C.check(a, text, year))


def test_clean():
    assert flagged(answer()) == {}
    assert flagged(answer(), None, None) == {}


def _dup(a):
    a["plans"].append(copy.deepcopy(a["plans"][1]))


def _orphan(a):
    a["criteria"].append({**a["criteria"][1], "plan_id": 9, "weight": None})


def _weight_percent(a):
    a["criteria"][0]["weight"] = 70


def _weight_sum(a):
    a["criteria"][0]["weight"] = 0.6


def _salary_percent(a):
    a["plans"][0]["max_pct_of_salary"] = 60


def _achievement_percent(a):
    a["criteria"][0]["achievement_pct"] = 92


def _payout_percent(a):
    a["criteria"][0]["max_payout_pct"] = 100


def _invalid(a):
    a["plans"][0]["plan_type"] = "Bonus"


def _na(a):
    a["criteria"][0]["paid_max_level"] = "N/A"


def _period(a):
    a["plans"].append({**a["plans"][0], "plan_id": 3, "plan_name": "STI 2025 (CFO)",
                       "plan_period_specifications": None})


def _year(a):
    a["plans"][1]["plan_year"] = 2001


def _publish(a):
    a["report"]["publish_year"] = 2024


def _quote(a):
    a["source_quotes"][0]["quote"] = "A sentence that is nowhere in the report text at all."


@pytest.mark.parametrize("plant, code, severity", [
    (_dup, "plan_id_duplicate", "error"),
    (_orphan, "plan_id_orphan", "error"),
    (_weight_percent, "weight_percent_form", "error"),
    (_weight_sum, "weight_sum", "error"),
    (_salary_percent, "ratio_percent_form", "error"),
    (_achievement_percent, "ratio_percent_form", "error"),
    (_payout_percent, "ratio_percent_form", "error"),
    (_invalid, "schema_invalid", "error"),
    (_na, "na_as_text", "warning"),
    (_period, "sti_period_missing", "warning"),
    (_year, "plan_year_range", "warning"),
    (_publish, "publish_year", "warning"),
    (_quote, "quote_not_in_text", "warning"),
])
def test_one_planted_error_one_flag(plant, code, severity):
    a = answer()
    plant(a)
    flags = C.check(a, QUOTE, 2025)
    assert C.summary(flags) == {code: 1}
    assert flags[0].severity == severity and bool(C.errors(flags)) == (severity == "error")


def test_weights_not_all_given_are_not_summed():
    a = answer()
    a["criteria"][1]["weight"] = None
    assert flagged(a) == {}


def test_periods_named_are_fine():
    a = answer()
    a["plans"][0]["plan_period_specifications"] = "H1 2025"
    a["plans"].append({**a["plans"][0], "plan_id": 3, "plan_name": "STI H2 2025",
                       "plan_period_specifications": "H2 2025"})
    assert flagged(a) == {}


def test_real_values_at_the_edges_are_fine():
    a = answer()
    a["plans"][0]["max_pct_of_salary"] = 2.0              # 200% of salary: high, not wrong
    a["criteria"][0]["achievement_pct"] = 1.5
    a["criteria"][0]["max_payout_pct"] = 2.0
    assert flagged(a) == {}
