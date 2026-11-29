"""Find companies' remuneration reports and save them into the local reports folder
(python -m extractor.find_rem_reports).

For each company in the list that has no remuneration report in LOCAL_REPORTS_DIR yet:
  1. its website: the list's, else GLEIF + Wikidata (free), else a Firecrawl search;
  2. its remuneration report on that site, as the pay step finds it (documents.Library:
     cached URL lists, a map, a map search for "remuneration report"; PDFs download free);
  3. checks: the report year (FY2025 by default) and the company's name in its first pages;
  4. a PDF is copied to <folder>/<Region>/<Country>/Remuneration/<CC>_<Name>_FY2025_Remuneration.pdf
     and recorded in <folder>/00_ADDITIONS.json, which the JSON index (report_library)
     merges in. A report that is only a web page is listed, not saved.
No AI calls. Re-runs skip companies already saved and reuse cached searches.

    python -m extractor.find_rem_reports companies.csv [--country BE,NL] [--limit N]
        [--max-credits-per-company 8] [--max-run-credits 1500] [--year 2025]

Writes output/find_rem_<input name>.csv: one row per company with what happened.
"""

import argparse
import csv
import datetime as dt
import logging
import re
import shutil
import sys
from pathlib import Path

import httpx
from firecrawl import PaymentRequiredError

from . import report_library as rl
from .config import OUTPUT_DIR, load_settings
from .datapoints import read_targets, website_for
from .documents import Library
from .firecrawl_client import CreditBudgetExceeded, FirecrawlClient
from .pipeline import identify_lei

log = logging.getLogger(__name__)

FIELDS = ["company_id", "company_name", "country", "status", "website", "url", "saved_as",
          "year", "credits", "note"]
SAVED = "saved"


def file_stem(name: str) -> str:
    """'Ageas SA/NV' -> 'Ageas-SA-NV' (the folder's file naming)."""
    s = rl.strip_accents(name).replace("&", "and")
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")


def target_path(lib: rl.ReportRetriever, name: str, country: str, year: int) -> tuple[Path, str]:
    """Where a company's remuneration report goes, and its region: next to the country's
    other reports, named like its annual report when there is one."""
    same = [r for r in lib.reports if r.country == country]
    if not same:
        raise ValueError(f"no reports for country {country} in the folder: unknown place")
    rel = Path(same[0].path).relative_to(lib.root)
    region, country_dir = rel.parts[0], rel.parts[1]
    annual, _ = rl.local_reports(lib, name, country, None)
    if "Annual" in annual and "_Annual" in annual["Annual"].file_name:
        stem = Path(annual["Annual"].file_name).stem.replace("_Annual", "_Remuneration")
    else:
        stem = f"{country}_{file_stem(name)}_FY{year}_Remuneration"
    return Path(lib.root) / region / country_dir / "Remuneration" / f"{stem}.pdf", region


def names_company(text: str, name: str) -> bool:
    """The company's name in the text: its first or its longest word (legal forms left
    out), as a whole word. 'ASM International' -> 'asm' or 'international'."""
    norm = f" {rl.norm_name(text)} "
    folded = rl._umlaut_free(norm)       # 'DRAEGERWERK' in the tracker, 'Drägerwerk' in the text
    # the tracker's abbreviations: 'BAY.MOTOREN WERKE' -> also 'bay motoren werke'
    for variant in {name, re.sub(r"\.(?=\w)", " ", name)}:
        words = [w for w in rl.class_free(variant) if len(w) >= 3] or rl.class_free(variant)
        if not words:
            continue
        # Nordic definite and genitive endings: 'Fastighetsbolag' = 'Fastighetsbolaget',
        # 'Samhällsbyggnadsbolag' = 'Samhällsbyggnadsbolaget' (Emilshus, SBB)
        for w in {words[0], max(words, key=len)}:
            if re.search(rf" {re.escape(w)}(?:et|en|s)? ", norm) or \
                    re.search(rf" {re.escape(rl._umlaut_free(w))}(?:et|en|s)? ", folded):
                return True
    # a short form: 'CA Immobilien Anlagen AG' writes itself 'CA Immo'; also 'CAImmo'
    toks = rl.class_free(name)
    if len(toks) >= 2 and len(toks[1]) >= 4:
        return bool(re.search(rf" {re.escape(toks[0])} ?{re.escape(toks[1][:4])}", norm))
    return False


