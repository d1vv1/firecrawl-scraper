"""
LTI page finder for annual reports, ported from the LTI_data_extractor handover
(annual_report_sections.py).

Annual reports run to 100-1,100+ pages, but the LTI content sits in a few sections: the
remuneration report, the IFRS 2 share-based payments note, and sometimes corporate
governance. Three stages, cheapest first:

  1 "keyword"  multilingual keyword scoring per page, boosted by PDF bookmarks (no AI)
  2 "llm"      when scoring is not confident: one AI call over a per-page digest
               (models task "lti_pages", standard tier)
  3 "full"     the whole report, trimmed to MAX_SECTION_CHARS

Copied word for word from the handover: the limits, the keyword and bookmark tables, the
scoring and range rules, the locator instruction and the assembly. Changed:
  - pages come from this repo's readers (pay_roles.read_origin: PDF with OCR for scanned
    pages, ESEF xhtml), cached by file contents as for pay_roles;
  - the language comes from the country, and a report may get two languages' keywords
    (Belgium "FR+NL", Switzerland "DE+FR");
  - the locator goes through extractor.models (cached, model recorded);
  - the audit files (selection.json, sections.md) go to cache/lti/<report key>/.

tests/test_lti_sections.py checks the copied parts against the handover.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from . import models
from .config import CACHE_DIR

logger = logging.getLogger(__name__)

# Hard limits on what we feed downstream
MAX_SELECTED_PAGES = 60          # cap for stage 1/2 selections
MAX_SECTION_CHARS = 500_000      # ~125k tokens; trim lowest-scoring pages beyond
MIN_CONFIDENT_PAGES = 3          # stage 1 must select at least this many pages
SCORE_THRESHOLD = 4              # min per-page keyword score to select a page
BOOKMARK_BOOST = 5               # score bonus for pages under a matching bookmark
NEIGHBOR_PAD = 1                 # pages of context around each selected page
MERGE_GAP = 2                    # merge windows separated by <= this many pages


# ============================================================================
# Multilingual keyword table
# ============================================================================
# {language: [(term, weight), ...]}. Terms are matched case-insensitively on
# word boundaries. Weight 3 = strong LTI signal, 2 = medium, 1 = supporting.
# The EN list is ALWAYS active: financial-statement notes are frequently
# bilingual and plan names (LTIP, PSU, RSU) are English everywhere.

_KEYWORDS: dict[str, list[tuple[str, int]]] = {
    "EN": [
        ("long-term incentive", 3), ("long term incentive", 3), ("ltip", 3),
        ("lti plan", 3), ("share-based payment", 3), ("share based payment", 3),
        ("share-based compensation", 3), ("stock-based compensation", 3),
        ("performance share", 3), ("performance stock", 3),
        ("restricted share", 3), ("restricted stock", 3),
        ("psu", 3), ("rsu", 3), ("matching share", 3), ("share savings", 3),
        ("employee share plan", 3), ("employee stock", 3),
        ("share incentive plan", 3), ("share award", 3), ("share plan", 2),
        ("total shareholder return", 3), ("tsr", 2),
        ("stock option", 2), ("share option", 2), ("warrant", 1),
        ("remuneration report", 2), ("remuneration policy", 2),
        ("directors' remuneration", 2), ("remuneration committee", 1),
        ("compensation report", 2), ("vesting", 2), ("vest", 1),
        ("exercise price", 2), ("strike price", 2), ("subscription price", 2),
        ("holding period", 2), ("lock-up", 1), ("deferral", 1),
        ("shareholding requirement", 2), ("ownership guideline", 2),
        ("earnings per share", 1), ("clawback", 1), ("malus", 1),
    ],
    "DE": [
        ("aktienbasierte vergütung", 3), ("anteilsbasierte vergütung", 3),
        ("aktienbasierte vergütungen", 3), ("vergütungsbericht", 2),
        ("langfristige variable vergütung", 3), ("langfristigen variablen", 2),
        ("aktienoptionsprogramm", 3), ("aktienoptionen", 2),
        ("virtuelle aktien", 3), ("performance-aktien", 3),
        ("vorstandsvergütung", 2), ("vergütungssystem", 2),
        ("sperrfrist", 2), ("haltefrist", 2), ("ausübungspreis", 2),
        ("bezugsrechte", 1), ("zielerreichung", 1),
    ],
    "FR": [
        ("paiements fondés sur des actions", 3),
        ("paiement fondé sur des actions", 3),
        ("actions de performance", 3), ("actions gratuites", 3),
        ("attribution d'actions", 3), ("attributions d'actions", 3),
        ("stock-options", 2), ("options de souscription", 2),
        ("rapport de rémunération", 2), ("politique de rémunération", 2),
        ("rémunération des dirigeants", 2), ("rémunération long terme", 3),
        ("période d'acquisition", 2), ("conservation des actions", 2),
        ("prix d'exercice", 2),
    ],
    "SV": [
        ("aktierelaterade ersättningar", 3), ("incitamentsprogram", 3),
        ("långsiktigt incitamentsprogram", 3), ("teckningsoptioner", 2),
        ("personaloptioner", 3), ("prestationsaktier", 3),
        ("ersättningsrapport", 2), ("intjänandeperiod", 2),
        ("lösenpris", 2), ("matchningsaktier", 3),
    ],
    "DA": [
        ("aktiebaseret vederlæggelse", 3), ("aktiebaseret aflønning", 3),
        ("incitamentsprogram", 3), ("tegningsoptioner", 2),
        ("aktieoptioner", 2), ("vederlagsrapport", 2),
        ("performanceaktier", 3), ("udnyttelseskurs", 2),
    ],
    "NB": [
        ("aksjebasert avlønning", 3), ("aksjebaserte", 2),
        ("opsjonsprogram", 3), ("insentivprogram", 3), ("aksjeprogram", 3),
        ("innløsningskurs", 2), ("godtgjørelsesrapport", 2),
        ("opptjeningsperiode", 2),
    ],
    "NL": [
        ("op aandelen gebaseerde betalingen", 3),
        ("aandelengerelateerde beloning", 3), ("aandelenoptie", 2),
        ("prestatieaandelen", 3), ("remuneratierapport", 2),
        ("bezoldigingsverslag", 2), ("lange termijn beloning", 3),
        ("uitoefenprijs", 2),
    ],
    "FI": [
        ("osakeperusteiset maksut", 3), ("osakeperusteinen", 3),
        ("osakepalkkio", 3), ("kannustinjärjestelmä", 3),
        ("optio-ohjelma", 3), ("palkitsemisraportti", 2),
        ("ansaintajakso", 2), ("sitouttamisjakso", 2), ("merkintähinta", 2),
    ],
    "ES": [
        ("pagos basados en acciones", 3), ("retribución a largo plazo", 3),
        ("plan de incentivos", 3), ("opciones sobre acciones", 2),
        ("informe de remuneraciones", 2), ("acciones de desempeño", 3),
        ("unidades de acción", 3), ("precio de ejercicio", 2),
    ],
    "IT": [
        ("pagamenti basati su azioni", 3), ("incentivazione a lungo termine", 3),
        ("piano di incentivazione", 3), ("stock option", 2),
        ("relazione sulla remunerazione", 2), ("azioni di performance", 3),
        ("prezzo di esercizio", 2), ("periodo di vesting", 3),
    ],
    "PL": [
        ("płatności w formie akcji", 3), ("program motywacyjny", 3),
        ("opcje na akcje", 2), ("akcje fantomowe", 3),
        ("wynagrodzeń", 1), ("okres nabywania uprawnień", 2),
    ],
    "PT": [
        ("pagamentos baseados em ações", 3), ("plano de incentivo", 3),
        ("opções sobre ações", 2), ("remuneração variável de longo prazo", 3),
        ("preço de exercício", 2),
    ],
    "TR": [
        ("hisse bazlı ödemeler", 3), ("pay bazlı", 3),
        ("uzun vadeli teşvik", 3), ("hisse senedi opsiyon", 2),
    ],
    "RO": [
        ("plăți pe bază de acțiuni", 3), ("plan de opțiuni", 3),
        ("remunerare", 1), ("acțiuni de performanță", 3),
    ],
    "CS": [
        ("úhrady vázané na akcie", 3), ("opční program", 3),
        ("odměňování", 1),
    ],
    "HU": [
        ("részvényalapú", 3), ("opciós program", 3),
        ("javadalmazási", 1),
    ],
}

# Bookmark/TOC title patterns worth boosting (matched case-insensitively as
# substrings of the bookmark title, across languages).
_TOC_PATTERNS = [
    "remuneration", "compensation", "share-based", "share based",
    "long-term incentive", "long term incentive", "incentive",
    "vergütung", "rémunération", "ersättning", "vederlag",
    "godtgjørelse", "bezoldiging", "remuneratie", "palkitseminen",
    "remuneración", "retribución", "remunerazione", "remuneração",
    "wynagrodzen", "ücret",
]


# ============================================================================
# Data holders
# ============================================================================

@dataclass
class PageText:
    number: int          # 1-based page number
    text: str


@dataclass
class SelectionMeta:
    method: str                          # "keyword" | "llm" | "full"
    total_pages: int
    selected_pages: list[int] = field(default_factory=list)
    ranges: list[tuple[int, int]] = field(default_factory=list)
    page_scores: dict[int, int] = field(default_factory=dict)   # selected pages only
    keyword_hits: dict[str, int] = field(default_factory=dict)  # term -> total count
    language: str = "EN"
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "method": self.method,
            "total_pages": self.total_pages,
            "selected_pages": self.selected_pages,
            "ranges": [list(r) for r in self.ranges],
            "page_scores": {str(k): v for k, v in sorted(self.page_scores.items())},
            "keyword_hits": dict(sorted(self.keyword_hits.items(),
                                        key=lambda kv: -kv[1])),
            "language": self.language,
            "notes": self.notes,
        }


class PageRange(BaseModel):
    """One relevant page range identified by the LLM locator."""
    start_page: int = Field(description="First relevant page (1-based, inclusive).")
    end_page: int = Field(description="Last relevant page (1-based, inclusive).")
    section_type: str = Field(
        description="What the range contains, e.g. 'remuneration report', "
                    "'share-based payments note', 'governance/LTI section'.",
    )


class SectionRanges(BaseModel):
    """LLM locator response: all LTI-relevant page ranges of the report."""
    ranges: list[PageRange] = Field(
        default_factory=list,
        description="All page ranges containing long-term incentive plan or "
                    "share-based payment information. Empty if none found.",
    )


def pages_to_markdown(pages: list[PageText]) -> str:
    return "\n\n".join(f"--- Page {p.number} ---\n{p.text.strip()}" for p in pages)


# ============================================================================
# Stage 1 -- keyword scoring
# ============================================================================

def _compile_terms(language: str, keywords: dict | None = None
                   ) -> list[tuple[re.Pattern, str, int]]:
    """Word-boundary regexes for the EN list plus the report's language list."""
    terms: dict[str, int] = {}
    for lang in ("EN", *(language or "EN").upper().split("+")):
        for term, weight in (keywords or _KEYWORDS).get(lang, []):
            terms[term] = max(weight, terms.get(term, 0))
    compiled = []
    for term, weight in terms.items():
        pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
        compiled.append((pattern, term, weight))
    return compiled


