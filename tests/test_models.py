"""Model routing (extractor/models.py): tiers, the task table, moving up once, the deep
budget per company, cache reuse by tier. No network: llm.call_llm is a fake."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from extractor import llm, models

ROOT = Path(__file__).resolve().parent.parent
SMALL, STD, DEEP = ("google/gemini-3.5-flash-lite", "google/gemini-2.5-flash",
                    "google/gemini-3.1-pro-preview")


class A(BaseModel):
    value: str | None = None


@pytest.fixture
def vertex(monkeypatch):
    s = SimpleNamespace(llm_provider="vertex", vertex_model=STD, foundry_deployment=None)
    monkeypatch.setattr(models, "load_settings", lambda: s)
    monkeypatch.setattr(llm, "load_settings", lambda: s)
    for k in ("LLM_MODEL_SMALL", "LLM_MODEL_STANDARD", "LLM_MODEL_DEEP",
              "VERTEX_MODEL_OVERRIDE", "LLM_NO_ESCALATE"):
        monkeypatch.delenv(k, raising=False)
    return s


@pytest.fixture(autouse=True)
def easy(monkeypatch):
    """A small-tier task for these tests: no real task is on small since the R3 check."""
    monkeypatch.setitem(models.TASKS, "easy", models.Task("small", "test", ceiling="standard"))


@pytest.fixture
def calls(monkeypatch, vertex):
    """Fake AI: answers {model: value}; records the models asked."""
    seen, answers = [], {}

    def fake(system, user, schema, **kw):
        model = kw.get("model", STD)
        seen.append(model)
        return schema(value=answers.get(model))
    monkeypatch.setattr(llm, "call_llm", fake)
    return SimpleNamespace(seen=seen, answers=answers)


def test_tiers_from_env(vertex, monkeypatch):
    assert [models.model_for_tier(t) for t in models.TIERS] == [SMALL, STD, DEEP]
    monkeypatch.setenv("LLM_MODEL_SMALL", "gemini-x-lite")
    monkeypatch.setenv("LLM_MODEL_DEEP", "gemini-x-pro")
    assert models.model_for_tier("small") == "google/gemini-x-lite"
    assert models.model_for_tier("deep") == "google/gemini-x-pro"


def test_run_wide_model_puts_every_tier_on_it(vertex, monkeypatch):
    monkeypatch.setenv("VERTEX_MODEL_OVERRIDE", "gemini-3.5-flash")
    assert {models.model_for_tier(t) for t in models.TIERS} == {"google/gemini-3.5-flash"}
    assert not models.escalation_on()


def test_foundry_uses_its_one_deployment(monkeypatch):
    s = SimpleNamespace(llm_provider="foundry", vertex_model=STD, foundry_deployment="gpt-4.1")
    monkeypatch.setattr(models, "load_settings", lambda: s)
    monkeypatch.setattr(llm, "load_settings", lambda: s)
    assert {models.model_for_tier(t) for t in models.TIERS} == {"gpt-4.1"}


EASY = {"sector", "report_identity", "pay_columns", "board_columns", "requote", "lti_pages",
        "sti_pages"}


def test_task_table_is_well_formed():
    real = {k: t for k, t in models.TASKS.items() if k != "easy"}
    assert all(t.tier in models.TIERS and t.ceiling in models.TIERS for t in real.values())
    # R3 (2026-11-29): small agreed 47-73% < 95%, so no task runs on small
    assert not [k for k, t in real.items() if t.tier == "small"]
    assert {k for k, t in real.items() if t.ceiling == "standard"} == EASY | {"ocr"}


def test_tasks_kept_on_standard_never_move_up(calls):
    for task in EASY | {"ocr"}:
        models.ask(task, "s", "u", A, check=lambda a: "nothing found")
    assert calls.seen == [STD] * (len(EASY) + 1)


def test_every_ai_call_goes_through_models():
    """No module calls llm.call_llm directly: every question has a task and a tier."""
    direct = [f"{p.name}:{i}" for p in (ROOT / "extractor").glob("*.py")
              if p.name not in ("llm.py", "models.py")
              for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
              if re.search(r"\bcall_llm\s*[.(]", line)]   # a call, or .retry_with(...)
    assert direct == []
    used = set()
    for p in (ROOT / "extractor").glob("*.py"):
        used |= set(re.findall(r'models\.ask\(\s*"(\w+)"', p.read_text(encoding="utf-8")))
    assert used <= set(models.TASKS), used - set(models.TASKS)


def test_no_problem_no_move(calls):
    calls.answers[SMALL] = "x"
    a, r = models.ask("easy", "s", "u", A, check=lambda a: None if a.value else "empty")
    assert a.value == "x" and calls.seen == [SMALL] and r.moved_up_from is None


def test_moves_up_once_with_reason(calls):
    calls.answers[STD] = "found"
    a, r = models.ask("easy", "s", "u", A, check=lambda a: None if a.value else "empty")
    assert a.value == "found" and calls.seen == [SMALL, STD]
    assert r.meta() == {"task": "easy", "tier": "standard", "model": STD,
                        "moved_up_from": SMALL, "reason": "empty"}


def test_standard_moves_to_deep_and_never_further(calls):
    a, r = models.ask("lti", "s", "u", A, check=lambda a: "no plans")
    assert calls.seen == [STD, DEEP] and r.tier == "deep"


def test_default_model_call_is_unchanged(calls, monkeypatch):
    got = []
    monkeypatch.setattr(llm, "call_llm", lambda s, u, schema: got.append(1) or schema())
    models.ask("datapoints", "s", "u", A)      # old fake signature still works
    assert got == [1]


def test_no_escalate(calls, monkeypatch):
    monkeypatch.setenv("LLM_NO_ESCALATE", "1")
    models.ask("lti", "s", "u", A, check=lambda a: "no plans")
    assert calls.seen == [STD]


def test_one_deep_call_per_company(calls):
    with models.company():
        models.ask("lti", "s", "u", A, check=lambda a: "no plans")
        models.ask("pay", "s", "u", A, check=lambda a: "no roles")
    assert calls.seen == [STD, DEEP, STD]
    with models.company():                     # a new company gets a new budget
        models.ask("pay", "s", "u", A, check=lambda a: "no roles")
    assert calls.seen[-2:] == [STD, DEEP]


def test_hard_input_starts_on_deep(calls):
    _, r = models.ask("pay", "s", "u", A, start_tier="deep")
    assert calls.seen == [DEEP] and r.tier == "deep"


@pytest.mark.parametrize("saved, task, ok", [
    (STD, "easy", True),         # old standard answer serves a small task
    (None, "easy", True),        # saved before routing: counts as standard
    (SMALL, "easy", True),
    (SMALL, "sector", False),    # a small answer never serves a standard task
    (None, "sector", True),
    (SMALL, "pay", False),
    (STD, "lti", True),
    (DEEP, "lti", True),
])
def test_cache_reuse_by_tier(vertex, saved, task, ok):
    assert models.reusable(saved, task) is ok


# --- each task's move-up check -------------------------------------------------------

from extractor import datapoints, from_reports, pay, pay_roles, pay_roles_tables, sector
from extractor.pay_roles_tables import BoardColumnMap
from extractor.schemas import MappedRow, Opportunities, ReportIdentity, SectorPick


def test_sector_check():
    code = next(iter(sector.classes()))
    assert sector._sector_problem(SectorPick(code=code, basis="b")) is None
    assert "no class" in sector._sector_problem(SectorPick(code=None, basis="b"))
    assert "not in the taxonomy" in sector._sector_problem(SectorPick(code="99.99", basis="b"))


@pytest.mark.parametrize("name, year, kind, problem", [
    ("Volvo AB", "2025", "annual_report", None),
    (None, "2025", "annual_report", "no company on the cover"),
    ("Volvo AB", None, "remuneration_report", "no fiscal year on the cover"),
    (None, None, "other", None),          # not a report: nothing to look for
])
def test_identity_check(name, year, kind, problem):
    got = ReportIdentity(legal_name=name, country="SE", document_type=kind,
                         fiscal_year=year, quote=None)
    assert from_reports._identity_problem(got) == problem


def _board(**kw):
    base = dict(is_board_table=True, year="2025", unit=None, currency=None,
                rows=[MappedRow(row=1, label="Chair")], board_fee=[1], committee_fees=[],
                meeting_fees=[], pension=[], other_pay=[], total=2)
    return BoardColumnMap(**{**base, **kw})


def test_board_check():
    assert pay_roles_tables.board_problem(_board(), width=3) is None
    assert pay_roles_tables.board_problem(_board(is_board_table=False, rows=[]), 3) is None
    assert "outside" in pay_roles_tables.board_problem(_board(total=7), 3)
    assert "two fields" in pay_roles_tables.board_problem(_board(committee_fees=[1]), 3)
    assert "no rows" in pay_roles_tables.board_problem(_board(rows=[]), 3)


def _opps(sti_exists, lti_exists, lti_target):
    fact = lambda e: {"exists": e, "quote": None, "chunk_id": None}
    target = lambda v: {"value": v, "form": None, "currency": None, "unit": None,
                        "quote": None, "chunk_id": None}
    return Opportunities.model_validate({
        "items": [{"applies_to": "CEO", "sti_target": target(60), "sti_max": target(None),
                   "lti_target": target(lti_target), "lti_max": target(None)}],
        "sti_plan": fact(sti_exists), "lti_plan": fact(lti_exists)})


def test_opportunity_check():
    assert pay.opportunity_problem(_opps(True, True, 100)) is None
    assert pay.opportunity_problem(_opps(True, False, None)) is None
    assert pay.opportunity_problem(_opps(True, True, None)) == "LTI plan stated but no target found"



def test_core_facts_check():
    from extractor.schemas import NumberFact, TextFact
    num = lambda v: NumberFact(value=v, unit=None, currency=None, period_end=None,
                               quote=None, chunk_id=None)
    txt = lambda v: TextFact(value=v, quote=None, chunk_id=None)
    facts = SimpleNamespace(revenue=num(1.0), total_assets=num(None), legal_name=txt("X"),
                            fiscal_year_end=txt(None), reporting_currency=txt(None))
    # 3 of 5 missing -> ask again for those
    assert datapoints.core_missing(facts, None) == ["total_assets", "fiscal_year_end",
                                                    "reporting_currency"]
    # 1 of 2 asked missing: not more than half
    assert datapoints.core_missing(facts, ["revenue", "total_assets"]) == []
    # none of the core facts asked: nothing to check
    assert datapoints.core_missing(facts, ["ticker"]) == []


def test_pay_roles_no_lines_check():
    assert pay_roles._no_lines(SimpleNamespace(lines=[])) == "no pay line found"
    assert pay_roles._no_lines(SimpleNamespace(lines=[1])) is None


# --- a real call site: cache reuse and what is saved ----------------------------------

def test_sector_on_standard_asks_once(calls, monkeypatch, tmp_path):
    monkeypatch.setattr(sector, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(sector, "system_prompt", lambda: "taxonomy")
    monkeypatch.delenv("LLM_NO_ESCALATE", raising=False)
    seen = []
    monkeypatch.setattr(llm, "call_llm", lambda s, u, schema, **kw:
                        seen.append(kw.get("model", STD)) or SectorPick(code=None, basis="b"))
    assert sector.classify("Acme", "makes things", []).code is None   # no class found
    assert seen == [STD]                                               # and no move up


def test_sector_cache_round_trip(calls, monkeypatch, tmp_path):
    """The call site's flow when the task runs on small (it may again one day)."""
    monkeypatch.setitem(models.TASKS, "sector", models.Task("small", "t", ceiling="standard"))
    monkeypatch.setattr(sector, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(sector, "system_prompt", lambda: "taxonomy")
    code = next(iter(sector.classes()))
    calls.answers[SMALL] = None                  # small finds nothing -> standard
    seen = calls.seen

    def fake(system, user, schema, **kw):
        model = kw.get("model", STD)
        seen.append(model)
        return SectorPick(code=code if model == STD else None, basis="b")
    monkeypatch.setattr(llm, "call_llm", fake)
    monkeypatch.delenv("LLM_NO_ESCALATE", raising=False)
    assert sector.classify("Acme", "makes things", []).code == code
    assert seen == [SMALL, STD]
    saved = __import__("json").loads(next(tmp_path.glob("sector_*.json")).read_text())
    assert saved["model"] == STD and saved["route"]["moved_up_from"] == SMALL
    sector.classify("Acme", "makes things", [])  # cached standard answer serves it
    assert seen == [SMALL, STD]