_U, _AE = r"(?:ü|ue|u)", r"(?:ä|ae|a)"
# DACH: 'Vergütungsbericht' is one word ('vergütung' + 's' + 'bericht'); file names write
# 'verguetungsbericht' or 'vergutungsbericht'
REM = rf"(?:remuneration|compensation|bezoldiging|remuneratie|r[eé]mun[eé]ration|verg{_U}tungs?)"
REPORT = r"(?:report|verslag|rapport|bericht)"
# Southern Europe: the report word comes first. IT 'Relazione sulla (politica in materia di)
# remunerazione (e sui compensi corrisposti)' (section II, compensi corrisposti, is the
# report part); ES 'Informe anual sobre remuneraciones de los consejeros' (IARC), 'Informe de
# remuneraciones'; PT 'Relatório de/sobre remunerações'; GR 'Έκθεση Αποδοχών'.
REM_IT = (r"relazione\s+(?:annuale\s+)?sulla\s+(?:politica\s+(?:in\s+materia\s+)?di\s+)?remunerazione"
          r"(?:\s+e\s+sui\s+compensi\s+corrisposti)?")
LOCAL_REPORT = (rf"(?:{REM_IT}|informe\s+(?:anual\s+)?(?:sobre\s+(?:las\s+)?|de\s+(?:las\s+)?)remuneraciones"
                r"(?:\s+de\s+los\s+consejeros)?|relat[oó]rio\s+(?:de|sobre)\s+(?:as\s+)?remunera(?:ç|c)(?:õ|o)es|"
                r"[έε]κθεση\s+αποδοχ[ώω]ν|" + "{NORDIC}|{DACH}" + ")")
# DACH: DE/AT 'Vergütungsbericht', 'Bericht über die Vergütung (des Vorstands und des
# Aufsichtsrats)'; CH also 'Compensation Report', 'Rapport de rémunération', 'Rapport sur les
# rémunérations', 'Rapporto sulla retribuzione / sulla remunerazione'
DACH_REPORT = (rf"verg{_U}tungsbericht|bericht\s+{_U}ber\s+die\s+verg{_U}tung|"
               r"rapport\s+(?:de|sur\s+les?)\s+r[ée]mun[ée]rations?|"
               r"rapporto\s+sulla\s+(?:retribuzione|remunerazione)")
LOCAL_REPORT = LOCAL_REPORT.replace("{DACH}", DACH_REPORT)
# Nordics: one compound word, or 'rapport om ...'. SE ersättningsrapport, rapport om
# ersättningar; NO godtgjørelsesrapport, lønnsrapport, rapport om lønn og annen godtgjørelse;
# DK vederlagsrapport, lønrapport; FI (toimielinten) palkitsemisraportti; IS starfskjaraskýrsla.
# File names drop the letters: 'ersattningsrapport', 'godtgjorelsesrapport'. The title year
# is the pay year ('Ersättningsrapport 2025' = FY2025), unlike Italy's AGM year.
_A, _O = r"(?:ä|a|ae)", r"(?:ø|o|oe)"
NORDIC_REPORT = (rf"ers{_A}ttningsrapport(?:en)?|rapport(?:en)?\s+om\s+ers{_A}ttning(?:ar)?(?:na)?|"
                 rf"godtgj{_O}relsesrapport(?:en)?|l{_O}nnsrapport(?:en)?|"
                 rf"rapport(?:en)?\s+om\s+l{_O}nn(?:\s+og\s+annen\s+godtgj{_O}relse"
                 r"(?:\s+til\s+ledende\s+(?:personer|ansatte))?)?|"
                 rf"vederlagsrapport(?:en)?|l{_O}nrapport(?:en)?|(?:toimielinten\s+)?palkitsemisraportti|"
                 r"starfskjarask[ýy]rsla")
LOCAL_REPORT = LOCAL_REPORT.replace("{NORDIC}", NORDIC_REPORT)
_FOR_YEAR = (r"(?:(?:f(?:ö|o|oe)r|fyrir)\s+(?:(?:r(?:ä|a|ae)kenskaps|regnskaps|regnskabs)?(?:å|a|aa)r(?:et)?\s+)?"
             r"|vuodelta\s+|vuoden\s+"
             # DACH: 'Vergütungsbericht für das Geschäftsjahr 2025', '... pour l'exercice 2025',
             # '... per l'esercizio 2025'
             rf"|(?:des\s+vorstands\s+und\s+(?:des\s+)?aufsichtsrats?\s+)?f{_U}r\s+das\s+gesch{_AE}ftsjahr\s+"
             r"|(?:pour\s+l['’]\s*)?exercice\s+|(?:per\s+l['’]\s*)?esercizio\s+)?")
