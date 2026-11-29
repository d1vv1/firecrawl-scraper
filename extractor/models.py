"""Which model answers which AI question: three tiers, a task table, one move-up rule.

Tiers (docs/model_routing.md has the full definitions):

  small     easy tasks: the answer is a pick from a fixed list or a short label/mapping,
            the input is short (a cover page, one table, one description), no sums and
            no linking between tables, and code can check the answer at once
  standard  reading many values, as printed, from selected pages of one company
  deep      complex cases only: a standard answer came back empty where the document
            should have the data, or failed the code checks; or the input is hard from
            the start (scanned pages, linked tables built from more than ~60 pages)

Models come from .env (Vertex only; with Foundry every tier is the one deployment):

  LLM_MODEL_SMALL     default google/gemini-3.5-flash-lite
  LLM_MODEL_STANDARD  default VERTEX_MODEL (today google/gemini-2.5-flash)
  LLM_MODEL_DEEP      default google/gemini-3.1-pro-preview

A run-wide model (VERTEX_MODEL_OVERRIDE, set by --model) puts every tier on that model,
and LLM_NO_ESCALATE=1 (--no-escalate) turns moving up off.

Moving up: `ask(task, ..., check=...)` asks the task's tier; when `check(answer)` names a
problem (nothing found, a failed check) it asks the next tier once. At most one step up
per call, and at most DEEP_CALLS_PER_COMPANY deep calls inside one `company()` block.
"""

from __future__ import annotations

import contextlib
import contextvars
import logging
import os
from dataclasses import dataclass
from typing import Callable, TypeVar

from pydantic import BaseModel

from . import llm
from .config import load_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

TIERS = ("small", "standard", "deep")
DEFAULT_SMALL = "google/gemini-3.5-flash-lite"
DEFAULT_DEEP = "google/gemini-3.1-pro-preview"
DEEP_CALLS_PER_COMPANY = 1


@dataclass(frozen=True)
class Task:
    tier: str
    what: str
    ceiling: str = "deep"           # the highest tier the task may move up to


# Every llm.call_llm in the code goes through one of these (tests/test_models.py checks).
TASKS: dict[str, Task] = {
    # Easy by the definition above, but kept on standard: on 30 cases each (2026-11-29,
    # docs/model_routing.md) the small model agreed with the standard one on 47-73%, under
    # the 95% a move needs. Their checks stay for when they run on small; on standard
    # they never move up, so they cost what they did before routing and leave the
    # company's deep call to the main question.
    "sector": Task("standard", "pick a sector from the taxonomy", ceiling="standard"),
    "report_identity": Task("standard", "whose report is this, from the cover pages",
                            ceiling="standard"),
    "pay_columns": Task("standard", "map a pay table's columns", ceiling="standard"),
    "board_columns": Task("standard", "map a board pay table's columns", ceiling="standard"),
    "requote": Task("standard", "find the passage as printed for a quote", ceiling="standard"),
    "lti_pages": Task("standard", "pick the LTI pages from a page digest", ceiling="standard"),
    "sti_pages": Task("standard", "pick the STI pages from a page digest", ceiling="standard"),
    # standard: many values read from selected pages; deep when the check fails
    "financials": Task("standard", "financial figures"),
    "qualitative": Task("standard", "revenue model, business structure"),
    "datapoints": Task("standard", "company facts"),
    "pay": Task("standard", "pay per role, with page images"),
    "opportunities": Task("standard", "STI/LTI targets and maximums"),
    "pay_roles": Task("standard", "pay per role from a report on disk"),
    "lti": Task("standard", "LTI plans, participation, performance criteria"),
    "sti": Task("standard", "STI (and LTI) plans and criteria from a remuneration report"),
    "ocr": Task("standard", "copy the text of scanned pages from their images",
                ceiling="standard"),
}


@dataclass(frozen=True)
class Route:
    """What answered: the model and tier, and why it moved up (if it did)."""
    task: str
    tier: str
    model: str
    moved_up_from: str | None = None
    reason: str | None = None

    def meta(self) -> dict:
        return {"task": self.task, "tier": self.tier, "model": self.model,
                "moved_up_from": self.moved_up_from, "reason": self.reason}


def _env(name: str) -> str | None:
    v = (os.getenv(name) or "").strip()
    return v or None


def model_for_tier(tier: str) -> str:
    if tier not in TIERS:
        raise ValueError(f"unknown tier {tier!r}")
    s = load_settings()
    if s.llm_provider != "vertex":
        return llm.model_name() or ""
    forced = _env("VERTEX_MODEL_OVERRIDE")
    if forced:
        return llm.resolve_model(forced)
    chosen = {"small": _env("LLM_MODEL_SMALL") or DEFAULT_SMALL,
              "standard": _env("LLM_MODEL_STANDARD") or llm.model_name() or "",
              # main's LLM_FALLBACK_MODEL (plan B6) names the stronger model too
              "deep": (_env("LLM_MODEL_DEEP") or getattr(s, "llm_fallback_model", None)
                       or DEFAULT_DEEP)}[tier]
    return llm.resolve_model(chosen)


