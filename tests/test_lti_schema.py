"""LTI schema port: the ported models and instructions must stay identical to
the LTI_data_extractor handover originals.

The fingerprints below were taken from the handover's schemas/ package
(european_lti.py, european_lti_named.py, _common.py, gemini_schema.py) on
2026-11-28. A change to extractor/lti_schema.py that alters what the model is
asked or allowed to return fails here; update the fingerprint only when that
change is deliberate (and bump the schema version).
"""

import hashlib
import json
from pathlib import Path

import pytest

from extractor import lti_schema as S

FIXTURE = Path(__file__).parent / "fixtures" / "lti_example_named.json"


def _sha(obj) -> str:
    text = obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.mark.parametrize("name, value, expected", [
    ("schema_anonymised", lambda: S.EuropeanLTIExtraction.model_json_schema(),
     "43e0bd43120ac2cf12cf0042680ee07a98922247f33e2177e758f540c72bbb4f"),
    ("schema_named", lambda: S.EuropeanLTINamedExtraction.model_json_schema(),
     "63b954c7641f1591e48bd441add0cf9e58191d8fb27a71d4b6fc3462aa5bb1f9"),
    ("gemini_named", lambda: S.gemini_response_schema(S.EuropeanLTINamedExtraction),
     "86998514aeda892e3ba4d9296a4b255ed136bf21c9b0185c7368fc6c1376b7d8"),
    ("instruction_anonymised", lambda: S._INSTRUCTION,
     "5d9c66654172f29ca91b81536f50808fed1c99ce915bf31c07233740569b987e"),
    ("instruction_named", lambda: S._INSTRUCTION_NAMED,
     "8041d71d88d359eb9b5d643c83dab95854bd71db0e4478e6b7303d911b715048"),
    ("preamble", lambda: S.SYSTEM_PREAMBLE,
     "13168e564242da8d97da12adaf3579ce6d6e67631fc26cc6a10834afc2616758"),
])
def test_matches_handover(name, value, expected):
    assert _sha(value()) == expected, f"{name} differs from the handover original"


def test_variants_wired():
    model, instruction, key, version = S.VARIANTS["named"]
    assert model is S.EuropeanLTINamedExtraction and key == "EuropeanLTINamedExtraction"
    assert instruction is S._INSTRUCTION_NAMED and version == "eu_named_v1.1"
    model, instruction, key, version = S.VARIANTS["anonymised"]
    assert model is S.EuropeanLTIExtraction and instruction is S._INSTRUCTION
    assert version == "eu_v1.2"


def test_named_instruction_swaps_only_the_participant_block():
    assert "PARTICIPANT ANONYMITY" in S._INSTRUCTION
    assert "PARTICIPANT ANONYMITY" not in S._INSTRUCTION_NAMED
    assert "PARTICIPANT IDENTIFICATION" in S._INSTRUCTION_NAMED
    head = S._INSTRUCTION.split("PARTICIPANT ANONYMITY")[0]
    tail = S._INSTRUCTION.split("PARTICIPATION EXTRACTION:")[1]
    assert S._INSTRUCTION_NAMED.startswith(head)
    assert S._INSTRUCTION_NAMED.endswith(tail)


def test_gemini_schema_has_no_defaults():
    assert '"default"' not in json.dumps(S.gemini_response_schema(S.EuropeanLTINamedExtraction))


def test_handover_example_validates():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    m = S.EuropeanLTINamedExtraction.model_validate(data["EuropeanLTINamedExtraction"])
    assert len(m.plans) == 1 and len(m.participation) == 10 and len(m.performance_criteria) == 3
    plan_ids = {p.plan_id for p in m.plans}
    assert {r.plan_id for r in m.participation} <= plan_ids
    assert {r.plan_id for r in m.performance_criteria} <= plan_ids