# a split year: 'Vergütungsbericht 2024/25', 'Geschäftsjahr 2024/2025' (the year it ends in counts)
_SPLIT = r"(?:\s*/\s*(\d{4}|\d{2})(?!\d))?"
_TITLE_YEAR = [re.compile(rf"{REM}[\s-]*{REPORT}[\s-]*(?:for\s+(?:the\s+)?(?:financial\s+|fiscal\s+)?(?:year\s+)?)?(?:fy)?(20\d\d){_SPLIT}", re.I),
               re.compile(rf"(20\d\d){_SPLIT}[\s-]*{REM}[\s-]*{REPORT}", re.I),
               re.compile(rf"(?:{LOCAL_REPORT})[\s-]*(?:(?:esercizio|ejercicio|exerc[ií]cio|χρήσης)\s+)?{_FOR_YEAR}(20\d\d){_SPLIT}", re.I)]


def _end_year(m: re.Match) -> int:
    """The year a match's period ends in: '2025' -> 2025, '2024/25' -> 2025, '2024/2025' -> 2025."""
    y = int(m.group(1))
    end = m.group(2) if m.re.groups >= 2 else None
    if not end:
        return y
    e = int(end) if len(end) == 4 else int(str(y)[:2] + end)
    return e if e == y + 1 else y
# The year the pay is for, said outright: 'compensi corrisposti nell'esercizio 2025',
# 'Fecha fin del ejercicio de referencia: 31/12/2025' (IARC form), 'οικονομική χρήση 2025'.
_PAID_YEAR = [re.compile(r"compensi\s+corrisposti\s+(?:nell['’]\s*esercizio|nel(?:l['’]\s*anno)?|per\s+l['’]\s*esercizio|in)\s+(20\d\d)", re.I),
              re.compile(r"fin\s+del\s+ejercicio\s+de\s+referencia\W{0,5}\d{1,2}/\d{1,2}/(20\d\d)", re.I),
              re.compile(r"(?:οικονομικ[ήη]ς?\s+)?χρ[ήη]σης?\s+(20\d\d)", re.I),
              # Nordics: the year the guidelines were applied. A file named
              # 'Ersattningsrapport-2025' (the AGM year) whose text says 'under 2024 tillämpade
              # riktlinjerna' is the FY2024 report (Emilshus); FI 'tilikaudelta 1.1.-31.12.2025'
              re.compile(r"(?:under|i)\s+(?:år\s+|r[äa]kenskaps[åa]ret\s+|regnskaps[åa]ret\s+|regnskabs[åa]ret\s+)?"
                         r"(20\d\d)\s+(?:har\s+)?till[äa]mpa", re.I),
              re.compile(r"(?:till[äa]mpa(?:ts|des)?|efterlev(?:ts|des)|f[öo]ljts)\s+under\s+"
                         r"(?:år\s+|r[äa]kenskaps[åa]ret\s+)?(20\d\d)", re.I),
              re.compile(r"tilikaudel(?:ta|la)\s+(?:1\.1\.\s*[–-]\s*31\.12\.\s*)?(20\d\d)", re.I),
              re.compile(r"(?:been\s+)?(?:applied|implemented)\s+(?:during|in)\s+(?:the\s+)?"
                         r"(?:financial\s+year\s+)?(20\d\d)", re.I),
              # 'Remuneration Report Year ended 31 December 2025' (Orrön)
              re.compile(r"remuneration\s+report\s+(?:for\s+the\s+)?(?:financial\s+)?year\s+ended\s+"
                         r"\d{1,2}\s+[a-z]+\s+(20\d\d)", re.I),
              # DACH (§162 AktG): 'die im Geschäftsjahr 2025 gewährte und geschuldete Vergütung',
              # 'gewährte und geschuldete Vergütung im Geschäftsjahr 2025', 'für das Geschäftsjahr
              # 2025'; CH French/Italian 'exercice 2025', 'esercizio 2025'
              re.compile(rf"im\s+gesch{_AE}ftsjahr\s+(20\d\d){_SPLIT}\s+gew{_AE}hrten?\s+und\s+geschuldeten?", re.I),
              re.compile(rf"gew{_AE}hrten?\s+und\s+geschuldeten?\s+verg{_U}tung\s+(?:\w+\s+){{0,8}}?"
                         rf"(?:im|f{_U}r\s+das)\s+gesch{_AE}ftsjahr\s+(20\d\d){_SPLIT}", re.I),
              re.compile(rf"f{_U}r\s+das\s+gesch{_AE}ftsjahr\s+(20\d\d){_SPLIT}", re.I),
              re.compile(r"(?<![a-z])exercice\s+(20\d\d)", re.I),
              re.compile(r"(?<![a-z])esercizio\s+(20\d\d)", re.I),
              # English versions of German reports: 'the remuneration awarded and due ... in the
              # 2024 financial year' (Lufthansa, filed under annual-meeting/2025/)
              # (not a bare 'for the 2026 financial year': an outlook line in BMW's contents)
              re.compile(r"awarded\s+and\s+due\s+(?:\w+\s+){0,20}?(?:in|for)\s+the\s+(20\d\d)\s+(?:financial|fiscal)\s+year", re.I)]