def score_pages(
    pages: list[PageText],
    language: str,
    bookmarks: list[tuple[int, str, int]],
    keywords: dict | None = None,
    toc_patterns: list[str] | None = None,
) -> tuple[dict[int, int], dict[str, int]]:
    """Keyword score per page plus total hit counts per term."""
    compiled = _compile_terms(language, keywords)
    scores: dict[int, int] = {}
    hits: dict[str, int] = {}

    for page in pages:
        text = page.text
        score = 0
        for pattern, term, weight in compiled:
            n = len(pattern.findall(text))
            if n:
                score += weight * min(n, 3)  # cap so one term cannot dominate
                hits[term] = hits.get(term, 0) + n
        if score:
            scores[page.number] = score

    # Bookmark boost: pages under a matching outline entry get a bonus.
    total = len(pages)
    for i, (_lvl, title, start) in enumerate(bookmarks):
        t = title.lower()
        if not any(p in t for p in (toc_patterns or _TOC_PATTERNS)):
            continue
        end = total
        for _lvl2, _t2, next_start in bookmarks[i + 1:]:
            if next_start > start:
                end = min(end, next_start - 1)
                break
        end = min(end, start + 15)  # never boost an unbounded tail
        for pno in range(max(start, 1), end + 1):
            scores[pno] = scores.get(pno, 0) + BOOKMARK_BOOST

    return scores, hits


