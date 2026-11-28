"""LTI page finder (extractor/lti_sections.py): the parts copied from the handover stay as
they were; the three stages, languages, the locator call and the audit files.
No network: the AI is a fake."""

import hashlib
import json
import random
import time
from types import SimpleNamespace

import pytest

from extractor import llm, lti_sections as L, models
from extractor.scraper import Page

STD, SMALL = "google/gemini-2.5-flash", "google/gemini-3.5-flash-lite"


def _sha(o):
    return hashlib.sha256(json.dumps(o, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def test_copied_tables_match_the_handover():
    """Fingerprints of the handover's annual_report_sections.py tables (2026-11-29)."""
    assert _sha(L._KEYWORDS) == "6874a1aa3d4ecb6f19da1d7d7961325fd126b768879f9a8e401ce6fd587bbfb0"
    assert _sha(L._TOC_PATTERNS) == "fbbdc60195e036f6c3f31ed399fff1526d3c532131e33d1283a47b5eedc77132"
    assert _sha(L._LOCATOR_INSTRUCTION) == "c8d267be2996888ba9d1bf9cf559c75cdb2fad21673953539a29a3a498152197"
    assert (L.MAX_SELECTED_PAGES, L.MAX_SECTION_CHARS, L.MIN_CONFIDENT_PAGES, L.SCORE_THRESHOLD,
            L.BOOKMARK_BOOST, L.NEIGHBOR_PAD, L.MERGE_GAP) == (60, 500_000, 3, 4, 5, 1, 2)


def report(n=40, lti=(), filler="Revenue grew in all regions this year."):
    """n pages of filler; the pages in `lti` describe an LTI plan."""
    lti_text = ("Remuneration report. The long-term incentive plan (LTIP) grants performance "
                "share units; vesting after three years subject to relative TSR.")
    return [Page(i, lti_text if i in lti else filler) for i in range(1, n + 1)]


# --- stage 1 --------------------------------------------------------------------------

def test_keywords_pick_the_lti_pages_with_context():
    text, meta = L.select_sections(report(lti=(20, 21, 22)), "EN", use_llm_fallback=False)
    assert meta.method == "keyword" and meta.ranges == [(19, 23)]
    assert "--- Page 20 ---" in text and "--- Page 5 ---" not in text


def test_two_languages_for_belgium():
    pages = report(n=10)
    for i in (4, 5, 6):
        pages[i - 1] = Page(i, "op aandelen gebaseerde betalingen prestatieaandelen "
                               "remuneratierapport uitoefenprijs")
    assert L.language_for("be") == "FR+NL" and L.language_for("xx") == "EN"
    _, meta_nl = L.select_sections(pages, L.language_for("BE"), use_llm_fallback=False)
    _, meta_en = L.select_sections(pages, "EN", use_llm_fallback=False)
    assert meta_nl.method == "keyword" and meta_nl.selected_pages == [4, 5, 6]
    assert meta_en.method == "full"          # without the Dutch terms nothing scores


def test_bookmark_boost():
    pages = report(n=30)
    scores, _ = L.score_pages(pages, "EN", [(1, "Remuneration report", 10), (1, "Notes", 14)])
    assert sorted(scores) == [10, 11, 12, 13] and set(scores.values()) == {L.BOOKMARK_BOOST}


# --- stage 2 and 3 ---------------------------------------------------------------------

@pytest.fixture
def ai(monkeypatch, tmp_path):
    """A fake AI answering the locator: {model: ranges}; records the models asked."""
    s = SimpleNamespace(llm_provider="vertex", vertex_model=STD, foundry_deployment=None)
    monkeypatch.setattr(models, "load_settings", lambda: s)
    monkeypatch.setattr(llm, "load_settings", lambda: s)
    monkeypatch.setattr(L, "CACHE_DIR", tmp_path)
    for k in ("LLM_MODEL_SMALL", "LLM_MODEL_STANDARD", "LLM_MODEL_DEEP",
              "VERTEX_MODEL_OVERRIDE", "LLM_NO_ESCALATE"):
        monkeypatch.delenv(k, raising=False)
    state = SimpleNamespace(seen=[], answers={})

    def fake(system, user, schema, **kw):
        model = kw.get("model", STD)
        state.seen.append(model)
        return schema(ranges=[L.PageRange(start_page=a, end_page=b, section_type="rem")
                              for a, b in state.answers.get(model, [])])
    monkeypatch.setattr(llm, "call_llm", fake)
    return state


def test_locator_when_keywords_are_weak(ai):
    ai.answers[STD] = [(30, 33), (32, 36), (90, 95)]         # overlap merged, past end clipped
    text, meta = L.select_sections(report(n=40), "EN", "Acme")
    assert meta.method == "llm" and meta.ranges == [(30, 36), (40, 40)]
    assert ai.seen == [STD] and "--- Page 33 ---" in text
    L.select_sections(report(n=40), "EN", "Acme")              # cached: no second call
    assert ai.seen == [STD]
    saved = json.loads(next(ai_cache(ai)).read_text())
    assert saved["model"] == STD


def ai_cache(ai):
    return L.CACHE_DIR.glob("ltipages_*.json")


def test_locator_finds_nothing_then_full_text(ai):
    text, meta = L.select_sections(report(n=12), "EN", "Acme")
    assert ai.seen == [STD]                    # on standard: no move up (models.TASKS)
    assert meta.method == "full" and meta.ranges == [(1, 12)] and "fell back" in meta.notes


def test_locator_on_small_moves_up_once(ai, monkeypatch):
    monkeypatch.setitem(models.TASKS, "lti_pages", models.Task("small", "t", ceiling="standard"))
    ai.answers[STD] = [(5, 6)]
    _, meta = L.select_sections(report(n=13), "EN", "Acme")
    assert ai.seen == [SMALL, STD] and meta.method == "llm" and meta.ranges == [(5, 6)]


def test_locator_error_falls_back_to_full(ai, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(llm, "call_llm", boom)
    _, meta = L.select_sections(report(n=12), "EN", "Acme")
    assert meta.method == "full" and "locator error" in meta.notes


def test_no_text():
    text, meta = L.select_sections([Page(1, ""), Page(2, " ")], "EN")
    assert text is None and meta.method == "none"


# --- assembly: the faster trimming gives the handover's result ------------------------

def handover_build(pages, ranges, page_scores):
    """The handover's build_sections_text, as it was."""
    by_number = {p.number: p for p in pages}
    selected = [by_number[n] for s, e in ranges for n in range(s, e + 1) if n in by_number]
    text = L.pages_to_markdown(selected)
    if len(text) > L.MAX_SECTION_CHARS and page_scores:
        keep = sorted(selected, key=lambda p: page_scores.get(p.number, 0))
        while keep and len(L.pages_to_markdown(sorted(keep, key=lambda p: p.number))) > L.MAX_SECTION_CHARS:
            keep.pop(0)
        text = L.pages_to_markdown(sorted(keep, key=lambda p: p.number))
    return text[:L.MAX_SECTION_CHARS]


def test_trimming_same_as_handover(monkeypatch):
    monkeypatch.setattr(L, "MAX_SECTION_CHARS", 3_000)
    rnd = random.Random(5)
    for _ in range(200):
        pages = [Page(i, "x" * rnd.randint(0, 400)) for i in range(1, rnd.randint(1, 40))]
        n = len(pages)
        ranges = [(1, n)] if rnd.random() < .5 else [(rnd.randint(1, n), n), (1, rnd.randint(1, n))]
        scores = {p.number: rnd.randint(0, 5) for p in pages if rnd.random() < .7}
        assert L.build_sections_text(pages, ranges, scores) == handover_build(pages, ranges, scores)


def test_trimming_a_long_report_is_fast():
    pages = [Page(i, "word " * 600) for i in range(1, 1201)]       # 1,200 pages, ~3.6M chars
    t = time.monotonic()
    text = L.build_sections_text(pages, [(1, 1200)], {p.number: p.number % 7 for p in pages})
    assert time.monotonic() - t < 2 and len(text) <= L.MAX_SECTION_CHARS


# --- entry point -----------------------------------------------------------------------

def test_find_lti_sections_writes_the_audit_files(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(L, "read_report", lambda path, fmt: (report(lti=(7, 8, 9)), [], "pdf_abc"))
    text, meta, key = L.find_lti_sections(tmp_path / "r.pdf", "pdf", "Acme", "SE")
    assert key == "pdf_abc" and meta.language == "SV" and meta.method == "keyword"
    sel = json.loads((tmp_path / "lti" / "pdf_abc" / "selection.json").read_text(encoding="utf-8"))
    assert sel["selected_pages"] == [7, 8, 9]
    assert (tmp_path / "lti" / "pdf_abc" / "sections.md").read_text(encoding="utf-8") == text