# Italian reports are titled by the year of the AGM that votes on them (Eni's
# '...compensi corrisposti 2025' covers 2024 pay): a title year there is a publication year.
_IT_TITLE = re.compile(rf"(?:{REM_IT}|remunerazione|compensi)", re.I)
_UPLOAD = re.compile(r"/(20\d\d)/(0[1-9]|1[0-2])/")     # wp-content/uploads/2025/07/
_AGM_WORDS = (r"(?:agm|egm|ava|gm|algemene[-_ ]?vergadering|assemblee|"
              r"(?:a|aa|å)rsst(?:a|ä)mma|bolagsst(?:a|ä)mma|generalforsamling|yhtiokokous|"
              r"varsinainen[-_ ]?yhtiokokous|adalfundur|"
              # DACH: /hauptversammlung-2026/, /hv-2026/, /hv2026/, /generalversammlung-2026/, /gv-2026/
              r"(?:ordentliche[-_ ]?)?hauptversammlung|hv|generalversammlung|gv|"
              r"assemblee[-_ ]?generale|assemblea[-_ ]?generale|"
              r"annual[-_ ]?(?:general[-_ ]?)?meeting|general[-_ ]?meeting)")
# '/agm-2025/', and the year as its own folder: '/annual-meeting/2025/', '/hauptversammlung/2026/'
_AGM_FOLDER = re.compile(rf"/{_AGM_WORDS}(?:[-_ ]?|/)(20\d\d)/", re.I)
# ... and in a file name: 'HV2026_Verguetungsbericht.pdf', 'hauptversammlung-2026-verguetungsbericht.pdf'
_AGM_NAME = re.compile(rf"(?<![a-z]){_AGM_WORDS}[-_ ]?(20\d\d)(?!\d)", re.I)
_POLICY = re.compile(rf"{REM}[\s-]*(?:policy|beleid|politique|politiek|system)|"
                     # UK: the committee's terms of reference, not a report (Acceler8)
                     r"terms\s+of\s+reference|"
                     # Nordics: SE riktlinjer för ersättning; NO retningslinjer for godtgjørelse/lønn
                     rf"riktlinjer(?:na)?\s+f(?:ö|o|oe)r\s+ers{_A}ttning|ers{_A}ttningspolicy|"
                     rf"retningslinjer\s+for\s+(?:fastsettelse\s+av\s+)?(?:godtgj{_O}relse|(?:leder)?l{_O}nn)|"
                     rf"godtgj{_O}relsespolitikk|l{_O}nnspolitikk|vederlagspolitik(?:ken)?|l{_O}npolitik|"
                     r"palkitsemispolitiikka|starfskjarastefna|"
                     r"politica\s+(?:(?:in\s+materia\s+)?di|sulla)\s+remunerazione|"
                     r"pol[ií]tica\s+de\s+(?:las\s+)?remunera(?:ciones|ç(?:ão|ões)|c(?:ao|oes))|"
                     r"πολιτικ[ήη]\s+αποδοχ[ώω]ν|"
                     r"politique\s+de\s+r[ée]mun[ée]ration|beloningsbeleid|remuneratiebeleid|"
                     # DACH: Vergütungssystem (REM + 'system' above), Vergütungspolitik,
                     # Vergütungsrichtlinie(n), Vergütungsreglement, Vergütungsgrundsätze;
                     # 'compensation principles', 'principes de rémunération'
                     rf"verg{_U}tungs(?:politik|richtlinien?|reglement|grunds{_AE}tze)|"
                     r"compensation\s+principles|principes\s+de\s+r[ée]mun[ée]ration", re.I)