def _pages_to_ranges(page_numbers: list[int], total_pages: int) -> list[tuple[int, int]]:
    """Pad, merge and return contiguous (start, end) ranges."""
    if not page_numbers:
        return []
    padded: set[int] = set()
    for p in page_numbers:
        for q in range(p - NEIGHBOR_PAD, p + NEIGHBOR_PAD + 1):
            if 1 <= q <= total_pages:
                padded.add(q)
    ordered = sorted(padded)
    ranges: list[tuple[int, int]] = []
    start = prev = ordered[0]
    for p in ordered[1:]:
        if p - prev <= MERGE_GAP + 1:
            prev = p
        else:
            ranges.append((start, prev))
            start = prev = p
    ranges.append((start, prev))
    return ranges


def select_by_keywords(
    pages: list[PageText],
    language: str,
    bookmarks: list[tuple[int, str, int]],
    keywords: dict | None = None,
    toc_patterns: list[str] | None = None,
) -> tuple[list[tuple[int, int]], SelectionMeta]:
    """Stage 1. Returns ([], meta) when the scoring is not confident."""
    scores, hits = score_pages(pages, language, bookmarks, keywords, toc_patterns)
    selected = sorted(p for p, s in scores.items() if s >= SCORE_THRESHOLD)

    # If far too many pages qualify, keep the strongest ones.
    if len(selected) > MAX_SELECTED_PAGES:
        top = sorted(selected, key=lambda p: -scores[p])[:MAX_SELECTED_PAGES]
        selected = sorted(top)

    strong_hit = any(s >= SCORE_THRESHOLD + 2 for p, s in scores.items())
    confident = len(selected) >= MIN_CONFIDENT_PAGES and strong_hit

    meta = SelectionMeta(
        method="keyword",
        total_pages=len(pages),
        selected_pages=selected,
        page_scores={p: scores[p] for p in selected},
        keyword_hits=hits,
        language=(language or "EN").upper(),
    )
    if not confident:
        meta.notes = (f"low confidence: {len(selected)} page(s) >= {SCORE_THRESHOLD}, "
                      f"strong_hit={strong_hit}")
        return [], meta

    meta.ranges = _pages_to_ranges(selected, len(pages))
    return meta.ranges, meta


