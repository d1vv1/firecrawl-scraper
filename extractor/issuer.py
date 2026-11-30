"""Is a report by the company itself? The report's own legal name against every name the
company is known by: the input name, its LEI record's legal name and the record's other
names (GLEIF keeps previous legal names: OPS Italia's report as "EEMS Italia S.p.A.").

A report by a different issuer is not the company's, also when it shares a word with it:
a financing vehicle (ABB Finance B.V. for ABB Ltd, Telefónica Emisiones for Telefónica),
a subsidiary (Lufthansa Technik, Caltagirone Editore, Alumil Rom Industry), a foundation
(the dsm-firmenich Progress Foundation) or another company altogether (Nemak for Emak,
Centrica for Centric, Bestway for ITWAY). Spellings of the company's own name are its
own: legal forms, translations of Greek names, a word written together ("AbitareIn"),
an abbreviation in brackets ("Bayerische Motoren Werke AG (BMW AG)") or its initials
("Skandinaviska Enskilda Banken" for SEB)."""

from __future__ import annotations

import re

from .config import fold

# ELOT 743 transliteration, enough to compare Greek legal names with their Latin forms.
_GREEK = str.maketrans({
    "α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i", "θ": "th",
    "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o", "π": "p",
    "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y", "φ": "f", "χ": "ch", "ψ": "ps",
    "ω": "o"})

# Legal forms and words that only say "company" (in the languages of the company list),
# plus generic words that don't tell a company from its own longer name. Not "holding":
# Jinhui Holdings is the parent of Jinhui Shipping and Transportation, another issuer.
NOISE = {
    # legal forms
    "ab", "ag", "as", "asa", "nv", "bv", "sa", "se", "spa", "plc", "ltd", "limited", "oyj",
    "oy", "abp", "gmbh", "kgaa", "inc", "corp", "llc", "publ", "aktiengesellschaft",
    "aktiebolag", "aktiebolaget", "allmennaksjeselskap", "aksjeselskap", "aktieselskab",
    "aktieselskabet", "osakeyhtio", "sgps", "sarl", "srl", "sas", "sab", "cv", "jsc", "ae",
    "aebe", "aeve", "abee", "abeea", "aeba", "sae", "kon", "koninklijke", "royal", "naamloze",
    "vennootschap", "societe", "societa", "sociedad", "sociedade", "anonyme", "anonima",
    "anonimo", "anonimi", "anonymi", "anonymos", "anonymous", "azioni", "per", "public",
    "reit", "socimi", "benefit", "ord", "na", "on", "inh", "vna", "vzo", "st",
    # "company", "holding", "group" in the company list's languages
    "company", "corporation", "compagnie", "compania", "companhia", "kompagni", "kompaniet",
    "etaireia", "etairia", "symmetochon", "group", "groupe", "gruppe", "gruppo", "grupo",
    "groep", "the", "and", "und", "et", "e", "y", "kai", "di", "de",
    "del", "della", "of", "in", "international", "subsidiaries", "det",
    # words of a Greek legal name in a Latin spelling (Jumbo "Anonimi Emporiki Etaireia")
    "emporiki", "viomichaniki", "biomichaniki", "trading", "industrial", "commercial",
    "services", "industry", "industries", "enterprises", "entreprises", "aannemingsmaatschappij",
}

# Words of a name that make it another entity than the company that bears the rest of it.
OTHER_ENTITY = {
    "finance", "financing", "funding", "emisiones", "emissions", "issuer", "treasury",
    "obg", "covered", "foundation", "stiftung", "fondation", "fondazione", "fundacion",
    "technik", "editore", "rom", "romania", "bg", "bulgaria", "cyprus", "serbia",
    "bank", "asset", "management",
}


SAME, VARIANT, OTHER = "same", "variant", "other"


def _clean(name: str) -> str:
    """The name without what is in brackets and what follows its first comma
    ("Merlin Properties SOCIMI, S.A. and Subsidiaries"; "Epigenomics AG, Heidelberg")."""
    name = re.sub(r"\([^)]*\)", " ", name or "")
    return name.split(",")[0]


def _latin(name: str) -> str:
    return fold(name).translate(_GREEK)


_NOISE = {fold(w) for w in NOISE}          # "naamloze" folds to "namloze"
_OTHER_ENTITY = {fold(w) for w in OTHER_ENTITY}
# what a name's own word can end with ("MelhusBanken"; "Samhällsbyggnadsbolaget")
_SUFFIXES = ("banken", "bank", "et", "en")