_REPORT_TITLE = re.compile(rf"{REM}[\s-]*{REPORT}|{LOCAL_REPORT}", re.I)


def year_of(doc, year: int) -> int | None:
    """The year the report is for: the pay year said outright ('compensi corrisposti
    nell'esercizio 2025', the IARC form's 'fin del ejercicio de referencia: 31/12/2025');
    else 'Remuneration Report 2025' (or the local title) in its first page or file name;
    else a year in its file name; else its upload folder (/2025/07/: published in 2025, so
    the FY2024 report). Not the URL's other years: an upload folder is a publication date,
    not the report's year. An Italian title year is the AGM's year, so one less."""
    from urllib.parse import unquote
    url = unquote(doc.url)
    name = url.rsplit("/", 1)[-1]
    head = (doc.pages[0].text if doc.pages else "")[:1500]
    for text in (head, name.replace("-", " ").replace("_", " ")):
        for rx in _PAID_YEAR:
            m = rx.search(text)
            if m:
                return _end_year(m)
    for text in (name, head):
        for i, rx in enumerate(_TITLE_YEAR):
            # underscores join words in file names ('AGM_2025_remuneration_report_2024')
            m = rx.search(re.sub(r"[_-]+", " ", text) if i == 2 else text.replace("_", " "))
            if m:
                y = _end_year(m)
                t = re.sub(r"[_-]+", " ", text) if i == 2 else text.replace("_", " ")
                if i == 1 and re.search(rf"(?<![a-z]){_AGM_WORDS}[-_ ]?$", t[:m.start(1)], re.I):
                    return y - 1        # 'HV2026_Verguetungsbericht': the meeting's year, not the title's
                return y - 1 if i == 2 and re.match(REM_IT, m.group(0), re.I) else y
    m = _AGM_NAME.search(name)
    if m:
        # 'HV2026_Verguetungsbericht.pdf': the report voted on at the 2026 meeting is FY2025's
        return int(m.group(1)) - 1
    m = re.search(r"(?<!\d)(20\d\d)(?!\d)", name)
    if m:
        y = int(m.group(1))
        return y - 1 if _IT_TITLE.search(name) or re.search(REM_IT, head, re.I) else y
    m = _AGM_FOLDER.search(url)
    if m:
        # 'governance/agm-2025/Remuneration report EN.pdf' (Bekaert): the report voted on
        # at the 2025 AGM is the FY2024 one
        return int(m.group(1)) - 1
    m = _UPLOAD.search(url)
    if m:
        return int(m.group(1)) - 1
    return doc.year


_SPLIT_YEAR = re.compile(r"(?<!\d)(20\d\d)\s*/\s*(20\d\d|\d\d)(?!\d)")
_FY_SPLIT = re.compile(r"(?:gesch(?:ä|ae|a)fts(?:jahr|bericht)|financial\s+year|fiscal\s+year|annual\s+report|"
                       r"exercice|esercizio|report|bericht|\bgb|\bfy)\W{0,25}((?:fy\s*)?20\d\d\s*/\s*(?:20)?\d\d)(?!\d)", re.I)


def split_year(text: str) -> tuple[int, int] | None:
    """The first split financial year in the text: '2025/26' -> (2025, 2026)."""
    for m in _SPLIT_YEAR.finditer(text or ""):
        a, b = int(m.group(1)), m.group(2)
        e = int(b) if len(b) == 4 else int(str(a)[:2] + b)
        if e == a + 1:
            return a, e
    return None


def annual_split_year(lib_index: rl.ReportRetriever, c) -> tuple[int, int] | None:
    """The split year the company's local annual report covers ('Geschäftsbericht 2025/26'),
    from its first pages; None for a calendar year or no annual report."""
    found, _ = rl.local_reports(lib_index, c.name, c.country, c.lei)
    ann = found.get("Annual")
    if not ann:
        return None
    try:
        if ann.format == "pdf":
            import pymupdf
            with pymupdf.open(ann.path) as d:
                text = " ".join(d[i].get_text() for i in range(min(3, len(d))))
        else:
            raw = Path(ann.path).read_text(encoding="utf-8", errors="replace")[:400_000]
            text = re.sub(r"<[^>]+>", " ", raw)[:20_000]
    except Exception:  # noqa: BLE001 - an unreadable file only means no split year known
        return None
    return split_year(text)