# ============================================================================
# Stage 2 -- LLM locator
# ============================================================================

_LOCATOR_INSTRUCTION = """You locate sections inside a company's annual report.

You receive a per-page digest of the report (page number + the first
characters of each page). Identify EVERY page range that contains information
about long-term incentive plans (LTIP), share-based payments, executive
remuneration, or employee share/option programs. Target sections:
1. Remuneration report / directors' remuneration / compensation report
2. Share-based payments note in the financial statements (IFRS 2)
3. Corporate governance sections describing incentive plans

Return page ranges generously enough to include whole sections, but do not
return unrelated ranges. The report may be in any European language."""


# ============================================================================
# Assembly
# ============================================================================

def build_sections_text(
    pages: list[PageText],
    ranges: list[tuple[int, int]],
    page_scores: Optional[dict[int, int]] = None,
) -> str:
    """Join the selected page ranges, trimming lowest-score pages over budget."""
    by_number = {p.number: p for p in pages}
    selected: list[PageText] = []
    for start, end in ranges:
        for pno in range(start, end + 1):
            if pno in by_number:
                selected.append(by_number[pno])

    text = pages_to_markdown(selected)
    if len(text) > MAX_SECTION_CHARS and page_scores:
        # Drop the weakest pages until the text fits.
        # (The handover rebuilt the whole text after each dropped page, quadratic on a
        # 1,000-page report; this keeps a running length and gives the same result:
        # pages_to_markdown is the page blocks joined by two newlines.)
        keep = sorted(selected, key=lambda p: page_scores.get(p.number, 0))
        sizes = [len(f"--- Page {p.number} ---\n{p.text.strip()}") for p in keep]
        length = sum(sizes) + 2 * (len(keep) - 1)
        drop = 0
        while drop < len(keep) and length > MAX_SECTION_CHARS:
            left = len(keep) - drop
            length -= sizes[drop] + (2 if left > 1 else 0)
            drop += 1
        keep = keep[drop:]
        text = pages_to_markdown(sorted(keep, key=lambda p: p.number))
    return text[:MAX_SECTION_CHARS]