def model_for(task: str) -> str:
    return model_for_tier(TASKS[task].tier)


def tier_of_model(model: str | None) -> int:
    """Rank of a model among the tiers (0 small .. 2 deep). An answer saved without a
    model, or by a model no tier uses now, counts as standard: before routing every
    answer came from the one standard model."""
    if model:
        model = llm.resolve_model(model)
        for rank in (2, 0, 1):              # deep first: with --model all tiers are equal
            if model == model_for_tier(TIERS[rank]):
                return rank
    return 1


def reusable(saved_model: str | None, task: str) -> bool:
    """A cached answer serves this task when it came from the task's tier or a higher one."""
    return tier_of_model(saved_model) >= TIERS.index(TASKS[task].tier)


def escalation_on() -> bool:
    return not (_env("LLM_NO_ESCALATE") or _env("VERTEX_MODEL_OVERRIDE"))


_deep_left: contextvars.ContextVar[int | None] = contextvars.ContextVar("deep_left", default=None)


@contextlib.contextmanager
def company(deep_calls: int = DEEP_CALLS_PER_COMPANY):
    """Caps the deep calls made while one company is worked on. Inside another company()
    block (datapoints running the report pipeline) the outer budget stays."""
    if _deep_left.get() is not None:
        yield
        return
    token = _deep_left.set(deep_calls)
    try:
        yield
    finally:
        _deep_left.reset(token)


def _take_deep() -> bool:
    left = _deep_left.get()
    if left is None:
        return True
    if left <= 0:
        return False
    _deep_left.set(left - 1)
    return True


def _call(system: str, user: str, schema: type[T], images, model: str,
          attempts: int | None = None) -> T:
    """llm.call_llm, naming the model only when it is not the configured one (so a call
    on the default model is the same call as before routing). `attempts`: fewer tries
    than llm's usual eight (OCR)."""
    fn = llm.call_llm
    if attempts and hasattr(fn, "retry_with"):
        from tenacity import stop_after_attempt
        fn = fn.retry_with(stop=stop_after_attempt(attempts))
    kw = {}
    if images:
        kw["images"] = images
    if model and model != llm.resolve_model(llm.model_name() or ""):
        kw["model"] = model
    return fn(system, user, schema, **kw)


def retry(task: str, system: str, user: str, schema: type[T], *, from_model: str,
          reason: str, up: str = "deep", images: list[bytes] | None = None
          ) -> tuple[T, Route] | None:
    """One question again on tier `up`, because of `reason`. None when moving up is off,
    the company has no deep call left, or `up` is the model that already answered."""
    if not escalation_on() or TIERS.index(up) > TIERS.index(TASKS[task].ceiling):
        return None
    up_model = model_for_tier(up)
    if up_model == from_model:
        return None
    if up == "deep" and not _take_deep():
        log.info("Models: %s on %s: %s; no deep call left for this company", task, from_model, reason)
        return None
    log.info("Models: %s on %s: %s; asking %s", task, from_model, reason, up_model)
    try:
        answer = _call(system, user, schema, images, up_model)
    except (llm.openai.NotFoundError, llm.openai.BadRequestError,
            llm.openai.PermissionDeniedError, llm.StructuredOutputsUnsupportedError,
            llm.LLMRefusalError) as e:
        # a stronger model the project cannot use, or no answer from it: the first answer
        # stands (as main's plan B6 fallback did, 22 Nov: Gemini 3.1 Pro on Mondo TV)
        log.warning("Models: %s on %s failed (%s); keeping the %s answer", task, up_model,
                    str(e)[:150], from_model)
        return None
    return answer, Route(task, up, up_model, moved_up_from=from_model, reason=reason)


def ask(task: str, system: str, user: str, schema: type[T], *,
        images: list[bytes] | None = None,
        check: Callable[[T], str | None] | None = None,
        start_tier: str | None = None, attempts: int | None = None) -> tuple[T, Route]:
    """Ask the task's tier (or `start_tier`, for input that is hard from the start);
    when `check` names a problem, ask the next tier once and keep that answer."""
    tier = start_tier or TASKS[task].tier
    if tier == "deep" and not _take_deep():
        tier = "standard"
    model = model_for_tier(tier)
    answer = _call(system, user, schema, images, model, attempts)
    route = Route(task, tier, model)
    reason = check(answer) if check and answer is not None else None
    if not reason or tier == "deep":
        return answer, route
    better = retry(task, system, user, schema, from_model=model, reason=reason,
                   up=TIERS[TIERS.index(tier) + 1], images=images)
    return better or (answer, route)
