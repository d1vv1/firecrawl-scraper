"""llm.call_llm(model=...): one call on another model, everything else unchanged.
No network: the OpenAI client is a fake that records what it was asked."""

from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from extractor import llm
from extractor.llm import call_llm as real_call_llm   # conftest replaces llm.call_llm


class Answer(BaseModel):
    value: str


class FakeClient:
    def __init__(self):
        self.models = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self.parse))

    def parse(self, **kw):
        self.models.append(kw["model"])
        msg = SimpleNamespace(refusal=None, parsed=Answer(value="ok"))
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=msg, finish_reason="stop")])


@pytest.fixture
def fake(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(llm, "_client", lambda: (client, "google/gemini-2.5-flash"))
    monkeypatch.setattr(llm, "load_settings", lambda: SimpleNamespace(llm_provider="vertex"))
    return client


def test_default_model_is_unchanged(fake):
    assert real_call_llm("s", "u", Answer).value == "ok"
    assert fake.models == ["google/gemini-2.5-flash"]


def test_model_override_used_for_that_call_only(fake):
    real_call_llm("s", "u", Answer, model="google/gemini-2.5-pro")
    real_call_llm("s", "u", Answer)
    assert fake.models == ["google/gemini-2.5-pro", "google/gemini-2.5-flash"]


def test_vertex_override_gets_publisher_prefix(fake):
    real_call_llm("s", "u", Answer, model=" gemini-3.1-pro-preview ")
    assert fake.models == ["google/gemini-3.1-pro-preview"]


def test_empty_override_means_default(fake):
    real_call_llm("s", "u", Answer, model="")
    assert fake.models == ["google/gemini-2.5-flash"]


def test_foundry_names_left_alone(monkeypatch):
    monkeypatch.setattr(llm, "load_settings", lambda: SimpleNamespace(llm_provider="foundry"))
    assert llm.resolve_model("gpt-4.1") == "gpt-4.1"


# --- reasoning cap (29 Nov 2026) ---------------------------------------------------------

class RunsOut(FakeClient):
    """Runs out of output while reasoning_effort is in `fails` (None = no cap given)."""
    def __init__(self, fails):
        super().__init__()
        self.fails, self.efforts = set(fails), []

    def parse(self, **kw):
        effort = kw.get("reasoning_effort")
        self.efforts.append(effort)
        if effort in self.fails:
            usage = SimpleNamespace(completion_tokens=None, prompt_tokens=1, total_tokens=1)
            raise llm.openai.LengthFinishReasonError(completion=SimpleNamespace(usage=usage))
        return super().parse(**kw)


def _use(monkeypatch, client, model="google/gemini-2.5-flash"):
    monkeypatch.setattr(llm, "_client", lambda: (client, model))
    monkeypatch.setattr(llm, "load_settings", lambda: SimpleNamespace(llm_provider="vertex"))
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)


def test_no_cap_when_the_call_fits(monkeypatch):
    c = RunsOut(fails=[])
    _use(monkeypatch, c)
    assert real_call_llm("s", "u", Answer).value == "ok"
    assert c.efforts == [None]                      # same request as before the cap


def test_out_of_output_is_asked_again_with_less_reasoning(monkeypatch):
    c = RunsOut(fails=[None])
    _use(monkeypatch, c)
    assert real_call_llm("s", "u", Answer).value == "ok"
    assert c.efforts == [None, "medium"]
    c2 = RunsOut(fails=[None, "medium"])
    _use(monkeypatch, c2)
    assert real_call_llm("s", "u", Answer).value == "ok"
    assert c2.efforts == [None, "medium", "low"]


def test_gives_up_after_low(monkeypatch):
    c = RunsOut(fails=[None, "medium", "low"])
    _use(monkeypatch, c)
    with pytest.raises(llm.openai.LengthFinishReasonError):
        real_call_llm("s", "u", Answer)
    assert c.efforts == [None, "medium", "low"]


def test_standing_cap_from_env(monkeypatch):
    c = RunsOut(fails=["medium"])
    _use(monkeypatch, c)
    monkeypatch.setenv("LLM_REASONING_EFFORT", "medium")
    assert real_call_llm("s", "u", Answer).value == "ok"
    assert c.efforts == ["medium", "low"]           # only steps below the standing cap


def test_no_reasoning_setting_for_models_without_it(monkeypatch):
    c = RunsOut(fails=[None])
    _use(monkeypatch, c, model="gpt-4o")
    monkeypatch.setattr(llm, "load_settings", lambda: SimpleNamespace(llm_provider="foundry"))
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    with pytest.raises(llm.openai.LengthFinishReasonError):
        real_call_llm("s", "u", Answer)
    assert c.efforts == [None]
