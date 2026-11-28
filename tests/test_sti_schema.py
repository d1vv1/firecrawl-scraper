"""STI schema port: the model and instruction must stay identical to the handover's
schemas/remuneration.py (fingerprints taken 2026-11-29 from the 2026-11-28 zip)."""

import hashlib
import json

import pytest
from pydantic import ValidationError

from extractor import lti_schema, sti_schema as S


def _sha(obj) -> str:
    text = obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.mark.parametrize("name, value, expected", [
    ("schema", lambda: S.RemunerationExtraction.model_json_schema(),
     "d47311769c868d7e373e8fc1b19a4384a8f220710405a1399eb0ca8f367b9afc"),
    ("gemini_schema", lambda: S.gemini_response_schema(S.RemunerationExtraction),
     "b046f4c0d4ea8a49566cdb5ec13f5aa66803811d0ab9c839a52298a40022461c"),
    ("instruction", lambda: S.INSTRUCTION,
     "400fa47ac2595c6a23da34017462df9869b2b6b4dd78043c239521b76f6b3854"),
])
def test_matches_handover(name, value, expected):
    assert _sha(value()) == expected, f"{name} differs from the handover original"


def test_shared_pieces_are_the_ltis():
    assert S.SourceQuote is lti_schema.SourceQuote and S.AttentionFlag is lti_schema.AttentionFlag
    assert S.INSTRUCTION.startswith(lti_schema.SYSTEM_PREAMBLE)


def test_handover_metadata_and_key():
    assert S.SECTION_KEY == "RemunerationBenchmark"
    assert S.handover_metadata("SE_Acme_FY2025_Remuneration.pdf") == \
        "source=remuneration_report; filename=SE_Acme_FY2025_Remuneration.pdf"


def answer():
    """A small answer of the handover's shape: one STI plan with two criteria, one LTI."""
    return {
        "report": {"company_name": "Acme AB", "publish_year": 2025,
                   "financial_development_graph": True, "avg_base_salary_disclosed": True,
                   "avg_variable_salary_disclosed": False,
                   "deputy_ceo_remuneration_disclosed": None, "note": ""},
        "plans": [
            {"plan_id": 1, "plan_type": "STI", "plan_name": "STI 2025", "plan_year": 2025,
             "plan_period_specifications": "FY2025", "target_group": "CEO",
             "max_pct_of_salary": 0.6, "max_shares": None,
             "total_achievement_pct_disclosed": True},
            {"plan_id": 2, "plan_type": "LTI", "plan_name": "LTIP 2025-2027", "plan_year": 2025,
             "plan_period_specifications": None, "target_group": "Management",
             "max_pct_of_salary": 1.5, "max_shares": 100000,
             "total_achievement_pct_disclosed": False}],
        "criteria": [
            {"plan_id": 1, "criterion_name": "EBIT", "criterion_type": "EBIT",
             "is_exact_metric": True, "weight": 0.7, "ongoing_target_level": None,
             "ongoing_min_level": None, "ongoing_max_level": None,
             "paid_target_level": "500M SEK", "paid_min_level": "450M SEK",
             "paid_max_level": "550M SEK", "min_payout_pct": 0.0, "target_payout_pct": 0.5,
             "max_payout_pct": 1.0, "achievement_pct": 0.92, "achievement_value": "510M SEK"},
            {"plan_id": 1, "criterion_name": "Customer satisfaction", "criterion_type": "OTHER",
             "is_exact_metric": False, "weight": 0.3, "ongoing_target_level": None,
             "ongoing_min_level": None, "ongoing_max_level": None, "paid_target_level": None,
             "paid_min_level": None, "paid_max_level": None, "min_payout_pct": None,
             "target_payout_pct": None, "max_payout_pct": None, "achievement_pct": None,
             "achievement_value": None}],
        "source_quotes": [], "attention_flags": []}


def test_an_answer_of_the_handovers_shape_validates():
    m = S.RemunerationExtraction.model_validate(answer())
    assert [p.plan_type for p in m.plans] == ["STI", "LTI"]
    assert {c.plan_id for c in m.criteria} <= {p.plan_id for p in m.plans}


def test_vocabularies_are_enforced():
    bad = answer()
    bad["plans"][0]["plan_type"] = "Bonus"
    with pytest.raises(ValidationError):
        S.RemunerationExtraction.model_validate(bad)
    bad = answer()
    bad["criteria"][0]["criterion_type"] = "EBITDA"            # the handover's is EBITDA_EBITA
    with pytest.raises(ValidationError):
        S.RemunerationExtraction.model_validate(bad)
