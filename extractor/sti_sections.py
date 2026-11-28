"""STI pages of a report: the remuneration report whole, an annual report by page finder.

The handover's remuneration pipeline (main_remuneration.py) sent the whole remuneration
report. That stays: a remuneration report of up to MAX_SECTION_CHARS goes whole (method
"whole"). An annual report, used when there is no remuneration report, goes through the
LTI page finder (lti_sections) with the STI profile below: the keyword table, bookmark
patterns and locator instruction for short-term incentives.

The handover had no STI keyword table; this one is new (29 Nov 2026), in the LTI table's
form and languages: weight 3 = strong STI signal, 2 = medium, 1 = supporting. The EN list
is always active (lti_sections.score_pages), like the LTI one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .lti_sections import Profile, SelectionMeta, find_sections

_STI_KEYWORDS: dict[str, list[tuple[str, int]]] = {
    "EN": [
        ("short-term incentive", 3), ("short term incentive", 3), ("sti", 3),
        ("annual bonus", 3), ("annual incentive", 3), ("bonus plan", 3),
        ("short-term variable", 3), ("annual variable", 3), ("bonus scheme", 3),
        ("variable remuneration", 2), ("variable pay", 2), ("variable compensation", 2),
        ("target bonus", 2), ("maximum bonus", 2), ("bonus opportunity", 2),
        ("deferred bonus", 2), ("performance-related pay", 2), ("bonus", 1),
        ("remuneration report", 2), ("remuneration policy", 2),
        ("directors' remuneration", 2), ("compensation report", 2),
        ("remuneration committee", 1), ("payout", 1), ("achievement", 1),
        ("malus", 1), ("clawback", 1),
    ],
    "DE": [
        ("kurzfristige variable vergütung", 3), ("kurzfristige variable", 3),
        ("jahresbonus", 3), ("tantieme", 3), ("einjährige variable vergütung", 3),
        ("variable vergütung", 2), ("erfolgsabhängige vergütung", 2), ("zielerreichung", 2),
        ("zielbonus", 2), ("vergütungsbericht", 2), ("vorstandsvergütung", 2),
    ],
    "FR": [
        ("rémunération variable annuelle", 3), ("part variable", 3), ("bonus annuel", 3),
        ("rémunération variable court terme", 3), ("rémunération variable", 2),
        ("critères de performance", 2), ("rapport sur la rémunération", 2),
        ("politique de rémunération", 2),
    ],
    "SV": [
        ("kortsiktig rörlig ersättning", 3), ("rörlig kontant ersättning", 3),
        ("rörlig ersättning", 3), ("årlig bonus", 3), ("rörlig lön", 2),
        ("ersättningsrapport", 2), ("ersättningsriktlinjer", 2),
    ],
    "DA": [
        ("kortsigtet incitament", 3), ("årlig bonus", 3), ("kontant bonus", 3),
        ("variabel løn", 2), ("variabelt vederlag", 2), ("vederlagsrapport", 2),
        ("vederlagspolitik", 2),
    ],
    "NB": [
        ("kortsiktig insentiv", 3), ("årlig bonus", 3), ("bonusordning", 3),
        ("variabel godtgjørelse", 2), ("variabel lønn", 2), ("godtgjørelsesrapport", 2),
        ("lederlønnserklæring", 2),
    ],
    "NL": [
        ("kortetermijnbeloning", 3), ("korte termijn variabele beloning", 3),
        ("jaarlijkse bonus", 3), ("variabele beloning", 2), ("variabele bezoldiging", 2),
        ("remuneratierapport", 2), ("remuneratieverslag", 2), ("bezoldigingsverslag", 2),
    ],
    "FI": [
        ("lyhyen aikavälin kannustin", 3), ("lyhyen aikavälin palkkio", 3),
        ("tulospalkkio", 3), ("vuosibonus", 3), ("muuttuva palkitseminen", 2),
        ("palkitsemisraportti", 2), ("palkitsemispolitiikka", 2),
    ],
    "ES": [
        ("retribución variable anual", 3), ("retribución variable a corto plazo", 3),
        ("bonus anual", 3), ("retribución variable", 2),
        ("informe anual sobre remuneraciones", 2), ("informe de remuneraciones", 2),
    ],
    "IT": [
        ("retribuzione variabile di breve termine", 3), ("incentivo di breve termine", 3),
        ("mbo", 3), ("bonus annuale", 3), ("componente variabile", 2),
        ("relazione sulla remunerazione", 2), ("politica di remunerazione", 2),
    ],
    "PL": [
        ("premia roczna", 3), ("wynagrodzenie zmienne", 2), ("premia", 2),
        ("sprawozdanie o wynagrodzeniach", 2),
    ],
    "PT": [
        ("remuneração variável anual", 3), ("prémio anual", 3), ("remuneração variável", 2),
        ("relatório de remunerações", 2),
    ],
    "TR": [
        ("yıllık prim", 3), ("değişken ücret", 2), ("prim", 1),
    ],
    "RO": [
        ("bonus anual", 3), ("remunerație variabilă", 2), ("remuneratie variabila", 2),
    ],
    "CS": [
        ("roční bonus", 3), ("pohyblivá složka odměny", 2), ("odměňování", 1),
    ],
    "HU": [
        ("éves bónusz", 3), ("változó javadalmazás", 2), ("javadalmazási", 1),
    ],
}

_STI_TOC_PATTERNS = [
    "remuneration", "compensation", "bonus", "short-term incentive", "short term incentive",
    "variable", "vergütung", "rémunération", "ersättning", "vederlag", "godtgjørelse",
    "bezoldiging", "remuneratie", "palkitseminen", "remuneración", "retribución",
    "remunerazione", "remuneração", "wynagrodzen", "ücret",
]

_STI_LOCATOR_INSTRUCTION = """You locate sections inside a company's annual report.

You receive a per-page digest of the report (page number + the first
characters of each page). Identify EVERY page range that contains information
about short-term incentives (STI): the annual bonus or annual variable pay of
the executives, its performance criteria, weights, targets and outcomes.
Target sections:
1. Remuneration report / directors' remuneration / compensation report
2. Remuneration policy or guidelines describing variable pay
3. Notes on executive or key management remuneration (bonus amounts)

Return page ranges generously enough to include whole sections, but do not
return unrelated ranges. The report may be in any European language."""

STI_PROFILE = Profile("sti", _STI_KEYWORDS, _STI_TOC_PATTERNS, _STI_LOCATOR_INSTRUCTION,
                      "sti_pages")


def find_sti_sections(path: str | Path, fmt: str, company: str = "", country: str = "",
                      source: str = "remuneration", use_llm_fallback: bool = True
                      ) -> tuple[Optional[str], SelectionMeta, str]:
    """A remuneration report whole (or by page finder when longer than the cap), an
    annual report by page finder. Returns (text, meta, report key); audit files in
    cache/sti/<report key>/."""
    return find_sections(path, fmt, company, country, use_llm_fallback, STI_PROFILE,
                         whole=(source == "remuneration"))
