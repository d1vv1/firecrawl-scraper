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