def is_policy(doc) -> bool:
    """A remuneration policy, not the report: 'policy' (politica, política, πολιτική
    αποδοχών) in its file name or its first page's title, and no 'remuneration report'
    (relazione sulla remunerazione, informe de remuneraciones, ...) there."""
    from urllib.parse import unquote
    name = unquote(doc.url).rsplit("/", 1)[-1]
    head = (doc.pages[0].text if doc.pages else "")[:400]
    return any(_POLICY.search(t) and not _REPORT_TITLE.search(t)
               for t in (name.replace("-", " ").replace("_", " "), head))


def year_ok(doc, got: int | None, year: int, lib_index: rl.ReportRetriever, c) -> tuple[bool, str]:
    """Is the document the FY<year> report? A split year ('Vergütungsbericht 2025/26') must be
    the one the company's local annual report covers; with no annual report on disk, the split
    year ending in <year> counts (year_of gives the end year)."""
    from urllib.parse import unquote
    head = (doc.pages[0].text if doc.pages else "")[:1500]
    # a split year next to a report or fiscal-year word only: Bystronic's '2025/2026 term of
    # office' (the board's term) is not a fiscal year
    near = _FY_SPLIT.search(head)
    split = (split_year(near.group(1)) if near else None) or \
        split_year(unquote(doc.url).rsplit("/", 1)[-1].replace("_", " "))
    if split and got in split:
        ann = annual_split_year(lib_index, c)
        if ann:
            return split == ann, f"report {split[0]}/{split[1]}, annual report {ann[0]}/{ann[1]}"
        # no annual report on disk: the split year ending in <year> ('Remuneration Report
        # 2024/2025' with a file named '..._2024_2025.pdf', read as 2024: thyssenkrupp nucera)
        return split[1] == year, f"report {split[0]}/{split[1]}"
    if got == year and not split:
        # a file named for <year> whose first pages only speak of the year before
        # (Schlatter 'Verguetungsbericht_2025_EN.pdf', uploaded 2025/05: the FY2024 report)
        text = " ".join(p.text for p in doc.pages[:2]) if doc.pages else ""
        years = {int(y) for y in re.findall(r"(?<!\d)(20[12]\d)(?!\d)", text)}
        if years and max(years) < year:
            return False, f"file name says {year}, text only {max(years)}"
    return got == year, f"document year {got or 'unknown'}"


# Not the report itself: a voting brochure or booklet for the AGM, a letter about a proxy
# adviser's recommendation (Leonteq, Oerlikon, Zurich), an AGM invitation
_NOT_REPORT = re.compile(r"booklet|brosch[üu]re|brochure|compensation[\s_-]+votes|glass[\s_-]+lewis|"
                         r"\biss\b|proxy[\s_-]+(?:voting|advis)|agenda[\s_-]+items?\b|traktand|"
                         r"einladung[\s_-]+zur|invitation[\s_-]+to[\s_-]+the", re.I)


def not_report(doc) -> bool:
    from urllib.parse import unquote
    name = unquote(doc.url).rsplit("/", 1)[-1]
    head = (doc.pages[0].text if doc.pages else "")[:500]
    return bool(_NOT_REPORT.search(name) or _NOT_REPORT.search(head))


# Map searches in the local language, after the English "remuneration report" (1 credit each)
LOCAL_SEARCH = {"DE": ["vergütungsbericht"], "AT": ["vergütungsbericht"],
                "CH": ["vergütungsbericht", "compensation report"]}


def check(doc, year: int, lib_index: rl.ReportRetriever, c) -> tuple[str, dict]:
    """('ok', info) when the document is the company's FY<year> remuneration report as a
    PDF; else the reason (a find_rem status) and info."""
    got = year_of(doc, year)
    info = {"url": doc.url, "year": got or ""}
    if is_policy(doc):
        return "policy, not report", info
    if not_report(doc):
        return "not the report", info | {"note": "AGM brochure, booklet or letter"}
    ok, note = year_ok(doc, got, year, lib_index, c)
    if not ok:
        return "wrong year", info | {"note": note}
    if not names_company(" ".join(p.text for p in doc.pages[:3]), c.name):
        return "name not in document", info | {"note": "check by hand"}
    if doc.kind != "pdf" or not doc.path:
        return "web page only", info | {"note": "not saved: no PDF"}
    other = next((d["company"] for d in rl.additions(lib_index.root)
                  if d.get("came_from") == doc.url and d.get("company") != c.name), None)
    if other:
        # Wereldhave Belgium got its parent Wereldhave N.V.'s report: same file, other company
        return "same document as another company", info | {"note": other}
    return "ok", info