def words(name: str | None) -> list[str]:
    """The distinctive words of a name, in order: 'Bayerische Motoren Werke
    Aktiengesellschaft (BMW AG)' -> ['bayerische', 'motoren', 'werke']."""
    text = _latin(_clean(name or "")).replace("&", " and ")
    for _ in range(3):                                   # "a.e." -> "ae"; "f.i.l.a" -> "fila"
        text = re.sub(r"(?<=\b[a-z])\.(?=[a-z]\b)", "", text)
    return [w for w in re.findall(r"[a-z0-9]+", text) if w not in _NOISE and len(w) > 1]


def named_in(text: str | None, names: list[str | None]) -> bool:
    """Does a document's text name the company: every distinctive word of one of its
    names appears in it ("Erste Group Bank AG" on Erste's Vergütungsbericht; not "C
    Capital Holdings" on Capital Power's annual report). True when there is nothing to
    compare: no text, or no name with a distinctive word."""
    known = [w for w in (words(n) for n in names if n) if w]
    if not known or not (text or "").strip():
        return True
    body = _latin(text).replace("&", " and ")
    for _ in range(3):
        body = re.sub(r"(?<=\b[a-z])\.(?=[a-z]\b)", "", body)
    have = set(re.findall(r"[a-z0-9]+", body))
    squashed = re.sub(r"[^a-z0-9]", "", body)
    return any(set(w) <= have or "".join(w) in squashed for w in known)


def _letters(name: str) -> str:
    """All the letters and digits of a name ("Abitare In S.p.A." -> "abitareinspa")."""
    return re.sub(r"[^a-z0-9]", "", _latin(_clean(name)))


def _non_latin(name: str) -> bool:
    return bool(re.search(r"[Ͱ-ϿЀ-ӿ]", name or ""))


def _own_word(w: str, vocab: set[str], spelled: list[str]) -> bool:
    """A word of the company's names, one of them written together ("abitarein"), or one
    of them with a suffix ("melhusbanken")."""
    if w in vocab or (len(w) >= 4 and any(w in s for s in spelled)):
        return True
    return any(w.endswith(x) and w[:-len(x)] in vocab and len(w) - len(x) >= 5 for x in _SUFFIXES)


def _stem(w: str, vocab: set[str]) -> str:
    """The company's word a report's word is ("samhallsbyggnadsbolaget" -> "..bolag")."""
    return next((v for v in vocab if len(v) >= 5 and any(w == v + x for x in _SUFFIXES)), w)


def _stems(name: str) -> set[str]:
    return {w for w in words(name) if len(w) > 2}


def match(report_name: str | None, names: list[str | None]) -> str:
    """SAME when the report's legal name is one of the company's names, VARIANT when it
    is a longer form of one, their initials or a Greek name's translation (Brøndby's
    "BRØNDBYERNES I.F. FODBOLD A/S", SEB's "Skandinaviska Enskilda Banken": the company,
    unless the report's country says otherwise), OTHER for another entity. SAME when
    there is nothing to compare."""
    report = words(report_name)
    known = [n for n in names if n and words(n)]
    if not report or not known:
        return SAME
    vocab = {w for n in known for w in words(n)}
    spelled = [_letters(n) for n in known]
    extra = [w for w in report if not _own_word(w, vocab, spelled)]
    if not extra:
        return SAME
    if any(w in _OTHER_ENTITY for w in extra):
        return OTHER
    if any(_stem(report[0], vocab) in _stems(n) and _stems(n) <= {_stem(w, vocab) for w in report}
           for n in known):
        return VARIANT                       # the whole name first, and more: "EVS Broadcast Equipment"
    if len(report) >= 3 and "".join(w[0] for w in report) in vocab:
        return VARIANT                       # initials: SEB
    if any(_non_latin(n) and words(n)[0] == report[0] for n in known):
        return VARIANT                       # "Mevaco Metallurgical ..." for "MEVACO ΜΕΤΑΛΛΟΥΡΓΙΚΗ ..."
    if _renamed(report, known, vocab, spelled):
        return VARIANT                       # the former name with a word of the new one
    return OTHER


def _renamed(report: list[str], known: list[str], vocab: set[str], spelled: list[str]) -> bool:
    """The report opens with the first two words of one of the company's names and has
    another of its words: Euronext Athens's report as "HELLENIC EXCHANGES-ATHENS STOCK
    EXCHANGE S.A." (former name "Hellenic Exchanges S.A. Holding ..."), but not "Great
    Southern Development Commission" for Great Southern Copper."""
    if len(report) < 3:
        return False
    lead = [_stem(w, vocab) for w in report[:2]]
    for n in known:
        name = words(n)
        stems = {_stem(w, vocab) for w in name}
        if len(name) >= 2 and [_stem(w, vocab) for w in name[:2]] == lead and any(
                _own_word(w, vocab, spelled) and _stem(w, vocab) not in stems for w in report[2:]):
            return True
    return False
