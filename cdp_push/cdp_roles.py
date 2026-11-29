"""CDP's role matching, as its upload wizard does it, so publish-cdp names roles the same way.

A port of `findBestMatchWithBoosts` (Allshares-Centralized-Data-Hub
`ingestion/src/modules/role/utils/roleMatchingUtils.ts`) for the context publish-cdp has:
no department column, the company's sector as the industry, no declared levels. The
taxonomy (`data/cdp_role_taxonomy.json`) and the expected answers
(`tests/fixtures/cdp_role_matches.json`) are exported from CDP's own TypeScript by
`tools/export_cdp_roles.mjs`; `tests/test_extract_cdp_roles.py` holds this port to every
one of those answers. Rerun the export when CDP changes its taxonomy or matcher.

The wizard auto-accepts a suggestion whose base confidence (before context boosts) is at
least `AUTO_ACCEPT` (0.8, CONFIDENCE_HIGH); anything lower waits for a person. Regular
expressions use ASCII `\\b`/`\\w`, as JavaScript does.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

STOP_WORDS = frozenset({"of", "the", "a", "an", "and", "or", "for", "in", "to", "at", "by",
                        "with"})
GRADE_WORDS = frozenset({
    "director", "manager", "associate", "analyst", "consultant", "partner", "head",
    "officer", "specialist", "lead", "controller", "accountant", "engineer",
    "assistant", "executive", "president", "vp", "coordinator", "advisor", "adviser",
    "administrator", "supervisor", "principal", "counsel", "auditor", "chief"})
GRADE_MODIFIERS = frozenset({"managing", "senior", "junior", "deputy", "vice", "assistant",
                             "associate", "principal", "chief", "head", "lead", "executive"})
RANK_WORDS = frozenset({"director", "manager", "associate", "analyst", "consultant",
                        "specialist", "officer", "head", "lead", "partner", "principal",
                        "advisor", "adviser", "vp"})
CSUITE_ABBREVIATIONS = frozenset({"ceo", "cfo", "coo", "cto", "cio", "cmo", "cco", "cpo", "cso",
                                  "cdo", "chro", "clo", "cro", "cao", "ciso", "cgo"})
COMPOUND_GRADE_PARTS = frozenset({"president", "evp", "svp", "director", "managing director",
                                  "executive director", "board member", "member board",
                                  "secretary"})
VP_FORMS = {"vice president": "VP", "vp": "VP", "senior vice president": "SVP", "svp": "SVP",
            "executive vice president": "EVP", "evp": "EVP"}
AMBIGUOUS_ABBREVIATIONS = {
    "cco": ("Chief Commercial Officer", "Chief Compliance Officer",
            "Chief Communications Officer"),
    "cpo": ("Chief Product Officer", "Chief Human Resources Officer"),
    "cio": ("Chief Information Officer", "Chief Investment Officer"),
    "cso": ("Chief Sales Officer", "Chief Strategy Officer"),
    "cdo": ("Chief Data Officer",),
}
INDUSTRY_BOOST = 0.10
MAX_BOOST = 0.20
MAX_CONFIDENCE = 1.0
HEAD_GRADE_PENALTY = 0.10
EXTRA_GRADE_PENALTY = 0.05
GRADE_ONLY_CAP = 0.75

_A = re.ASCII
_SPLIT_COMPOUND = re.compile(r"\s+and\s+|\s+&\s+|,|\s*/\s*", re.I)
_SPLIT_CEO = re.compile(r"\s+and\s+|\s+&\s+|,|;|\s*/\s*", re.I)
_CHIEF_OFFICER = re.compile(r"\bchief\b.*\bofficer\b", _A)
_CEO_PART = re.compile(r"\b(ceo|chief executive officer)\b", re.I | _A)
_NOT_A_UNIT = re.compile(
    r"\b(founder|co-founder|chair\w*|board|director|member|executive|president|group|company"
    r"|global|plc|inc|ab|oyj|asa|ltd|deputy|interim|acting)\b", re.I | _A)
_TENURE_PREFIX = re.compile(r"^\s*(former|interim|acting|ex-|ex\s)\s*", re.I)
_LADDER_STEP = re.compile(
    r"\b(engineer|developer|analyst|specialist|consultant|designer|scientist|technician"
    r"|associate|manager)\s+(?:i{1,3}|iv|[1-9])(?=\s|,|$)", re.I | _A)


@dataclass(frozen=True)
class Role:
    id: str
    name: str
    tier1: str
    titles: tuple[str, ...]


@dataclass(frozen=True)
class Match:
    id: str
    confidence: float
    base_confidence: float


@dataclass(frozen=True)
class Taxonomy:
    roles: tuple[Role, ...]
    aligned: dict[str, tuple[str, ...]]
    auto_accept: float
    cdp_commit: str
    known_titles: frozenset[str]

    def by_id(self, role_id: str) -> Role | None:
        return next((r for r in self.roles if r.id == role_id), None)

    def by_name(self, name: str) -> Role | None:
        return next((r for r in self.roles if r.name == name), None)


@cache
def taxonomy() -> Taxonomy:
    data = json.loads((Path(__file__).parent / "cdp_role_taxonomy.json").read_text(
        encoding="utf-8"))
    roles = tuple(Role(e["id"], e["name"], e["tier1"], tuple(e["representativeTitles"]))
                  for e in data["entries"])
    known = frozenset(clean_title(t) for r in roles for t in (r.name, *r.titles))
    return Taxonomy(roles, {k: tuple(v) for k, v in data["aligned_departments"].items()},
                    float(data["auto_accept"]), data["cdp_commit"], known)


# --- text -----------------------------------------------------------------------------

def _remove_stop_words(role: str) -> str:
    if not role:
        return ""
    return " ".join(w for w in re.split(r"\s+", role) if w.lower() not in STOP_WORDS)


@cache
def clean_title(value: str) -> str:
    """Lowercase, drop brackets and commas, collapse whitespace, remove stop words."""
    text = re.sub(r"\s+", " ", re.sub(r"[()\[\],]", " ", value.lower())).strip()
    return _remove_stop_words(text)


def _words(cleaned: str) -> list[str]:
    return cleaned.split(" ")


@cache
def _is_grade_only(cleaned: str) -> bool:
    words = [w for w in _words(cleaned) if w]
    if not words or "chief" in words or "managing" in words:
        return False
    vice_president = "vice" in words and "president" in words
    all_rank = all(w in RANK_WORDS or w in GRADE_MODIFIERS or (vice_president and w == "president")
                   for w in words)
    return all_rank and (vice_president or any(w in RANK_WORDS for w in words))


def _head_grade(cleaned: str) -> str:
    grades = [w for w in _words(cleaned) if w in GRADE_WORDS]
    return grades[-1] if grades else ""


def is_csuite_title(title: str) -> bool:
    """A C-suite title: any "Chief ... Officer", or a C-suite abbreviation (CEO, CHRO, ...)."""
    return _is_csuite_part(title)


def _is_csuite_part(part: str) -> bool:
    c = clean_title(part)
    return bool(_CHIEF_OFFICER.search(c)) or any(w in CSUITE_ABBREVIATIONS for w in _words(c))


def _strip_tenure_prefix(value: str) -> str:
    m = _TENURE_PREFIX.match(value)
    return value[m.end():] if m else value


def normalize_title_forms(title: str) -> str:
    if clean_title(title) in taxonomy().known_titles:
        return title.strip()
    t = _LADDER_STEP.sub(r"\1", title)
    t = re.sub(r"\s*\(\d\)", "", t, flags=_A)
    t = re.sub(r"\s*-\s*medior\b", "", t, flags=re.I | _A)
    t = re.sub(r"\b(?:full[- ]?stack|front[- ]?end|back[- ]?end)\s+(?:engineer|developer)\b",
               "Software Engineer", t, flags=re.I | _A)
    t = re.sub(r"\b(?:engineer|developer),?\s+software\b", "Software Engineer", t,
               flags=re.I | _A)
    t = re.sub(r"\bsoftware developer\b", "Software Engineer", t, flags=re.I | _A)
    return re.sub(r"\s+", " ", t).strip()


# --- scoring --------------------------------------------------------------------------

def _base_match(role_lower: str, role: Role) -> tuple[float, int, str]:
    """(confidence, exact tier, matched text) of one title against one taxonomy role."""
    role_norm = clean_title(role_lower)
    name_norm = clean_title(role.name)
    if name_norm == role_norm or role.name.lower() == role_lower:
        return 1.0, 0 if _is_grade_only(name_norm) else 2, name_norm
    for title in role.titles:
        if title.lower() == role_lower or clean_title(title) == role_norm:
            t = clean_title(title)
            return 0.95, 0 if _is_grade_only(t) else 1, t
    best: tuple[float, str] | None = None
    for title in role.titles:
        t = clean_title(title)
        if not t:
            continue
        if t in role_norm or role_norm in t:
            ratio = min(len(role_norm), len(t)) / max(len(role_norm), len(t))
            confidence = 0.70 + (0.25 * ratio)
            if best is None or confidence > best[0]:
                best = (confidence, t)
    if best:
        return best[0], 0, best[1]
    role_words = {w for w in re.split(r"\s+", role_norm) if w}
    overlap: tuple[float, str] | None = None
    for candidate in (role.name, *role.titles):
        c = clean_title(candidate)
        words = [w for w in re.split(r"\s+", c) if w]
        matched = sum(1 for w in words if w in role_words and len(w) >= 2)
        if matched == 0:
            continue
        ratio = matched / max(len(role_words), len(words))
        confidence = 0.60 + (0.35 * ratio)
        if overlap is None or confidence > overlap[0]:
            overlap = (confidence, c)
    if overlap:
        return overlap[0], 0, overlap[1]
    return 0.0, 0, ""


@cache
def _role_words(role: Role) -> frozenset[str]:
    return frozenset(w for t in (role.name, *role.titles) for w in _words(clean_title(t)))


@cache
def _match_single(value: str, industry: str) -> Match:
    tax = taxonomy()
    role_lower = value.lower().strip()
    aligned = tax.aligned.get(industry, ()) if industry else ()
    source = clean_title(role_lower)
    source_head = _head_grade(source)
    source_words = set(_words(source))
    grade_only = _is_grade_only(source)
    scored = []
    for role in tax.roles:
        base, exact, matched = _base_match(role_lower, role)
        if base == 0:
            continue
        industry_boost = INDUSTRY_BOOST if aligned and role.tier1 in aligned else 0
        penalty = 0
        if exact == 0:
            if source_head and source_head not in _role_words(role):
                penalty += HEAD_GRADE_PENALTY
            if any(w in GRADE_MODIFIERS and w not in source_words for w in matched.split(" ")):
                penalty += EXTRA_GRADE_PENALTY
        total = 0 + industry_boost
        if total > MAX_BOOST:
            total = MAX_BOOST
        final = base + total - penalty
        if final > MAX_CONFIDENCE:
            final = MAX_CONFIDENCE
        if grade_only and exact == 0 and final > GRADE_ONLY_CAP:
            final = GRADE_ONLY_CAP
        rank = base + 0 + industry_boost - penalty
        scored.append((role, base, exact, rank, final))
    if not scored:
        return Match("other", 0, 0)
    scored.sort(key=lambda s: (-s[2], -s[3]))
    role, base, exact, _, final = scored[0]
    return Match(role.id, final,
                 min(base, GRADE_ONLY_CAP) if grade_only and exact == 0 else base)


def _compound_primary(title: str) -> list[str] | None:
    parts = [p.strip() for p in _SPLIT_COMPOUND.split(title) if p and p.strip()]
    if len(parts) < 2:
        return None

    def is_grade_part(p: str) -> bool:
        c = clean_title(p)
        return _is_grade_only(c) or c in COMPOUND_GRADE_PARTS

    csuite = [p for p in parts if _is_csuite_part(p)]
    if csuite:
        return csuite
    if not any(is_grade_part(p) for p in parts):
        return None
    primary = [p for p in parts if not is_grade_part(p)
               and any(w in GRADE_WORDS for w in _words(clean_title(p)))]
    return primary or None


def _vp_form(title: str) -> str | None:
    parts = [p.strip() for p in _SPLIT_COMPOUND.split(title) if p and p.strip()]
    return next((VP_FORMS[clean_title(p)] for p in parts if clean_title(p) in VP_FORMS), None)


def _match_with_title_rules(value: str, industry: str) -> Match:
    title = normalize_title_forms(_strip_tenure_prefix(value))
    if clean_title(title) in AMBIGUOUS_ABBREVIATIONS:   # no department to settle it: review
        m = _match_single(title, industry)
        return Match(m.id, min(m.confidence, GRADE_ONLY_CAP),
                     min(m.base_confidence, GRADE_ONLY_CAP))
    primary = _compound_primary(title)
    if primary:
        vp = _vp_form(title)
        tries = ([f"{vp} {p}" for p in primary if not _is_csuite_part(p)] if vp else []) + primary
        results = [_match_single(p, industry) for p in tries]
        return sorted(results, key=lambda r: (-r.confidence, -r.base_confidence))[0]
    return _match_single(title, industry)


def _ceo_scope(title: str) -> str | None:
    if clean_title(title) == "president":
        return "bare-president"
    parts = [p.strip() for p in _SPLIT_CEO.split(title) if p and p.strip()]
    if not any(_CEO_PART.search(p) for p in parts):
        return None
    for p in parts:
        c = clean_title(p)
        if (not _CEO_PART.search(p) and not _is_csuite_part(p) and not _NOT_A_UNIT.search(p)
                and not any(w in GRADE_WORDS or w in GRADE_MODIFIERS for w in _words(c))
                and len(c) > 1):
            return "unit"
    return None


def match_role(title: str, industry: str = "") -> Match:
    """CDP's wizard suggestion for a printed title (findBestMatchWithBoosts), with the
    company's canonical sector as the industry and no department."""
    result = _match_with_title_rules(title, industry)
    tax = taxonomy()
    ceo = tax.by_name("Chief Executive Officer")
    if ceo is None or result.id != ceo.id or not _ceo_scope(_strip_tenure_prefix(title)):
        return result
    target = tax.by_name("Business Unit Executive")   # no department: a unit, for review
    if target is None:
        return result
    capped = min(result.base_confidence, GRADE_ONLY_CAP)
    return Match(target.id, capped, capped)


def accepted_title(title: str | None, industry: str = "") -> str | None:
    """The generic title CDP's wizard would accept without a person: the suggestion's
    taxonomy name when its base confidence reaches the auto-accept tier, else None."""
    if not title or not title.strip():
        return None
    m = match_role(title, industry)
    tax = taxonomy()
    role = tax.by_id(m.id)
    return role.name if role and m.base_confidence >= tax.auto_accept else None