def deep_search(lib: Library, slug: str, country: str, year: int, n: int, ok) -> tuple:
    """The second pass: up to n candidates, best first, until one passes `ok` (doc ->
    (status, info)). Every cached site map of the company is read first (free; links the
    first ranking skipped), then a plain map and the map searches. A web page's links (a
    governance page) join the candidates. URLs dated before <year> are skipped.
    Returns (doc or None, (status, info) of the first failure or None, tried)."""
    import json
    from .config import CACHE_DIR
    from .documents import DOC_TYPES
    for p in CACHE_DIR.glob(f"{slug}_map_*.json"):
        try:
            lib._add({l["url"]: l.get("title") or "" for l in json.loads(p.read_text(encoding="utf-8"))
                      if isinstance(l, dict) and l.get("url")})
        except (OSError, ValueError):
            pass
    for term in [None, DOC_TYPES["remuneration"].search] + LOCAL_SEARCH.get(country, []):
        lib._map(term)
    first, tried = None, 0
    while tried < n:
        cands = [x for x in lib.candidates(DOC_TYPES["remuneration"]) if not (x.year and x.year < year)]
        if not cands:
            break
        x = cands[0]
        lib.used.add(x.url)
        tried += 1
        doc = lib.fetch(x)            # a web page's links are added to the pool
        if doc is None:
            continue
        status, info = ok(doc)
        if status == "ok":
            return doc, (status, info), tried
        first = first or (status, info)
    return None, first, tried


def find_one(t, lib_index: rl.ReportRetriever, year: int, cap: int, known_site: str | None,
             deep: int = 0) -> dict:
    c = t.company
    row = {"company_id": c.company_id, "company_name": c.name, "country": c.country or ""}
    found, _ = rl.local_reports(lib_index, c.name, c.country, c.lei)
    if "Remuneration" in found:
        return row | {"status": "already local", "saved_as": found["Remuneration"].file_name}
    fc = FirecrawlClient(load_settings(), max_credits=cap)
    try:
        site = known_site or c.website
        if not site:
            lei = identify_lei(c.name, c.slug, c.lei, True, c.country)
            site = website_for(t, None, lei.get("record"), fc)
        if not site:
            return row | {"status": "no website", "credits": fc.credits.total}
        row["website"] = site
        lib = Library(c.slug, site, year, fc)
        if deep:
            doc, res, tried = deep_search(lib, c.slug, c.country or "", year, deep,
                                          lambda d: check(d, year, lib_index, c))
            row |= {"credits": fc.credits.total}
            if doc is None:
                if res is None:
                    return row | {"status": "not found", "note": f"{tried} candidates"}
                return row | res[1] | {"status": res[0],
                                       "note": f"{res[1].get('note') or ''} ({tried} candidates)".strip()}
        else:
            doc = lib.find("remuneration")
            if doc is None:
                for term in [None, "remuneration report"] + LOCAL_SEARCH.get(c.country or "", []):
                    lib._map(term)
                doc = lib.find("remuneration")
            if doc is None:
                lib.find("report_hub")        # the site's downloads page, as the pay step does
                doc = lib.find("remuneration")
            if doc is None:
                return row | {"status": "not found", "credits": fc.credits.total}
            status, info = check(doc, year, lib_index, c)
            row |= info | {"credits": fc.credits.total}
            if status != "ok":
                return row | {"status": status}
        row |= {"url": doc.url, "year": year_of(doc, year) or ""}
        dest, region = target_path(lib_index, c.name, c.country, year)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            return row | {"status": "already local", "saved_as": dest.name, "note": "file existed"}
        shutil.copy2(doc.path, dest)
        rl.add_report(lib_index.root, {
            "company": c.name, "country": c.country, "region": region,
            "report_type": "Remuneration", "format": "pdf", "file_name": dest.name,
            "drive_link": None, "cdp_company_id": None, "lei": c.lei,
            "period_end": None, "in_scope_28Oct": None, "came_from": doc.url,
            "added_by": "find_rem_reports", "added_at": dt.date.today().isoformat()})
        return row | {"status": SAVED, "saved_as": str(dest.relative_to(lib_index.root))}
    except CreditBudgetExceeded as e:
        return row | {"status": "credit cap", "note": str(e)[:150], "credits": fc.credits.total}
    except httpx.HTTPError as e:
        return row | {"status": "error", "note": str(e)[:150], "credits": fc.credits.total}