# ============================================================================
# This repo: profiles, language, reading, locator, entry point
# ============================================================================

@dataclass(frozen=True)
class Profile:
    """What the page finder looks for. LTI_PROFILE is the handover's; sti_sections has
    the STI one."""
    name: str                       # "lti": cache/lti/<key>/, ltipages_*.json
    keywords: dict                  # {language: [(term, weight), ...]}
    toc_patterns: list              # bookmark titles worth a boost
    locator_instruction: str        # the stage 2 system instruction
    locator_task: str               # its models task


LTI_PROFILE = Profile("lti", _KEYWORDS, _TOC_PATTERNS, _LOCATOR_INSTRUCTION, "lti_pages")

# Keyword languages per country (ISO 3166 alpha-2). EN is always added (score_pages).
COUNTRY_LANGUAGE = {
    "AT": "DE", "DE": "DE", "LI": "DE", "CH": "DE+FR", "FR": "FR", "MC": "FR",
    "BE": "FR+NL", "LU": "FR+DE", "NL": "NL", "SE": "SV", "DK": "DA", "NO": "NB",
    "IS": "DA", "FI": "FI+SV", "ES": "ES", "IT": "IT", "PT": "PT", "PL": "PL",
    "TR": "TR", "RO": "RO", "CZ": "CS", "HU": "HU",
}


def language_for(country: str | None) -> str:
    return COUNTRY_LANGUAGE.get((country or "").upper(), "EN")


def read_report(path: Path, fmt: str):
    """(pages, bookmarks, report key): pages through this repo's readers, the same text
    and cache pay_roles uses; bookmarks from a PDF's outline."""
    from .pay_roles import read_origin
    origin, key = read_origin({"path": str(path), "format": fmt})
    return list(origin.pages), (extract_bookmarks(path) if fmt == "pdf" else []), key


def extract_bookmarks(pdf_path: str | Path) -> list[tuple[int, str, int]]:
    """Return the PDF outline as (level, title, 1-based page) tuples (handover code)."""
    import fitz

    try:
        doc = fitz.open(str(pdf_path))
        try:
            return [(lvl, title, page) for lvl, title, page in doc.get_toc(simple=True)]
        finally:
            doc.close()
    except Exception as exc:
        logger.debug("No bookmarks for %s: %s", pdf_path, exc)
        return []


def digest(pages: list) -> str:
    """The per-page digest the locator reads: page number and its first 250 characters."""
    return "\n".join(f"[p{p.number}] " + re.sub(r"\s+", " ", p.text).strip()[:250]
                     for p in pages)


def select_by_llm(pages: list, company: str, language: str,
                  profile: Profile = LTI_PROFILE) -> tuple[list[tuple[int, int]], str]:
    """Stage 2: one AI call over a compact per-page digest. Returns (ranges, note).
    Cached by the prompt and digest, as the other AI answers are."""
    prompt = (f"Company: {company}\nReport language: {language}\n"
              f"Total pages: {len(pages)}\n\nPer-page digest:\n{digest(pages)}")
    key = hashlib.sha1((profile.locator_instruction + prompt).encode()).hexdigest()[:16]
    path = CACHE_DIR / f"{profile.name}pages_{key}.json"
    result = None
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if models.reusable(saved.get("model"), profile.locator_task):
            result = SectionRanges.model_validate(saved["ranges"])
    if result is None:
        try:
            result, route = models.ask(profile.locator_task, profile.locator_instruction,
                                       prompt, SectionRanges,
                                       check=lambda r: None if r.ranges else "no pages picked")
        except Exception as exc:  # noqa: BLE001 - the whole report is read instead
            logger.error("LLM locator failed: %s", exc)
            return [], f"llm locator error: {exc}"
        CACHE_DIR.mkdir(exist_ok=True)
        path.write_text(json.dumps({"model": route.model, "route": route.meta(),
                                    "ranges": result.model_dump()}, ensure_ascii=False),
                        encoding="utf-8")

    total = len(pages)
    ranges: list[tuple[int, int]] = []
    for r in result.ranges:
        start = max(1, min(r.start_page, total))
        end = max(start, min(r.end_page, total))
        ranges.append((start, end))
    ranges.sort()

    # Merge overlaps and enforce the page cap (handover code).
    merged: list[tuple[int, int]] = []
    for start, end in ranges:
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    kept: list[tuple[int, int]] = []
    budget = MAX_SELECTED_PAGES
    for start, end in merged:
        size = end - start + 1
        if size >= budget:
            kept.append((start, start + budget - 1))
            budget = 0
            break
        kept.append((start, end))
        budget -= size
    note = "; ".join(f"p{r.start_page}-{r.end_page}: {r.section_type}" for r in result.ranges)
    return kept, note


