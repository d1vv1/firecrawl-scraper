"""STI pages (extractor/sti_sections.py): a remuneration report whole, an annual report by
the page finder with the STI profile. The LTI profile is untouched. No network."""

import json
from types import SimpleNamespace

import pytest

from extractor import llm, lti_sections as L, models, sti_sections as S
from extractor.scraper import Page

STD = "google/gemini-2.5-flash"
BONUS = ("Remuneration report. The annual bonus (short-term incentive, STI) is capped at "
         "60% of base salary; variable remuneration depends on EBIT and cash flow.")
JAHRESBONUS = ("Vergütungsbericht. Die kurzfristige variable Vergütung (Jahresbonus) hängt "
               "von der Zielerreichung ab; der Zielbonus beträgt 50 % der Festvergütung.")


def report(n=40, sti=(), text=BONUS, filler="Revenue grew in all regions this year."):
    return [Page(i, text if i in sti else filler) for i in range(1, n + 1)]


@pytest.fixture
def disk(monkeypatch, tmp_path):
    """read_report returns the pages given; caches in tmp_path; a fake AI for the locator."""
    state = SimpleNamespace(pages=report(), seen=[], ranges=[])
    monkeypatch.setattr(L, "read_report", lambda path, fmt: (state.pages, [], "pdf_x"))
    monkeypatch.setattr(L, "CACHE_DIR", tmp_path)
    s = SimpleNamespace(llm_provider="vertex", vertex_model=STD, foundry_deployment=None)
    monkeypatch.setattr(models, "load_settings", lambda: s)
    monkeypatch.setattr(llm, "load_settings", lambda: s)

    def fake(system, user, schema, **kw):
        state.seen.append(system)
        return schema(ranges=[L.PageRange(start_page=a, end_page=b, section_type="rem")
                              for a, b in state.ranges])
    monkeypatch.setattr(llm, "call_llm", fake)
    state.dir = tmp_path
    return state


def test_lti_profile_is_the_handovers():
    assert L.LTI_PROFILE.keywords is L._KEYWORDS and L.LTI_PROFILE.toc_patterns is L._TOC_PATTERNS
    assert L.LTI_PROFILE.locator_instruction is L._LOCATOR_INSTRUCTION
    assert (L.LTI_PROFILE.name, L.LTI_PROFILE.locator_task) == ("lti", "lti_pages")


def test_sti_tables_are_well_formed():
    assert set(S._STI_KEYWORDS) == set(L._KEYWORDS)              # the same 16 languages
    for lang, terms in S._STI_KEYWORDS.items():
        assert terms and all(t == t.lower() and w in (1, 2, 3) for t, w in terms), lang
        assert len({t for t, _ in terms}) == len(terms), f"{lang}: a term twice"
    assert S.STI_PROFILE.locator_task in models.TASKS


def test_remuneration_report_goes_whole(disk):
    disk.pages = report(n=25)
    text, meta, key = S.find_sti_sections("r.pdf", "pdf", "Acme", "SE", source="remuneration")
    assert meta.method == "whole" and meta.selected_pages == list(range(1, 26))
    assert "--- Page 1 ---" in text and "--- Page 25 ---" in text
    assert json.loads((disk.dir / "sti" / "pdf_x" / "selection.json").read_text())["method"] == "whole"
    assert disk.seen == []                                          # no AI call


def test_a_long_remuneration_report_has_its_pages_picked(disk, monkeypatch):
    monkeypatch.setattr(L, "MAX_SECTION_CHARS", 2_000)
    disk.pages = report(n=60, sti=(30, 31, 32))
    _, meta, _ = S.find_sti_sections("r.pdf", "pdf", "Acme", "SE", source="remuneration")
    assert meta.method == "keyword" and meta.ranges == [(29, 33)]


def test_annual_report_by_keywords(disk):
    disk.pages = report(n=200, sti=(150, 151, 152))
    text, meta, _ = S.find_sti_sections("a.pdf", "pdf", "Acme", "GB", source="annual")
    assert meta.method == "keyword" and meta.ranges == [(149, 153)]
    assert "--- Page 151 ---" in text and "--- Page 10 ---" not in text


def test_german_terms(disk):
    disk.pages = report(n=50, sti=(20, 21, 22), text=JAHRESBONUS)
    _, meta_de, _ = S.find_sti_sections("a.pdf", "pdf", "Acme", "DE", source="annual")
    assert meta_de.method == "keyword" and meta_de.selected_pages == [20, 21, 22]
    assert {"jahresbonus", "kurzfristige variable"} <= set(meta_de.keyword_hits)


def test_the_lti_finder_ignores_bonus_pages(disk):
    disk.pages = report(n=50, sti=(20, 21, 22))
    _, meta, _ = L.find_lti_sections("a.pdf", "pdf", "Acme", "GB", use_llm_fallback=False)
    assert meta.method == "full"                                    # nothing LTI scored


def test_locator_uses_the_sti_instruction_and_cache(disk):
    disk.pages = report(n=40)
    disk.ranges = [(12, 14)]
    _, meta, _ = S.find_sti_sections("a.pdf", "pdf", "Acme", "GB", source="annual")
    assert meta.method == "llm" and meta.ranges == [(12, 14)]
    assert disk.seen == [S._STI_LOCATOR_INSTRUCTION]
    assert list(disk.dir.glob("stipages_*.json")) and not list(disk.dir.glob("ltipages_*.json"))