def retriever(root: str, tries: int = 20) -> rl.ReportRetriever:
    """The index, waiting while another run rewrites cache/local_reports_index.json."""
    import time
    for i in range(tries):
        try:
            return rl.ReportRetriever(root)
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(3)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m extractor.find_rem_reports", description=__doc__.split("\n")[0])
    p.add_argument("csv", type=Path, help="company list (as for extractor.datapoints)")
    p.add_argument("--root", default=rl.default_root(), help="the 2025 Reports folder (default: LOCAL_REPORTS_DIR)")
    p.add_argument("--country", help="only these countries, e.g. BE,NL")
    p.add_argument("--only", help="comma-separated company_ids")
    p.add_argument("--limit", type=int)
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--max-credits-per-company", type=int, default=8)
    p.add_argument("--max-run-credits", type=int, default=1500)
    p.add_argument("--out", type=Path)
    p.add_argument("--skip", help="comma-separated company_ids to leave out (e.g. one whose site hangs)")
    p.add_argument("--retry", action="store_true",
                   help="search again for companies done before (default: only errors are redone)")
    p.add_argument("--deep", type=int, default=0, metavar="N",
                   help="second pass for the companies still open: up to N candidates each (cached "
                        "site maps, local-language map searches, a governance page's links; URLs dated "
                        "before --year skipped)")
    a = p.parse_args(argv)
    if not a.root or not (Path(a.root) / rl.INDEX_FILE).is_file():
        p.error("set LOCAL_REPORTS_DIR in .env or pass --root (the folder with 00_START_HERE.xlsx)")

    OUTPUT_DIR.mkdir(exist_ok=True)
    out = a.out or OUTPUT_DIR / f"find_rem_{a.csv.stem}.csv"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.FileHandler(out.with_suffix(".log"), encoding="utf-8")])
    targets = read_targets(a.csv)
    if a.country:
        keep = {x.strip().upper() for x in a.country.split(",")}
        targets = [t for t in targets if (t.company.country or "") in keep]
    if a.only:
        keep = {x.strip() for x in a.only.split(",")}
        targets = [t for t in targets if t.company.company_id in keep]
    if a.limit:
        targets = targets[:a.limit]

    before = {}                    # earlier results: their websites save a search
    if out.exists():
        with open(out, encoding="utf-8-sig") as f:
            before = {r["company_id"]: r for r in csv.DictReader(f)}
    if a.skip:
        skip = {x.strip() for x in a.skip.split(",")}
        targets = [t for t in targets if t.company.company_id not in skip]
    rows, spent = dict(before), 0
    print(f"{len(targets)} companies; results in {out}")
    for i, t in enumerate(targets, 1):
        prev = before.get(t.company.company_id)
        if a.deep and prev and prev.get("status") in (SAVED, "already local"):
            continue        # the second pass: only the companies still open
        if prev and not a.retry and not a.deep and prev.get("status") not in ("error", "credit cap", "already local", SAVED):
            continue        # done before: re-runs only redo errors (--retry: all of them)
        if spent + a.max_credits_per_company > a.max_run_credits:
            print(f"Stopping: {spent} credits spent, the run's cap is {a.max_run_credits}")
            break
        lib_index = retriever(a.root)          # reloads: picks up files saved this run
        try:
            r = find_one(t, lib_index, a.year, a.max_credits_per_company,
                         (before.get(t.company.company_id) or {}).get("website") or None, a.deep)
        except PaymentRequiredError as e:
            print(f"Firecrawl: out of credits ({str(e)[:100]}); stopping")
            break
        except Exception as e:  # noqa: BLE001 - one company's failure doesn't stop the run
            log.exception("%s failed", t.company.company_id)
            r = {"company_id": t.company.company_id, "company_name": t.company.name,
                 "country": t.company.country or "", "status": "error", "note": str(e)[:150]}
        spent += int(r.get("credits") or 0)
        rows[t.company.company_id] = r
        print(f"[{i}/{len(targets)}] {t.company.name} ({t.company.country}): {r['status']}"
              + (f" -> {r.get('saved_as')}" if r.get("saved_as") else "")
              + (f" ({r['credits']} credits)" if r.get("credits") else ""), flush=True)
        with open(out, "w", newline="", encoding="utf-8-sig") as f:   # after every company
            w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows.values())

    counts: dict[str, int] = {}
    for r in rows.values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    retriever(a.root)     # rebuild the JSON index with the files saved
    print(f"Done: {', '.join(f'{v} {k}' for k, v in sorted(counts.items(), key=lambda x: -x[1]))}; "
          f"{spent} Firecrawl credits this run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