def select_sections(pages: list, language: str = "EN", company: str = "",
                    bookmarks: list | None = None, use_llm_fallback: bool = True,
                    profile: Profile = LTI_PROFILE) -> tuple[Optional[str], SelectionMeta]:
    """The three stages on pages already read (handover find_lti_sections, minus the
    reading). Returns (sections_text, meta); text None when the pages hold no text."""
    bookmarks = bookmarks or []
    if not pages or sum(len(p.text.strip()) for p in pages) < 200:
        meta = SelectionMeta(method="none", total_pages=len(pages),
                             language=(language or "EN").upper(),
                             notes="no extractable text")
        return None, meta

    # Stage 1: keyword scoring
    ranges, meta = select_by_keywords(pages, language, bookmarks, profile.keywords,
                                      profile.toc_patterns)

    # Stage 2: LLM locator
    if not ranges and use_llm_fallback:
        llm_ranges, note = select_by_llm(pages, company, language, profile)
        if not llm_ranges and note:     # kept for the audit (the handover dropped it)
            meta.notes = (meta.notes + " | " if meta.notes else "") + f"llm: {note}"
        if llm_ranges:
            meta.method = "llm"
            meta.ranges = llm_ranges
            meta.selected_pages = [p for s, e in llm_ranges for p in range(s, e + 1)]
            meta.notes = (meta.notes + " | " if meta.notes else "") + f"llm: {note}"
            ranges = llm_ranges

    # Stage 3: full document
    if not ranges:
        meta.method = "full"
        meta.ranges = [(1, len(pages))]
        meta.selected_pages = [p.number for p in pages]
        meta.notes = (meta.notes + " | " if meta.notes else "") + "fell back to full text"
        ranges = meta.ranges

    return build_sections_text(pages, ranges, meta.page_scores), meta


def find_sections(path: str | Path, fmt: str, company: str = "", country: str = "",
                  use_llm_fallback: bool = True, profile: Profile = LTI_PROFILE,
                  whole: bool = False) -> tuple[Optional[str], SelectionMeta, str]:
    """Read one report and select its pages for `profile`. `whole`: send the whole
    report (method "whole") when it fits in MAX_SECTION_CHARS, as the handover's
    remuneration pipeline did; a longer one has its pages selected. Returns
    (sections_text, meta, report key); the selection is written to
    cache/<profile.name>/<report key>/ for auditing."""
    path = Path(path)
    pages, bookmarks, key = read_report(path, fmt)
    text = meta = None
    if whole and pages and sum(len(p.text.strip()) for p in pages) >= 200:
        full = pages_to_markdown(pages)
        if len(full) <= MAX_SECTION_CHARS:
            text = full
            meta = SelectionMeta(method="whole", total_pages=len(pages),
                                 selected_pages=[p.number for p in pages],
                                 ranges=[(pages[0].number, pages[-1].number)],
                                 language=language_for(country))
    if meta is None:
        text, meta = select_sections(pages, language_for(country), company, bookmarks,
                                     use_llm_fallback, profile)
    audit = CACHE_DIR / profile.name / key
    audit.mkdir(parents=True, exist_ok=True)
    (audit / "selection.json").write_text(
        json.dumps(meta.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    if text is not None:
        (audit / "sections.md").write_text(text, encoding="utf-8")
    return text, meta, key


def find_lti_sections(path: str | Path, fmt: str, company: str = "", country: str = "",
                      use_llm_fallback: bool = True
                      ) -> tuple[Optional[str], SelectionMeta, str]:
    """Read one annual report and select its LTI pages (find_sections, LTI profile)."""
    return find_sections(path, fmt, company, country, use_llm_fallback, LTI_PROFILE)
