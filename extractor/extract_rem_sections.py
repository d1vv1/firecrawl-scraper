"""The remuneration report inside an annual report, saved as its own PDF
(python -m extractor.extract_rem_sections).

Companies publish the remuneration report either separately (find_rem_reports saves
those) or as a section of the annual report (Dutch and Belgian companies mostly do).
For each company in the list that has an annual report but no remuneration report in
LOCAL_REPORTS_DIR:
  1. the annual report as a PDF: a PDF as it is; an ESEF .xhtml/.html rendered to PDF
     with Microsoft Edge (headless; cached in cache/rendered/);
  2. the section: the page with a "Remuneration report" heading (English, Dutch,
     French, German; a table of contents is skipped), then the following pages while
     they still read as remuneration (keyword count per page; one weak page allowed).
     No heading: the strongest run of remuneration pages, marked "check" in the results;
  3. those pages saved as <folder>/<Region>/<Country>/Remuneration/<..>_FY2025_Remuneration.pdf
     and recorded in 00_ADDITIONS.json with the annual report and the page range.
No Firecrawl credits, no AI calls.

    python -m extractor.extract_rem_sections companies.csv [--country BE,NL] [--dry-run]

Writes output/extract_rem_<input name>.csv.
"""

import argparse
import csv
import datetime as dt
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pymupdf

from . import report_library as rl
from .config import CACHE_DIR, OUTPUT_DIR
from .datapoints import read_targets
from .find_rem_reports import DACH_REPORT, NORDIC_REPORT, retriever, target_path
from .sections import is_toc

log = logging.getLogger(__name__)

EDGE_PATHS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
RENDER_SECONDS = 600
FIELDS = ["company_id", "company_name", "country", "status", "annual", "pages", "how",
          "saved_as", "note"]

# Southern Europe: IT 'Relazione sulla (politica in materia di) remunerazione (e sui compensi
# corrisposti)' and its section II 'Compensi corrisposti'; ES 'Informe anual sobre
# remuneraciones de los consejeros' (IARC), 'Informe de remuneraciones'; PT 'Relatório de/sobre
# remunerações'; GR 'Έκθεση Αποδοχών'.
LOCAL = (r"relazione\s+(?:annuale\s+)?sulla\s+(?:politica\s+(?:in\s+materia\s+)?di\s+)?remunerazione"
         r"(?:\s+e\s+sui\s+compensi\s+corrisposti)?|"
         r"(?:sezione\s+(?:ii|2)\W{0,3}\s*)?compensi\s+corrisposti|"
         r"informe\s+(?:anual\s+)?(?:sobre\s+(?:las\s+)?|de\s+(?:las\s+)?)remuneraciones(?:\s+de\s+los\s+consejeros)?|"
         r"relat[oó]rio\s+(?:de|sobre)\s+(?:as\s+)?remunera(?:ç|c)(?:õ|o)es|"
         r"[έε]κθεση\s+αποδοχ[ώω]ν|"
         # Nordics: ersättningsrapport, godtgjørelsesrapport, vederlagsrapport,
         # (toimielinten) palkitsemisraportti, starfskjaraskýrsla, ... (find_rem_reports)
         + NORDIC_REPORT + "|"
         # DACH: Vergütungsbericht, Bericht über die Vergütung, Compensation Report (CH),
         # Rapport de rémunération, Rapporto sulla retribuzione / remunerazione
         + DACH_REPORT + r"|compensation\s+report")
HEADING = re.compile(
    r"^\s*(?:[\dIVX]+(?:\.\d+)*\.?\s+)?(?:the\s+)?(?:directors['’]?\s+|annual\s+)?"
    r"(?:remuneration\s+report|report\s+on\s+remuneration|remuneration\s+statement|"
    r"remuneration\s+committee\s+report|report\s+on\s+(?:the\s+)?directors['’]?\s+remuneration|"
    r"report\s+of\s+the\s+remuneration\s+committee|"
    r"bezoldigingsverslag|remuneratieverslag|remuneratierapport|verslag\s+over\s+de\s+bezoldiging|"
    r"rapport\s+de\s+r[ée]mun[ée]ration|verg[üu]tungsbericht|" + LOCAL + r")"
    # 'Vergütungsbericht 2025', '... 2024/25', 'Vergütungsbericht für das Geschäftsjahr 2025'
    r"(?:\s+(?:f(?:ü|ue|u)r\s+das\s+gesch(?:ä|ae|a)ftsjahr|for\s+(?:the\s+)?(?:financial\s+|fiscal\s+)?year)"
    r"\s+20\d\d(?:/\d{2,4})?)?"
    r"(?:\s+20\d\d(?:/\d{2,4})?)?\s*(?:\d{1,3})?\s*$", re.I | re.M)
KEYWORDS = re.compile(
    r"remunerat|bezoldig|r[ée]mun[ée]rat|verg[üu]tung|salar|bonus|variable\s+pay|incentive|"
    r"pension|\bfees?\b|executive|supervisory|non-executive|share[- ]based|vesting|\bltip?\b|"
    r"\bsti\b|\bceo\b|\bcfo\b|pay\s+ratio|clawback|malus|"
    # Dutch and French pay words (Benelux reports)
    r"belon|vergoeding|bestuurder|commissaris|variabel|pensioen|aandelen|"
    r"administrateur|r[ée]mun[ée]r|variable|actions\s+gratuites|options\s+sur\s+actions|"
    # Italian, Spanish, Portuguese and Greek pay words (Southern Europe)
    r"remunera|retribu|compens|emolument|incentiv|amministrator|consiglier|consejer|"
    r"administrador|sueldo|salario|pensi[oó]n|pens[ãa]o|stock\s+grant|"
    r"αποδοχ|αμοιβ|μπ[όο]νους|σ[ύυ]νταξ|διευθ[ύυ]νων\s+σ[ύυ]μβουλ|"
    # Nordic pay words (SE, NO, DK, FI, IS); 'lön'/'lønn'/'løn' whole words only, not 'lönsam'
    r"\blön(?:er(?:na)?|en)?\b|arvode|r[öo]rlig\s+ers|ers[äa]ttning|\blønn(?:en|er)?\b|"
    r"\bløn(?:nen|ninger)?\b|honorar|vederlag|godtgj[øo]r|palkk[ai]|palkkio|palkitse|"
    r"kannustin|eläke|\blaun\w*|þóknun|"
    # DACH (DE/AT/CH): board and pay words; 'vergütung' above also counts in 'Festvergütung',
    # 'variable Vergütung'
    r"vorstand|aufsichtsrat|verwaltungsrat|gesch(?:ä|ae)ftsleitung|konzernleitung|verguetung|"
    r"tantieme|sitzungsgeld|versorgung|ruhegehalt|aktienzuteilung|entsch(?:ä|ae)digung|grundgehalt|"
    r"conseil\s+d['’]administration|direction\s+g[ée]n[ée]rale|retribuzione", re.I)
STRONG = 4          # keyword hits for a page to count as part of the section
MAX_PAGES = 60


def edge() -> str | None:
    return next((p for p in EDGE_PATHS if os.path.exists(p)), None)


def as_pdf(path: Path) -> Path:
    """The annual report as a PDF: itself, or its Edge rendering (cached)."""
    if path.suffix.lower() == ".pdf":
        return path
    out = CACHE_DIR / "rendered" / f"{path.stem}.pdf"
    if out.exists() and out.stat().st_mtime >= path.stat().st_mtime and out.stat().st_size > 0:
        return out
    exe = edge()
    if not exe:
        raise RuntimeError("Microsoft Edge not found: cannot render XHTML to PDF")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.pdf")
    tmp.unlink(missing_ok=True)
    # one Edge profile per thread: Edge hands a second start on the same profile to the
    # running instance, which breaks parallel rendering
    import threading
    profile = CACHE_DIR / "rendered" / f"edge-profile-{threading.get_ident()}"
    subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--user-data-dir={profile}", f"--print-to-pdf={tmp}", path.resolve().as_uri()],
                   timeout=RENDER_SECONDS, capture_output=True)
    # Edge may return before the file is written: wait until its size stops changing
    deadline, last = time.monotonic() + RENDER_SECONDS, -1
    while time.monotonic() < deadline:
        size = tmp.stat().st_size if tmp.exists() else -1
        if size > 0 and size == last:
            break
        last = size
        time.sleep(3)
    if not tmp.exists() or tmp.stat().st_size == 0:
        raise RuntimeError("Edge produced no PDF")
    os.replace(tmp, out)
    return out


PHRASE = re.compile(
    r"remuneration\s+report|report\s+on\s+remuneration|remuneration\s+committee\s+report|"
    r"report\s+on\s+(?:the\s+)?directors['’]?\s+remuneration|"
    r"report\s+of\s+the\s+remuneration\s+committee|bezoldigingsverslag|remuneratieverslag|"
    r"remuneratierapport|rapport\s+de\s+r[ée]mun[ée]ration|verg[üu]tungsbericht|" + LOCAL
    + r"|im\s+gesch(?:ä|ae)ftsjahr\s+20\d\d\s+gew(?:ä|ae)hrte\s+und\s+geschuldete", re.I)
_NUMBER_LINE = re.compile(r"^\s*\d{1,3}\s*$")


def page_scores(texts: list[str]) -> list[int]:
    return [len(KEYWORDS.findall(t)) for t in texts]


def contents_page(text: str) -> bool:
    """A table of contents, also a chapter's own contents page: many lines that are just
    a page number ('168 / Remuneration report / 171 / Other governance information')."""
    if is_toc(text):
        return True
    lines = [l for l in text.splitlines() if l.strip()][:80]
    nums = sum(1 for l in lines if _NUMBER_LINE.match(l))
    return nums >= 5 and nums >= 0.15 * len(lines)


def heading_strength(text: str) -> int:
    """2: a heading line ('Remuneration report', 'Remuneratieverslag 2025'), not a contents
    entry (a page number on the line before or after); 1: the phrase near the top of the
    page ('I am pleased to introduce our 2025 remuneration report'); 0: neither."""
    if contents_page(text):
        return 0
    lines = text.splitlines()
    for i, line in enumerate(lines):
        two = f"{line.strip()} {lines[i + 1].strip()}" if i + 1 < len(lines) else ""
        if HEADING.match(line) or (two and HEADING.match(two) and len(line.strip()) < 40):
            near = [l for l in lines[max(0, i - 1):i + 3] if l is not line]
            if not any(_NUMBER_LINE.match(l) for l in near):
                return 2
    top = " ".join(l.strip() for l in lines[:30])
    return 1 if PHRASE.search(top) else 0


def find_section(texts: list[str]) -> tuple[int, int, str] | None:
    """(first page, last page, how), 0-based and inclusive, or None."""
    # soft hyphens split heading words: 'Compen\xadsation Report' (GAM)
    texts = [t.replace("­", "") for t in texts]
    scores = page_scores(texts)

    def header(i: int) -> bool:
        """'Remuneration report' in the page's first lines: a running header."""
        return bool(PHRASE.search(" ".join(texts[i].splitlines()[:6])))

    def extend(start: int) -> int:
        nxt = range(start + 1, min(len(texts), start + 4))
        if header(start) and sum(header(i) for i in nxt) >= 2:
            # the pages carry the section's name as a running header: it ends with it
            end, gap = start, 0
            for i in range(start + 1, min(len(texts), start + MAX_PAGES)):
                if header(i):
                    end, gap = i, 0
                else:
                    gap += 1
                    if gap > 1:
                        break
            return end
        end, weak = start, 0
        for i in range(start + 1, min(len(texts), start + MAX_PAGES)):
            if scores[i] >= STRONG:
                end, weak = i, 0
            else:
                weak += 1
                if weak > 1:
                    break
        return end

    def keyword_run():
        """The strongest run of remuneration pages: (first, last, weight) or None."""
        run, i = None, 0
        while i < len(texts):
            if scores[i] >= 2 * STRONG and not contents_page(texts[i]):
                e = extend(i)
                w = sum(scores[i:e + 1])
                if run is None or w > run[2]:
                    run = (i, e, w)
                i = e + 1
            else:
                i += 1
        return run

    run = keyword_run()
    strength = [heading_strength(t) for t in texts]
    for level in (2, 1):                      # a real heading first, then the phrase
        best = None
        # a page whose previous page carries the same running header continues the
        # section; it doesn't start one
        for s in (i for i, v in enumerate(strength)
                  if v == level and not (i > 0 and strength[i - 1] == 2 and header(i - 1) and header(i))):
            e = extend(s)
            weight = sum(scores[s:e + 1])
            if best is None or weight > best[2]:
                best = (s, e, weight)
        # a phrase match ('... our remuneration report ...' on a governance page) loses to a
        # much stronger run of pay pages without a text heading (Aston Martin, Landsec)
        if level == 1 and best and run and best[2] * 2 < run[2]:
            break
        if best and best[2] >= 3 * STRONG:
            return best[0], best[1], "heading" if level == 2 else "title phrase"
    # no usable heading: the strongest run of remuneration pages
    if run and run[1] > run[0]:
        return run[0], run[1], "keywords (check)"
    return None


def annual_dest(lib: rl.ReportRetriever, name: str, country: str, year: int, ext: str) -> tuple[Path, str]:
    """Where a fetched annual report goes (<Region>/<Country>/Annual/<CC>_<Name>_FY<year>_Annual.<ext>),
    and its region."""
    rem_path, region = target_path(lib, name, country, year)
    return rem_path.parent.parent / "Annual" / rem_path.name.replace("_Remuneration.pdf", f"_Annual.{ext}"), region


def fetch_esef_annual(t, lib: rl.ReportRetriever, year: int) -> str:
    """No annual report in the folder: the FY<year> ESEF filing from filings.xbrl.org, by
    LEI (the list's, else GLEIF's; both free), saved as the company's annual report and
    recorded in 00_ADDITIONS.json. Returns what happened."""
    from . import esef
    from .pipeline import identify_lei
    c = t.company
    lei = c.lei or ((identify_lei(c.name, c.slug, None, True, c.country).get("record") or {}).get("lei"))
    if not lei:
        return "no LEI"
    filing = esef.latest_annual_filing(lei, year)
    if filing is None:
        newest = esef.latest_annual_filing(lei)
        return f"latest ESEF filing is for {newest.period_end}" if newest else "no ESEF filing"
    if not (filing.period_end or "").startswith(str(year)):
        return f"latest ESEF filing is for {filing.period_end}"
    dest, region = annual_dest(lib, c.name, c.country, year, "xhtml")
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(esef.download_report(filing), encoding="utf-8")
    rl.add_report(lib.root, {
        "company": c.name, "country": c.country, "region": region, "report_type": "Annual",
        "format": "xhtml", "file_name": dest.name, "drive_link": None, "cdp_company_id": None,
        "lei": lei, "period_end": filing.period_end, "in_scope_28Oct": None,
        "came_from": filing.report_url, "added_by": "extract_rem_sections (ESEF)",
        "added_at": dt.date.today().isoformat()})
    return f"fetched ESEF {filing.period_end}"


WEB_TRIES = 4      # documents read: a reports page, the year's landing page, then its PDF


FINANCING_SUB = re.compile(
    r"\b([A-Z][\w&.-]*(?:\s+[A-Z][\w&.-]*){0,3}\s+(?:Finance|Financing|Funding|Capital)"
    r"\s+(?:N\.\s?V\.|B\.\s?V\.|S\.\s?A\.|plc|Ltd\.?|LLC|Inc\.))")


def financing_subsidiary(cover: str, company: str) -> str | None:
    """The financing subsidiary a cover names in its first lines ("BMW Finance N.V. Annual
    Report 2025" was saved as BMW AG's), unless the company itself is one."""
    m = FINANCING_SUB.search(" ".join(cover.split())[:200])
    if m and not re.search(r"financ|funding|capital", company, re.I):
        return m.group(1)
    return None


def fetch_web_annual(t, lib: rl.ReportRetriever, year: int, site: str | None, cap: int) -> str:
    """No ESEF filing of the year either: the annual report on the company's website, as
    the collector finds it among the company's documents (datapoints.find_annual_report:
    tens of pages, "Annual report 2025" on its cover). Firecrawl credits, at most `cap`."""
    from .config import load_settings
    from .datapoints import find_annual_report, website_for
    from .documents import Library
    from .firecrawl_client import CreditBudgetExceeded, FirecrawlClient
    from .pipeline import identify_lei
    c = t.company
    fc = FirecrawlClient(load_settings(), max_credits=cap)
    try:
        if not site:
            lei = identify_lei(c.name, c.slug, c.lei, True, c.country)
            site = website_for(t, None, lei.get("record"), fc)
        if not site:
            return f"no website ({fc.credits.total} credits)"
        doc = find_annual_report(Library(c.slug, site, year, fc, max_docs=WEB_TRIES), year, tries=WEB_TRIES)
    except CreditBudgetExceeded:
        return f"credit cap ({fc.credits.total})"
    if doc is None:
        return f"no FY{year} annual report on {site} ({fc.credits.total} credits)"
    if doc.kind != "pdf" or not doc.path:
        return f"annual report is a web page: {doc.url} ({fc.credits.total} credits)"
    # the cover's 'year ended 30 June 2026' decides the year, not a 2025 elsewhere on it
    # (Pensana's 2026 report was taken for FY2025)
    try:
        cover = " ".join(p.get_text() for p in list(pymupdf.open(doc.path))[:3])
    except Exception:  # noqa: BLE001
        cover = ""
    ended = re.search(r"(?:year|period)\s+ended\s+(?:\d{1,2}\s+)?[A-Za-z]+\s+(?:\d{1,2},?\s+)?(20\d\d)", cover)
    if ended and int(ended.group(1)) != year:
        return f"annual report on {site} is for the year ended {ended.group(1)}: {doc.url} ({fc.credits.total} credits)"
    # 'Annual Report 2025/26' is the year ending in 2026 (Barry Callebaut, Carlo Gavazzi)
    from .fetch_annual_reports import cover_year
    titled = cover_year(cover)
    if not ended and titled and titled != year:
        return f"annual report on {site} is FY{titled} by its cover: {doc.url} ({fc.credits.total} credits)"
    sub = financing_subsidiary(cover, c.name)
    if sub:
        return f"annual report on {site} is {sub}'s, a financing subsidiary: {doc.url} ({fc.credits.total} credits)"
    dest, region = annual_dest(lib, c.name, c.country, year, "pdf")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        import shutil
        shutil.copy2(doc.path, dest)
    rl.add_report(lib.root, {
        "company": c.name, "country": c.country, "region": region, "report_type": "Annual",
        "format": "pdf", "file_name": dest.name, "drive_link": None, "cdp_company_id": None,
        "lei": c.lei, "period_end": None, "in_scope_28Oct": None, "came_from": doc.url,
        "added_by": "extract_rem_sections (web)", "added_at": dt.date.today().isoformat()})
    return f"fetched from web ({fc.credits.total} credits)"


def extract_one(t, lib: rl.ReportRetriever, year: int, dry: bool, fetch: bool = False,
                web: bool = False, site: str | None = None, cap: int = 10) -> dict:
    c = t.company
    row = {"company_id": c.company_id, "company_name": c.name, "country": c.country or ""}
    found, _ = rl.local_reports(lib, c.name, c.country, c.lei)
    if "Remuneration" in found:
        return row | {"status": "already local", "saved_as": found["Remuneration"].file_name}
    if "Annual" not in found and fetch and not dry:
        got = fetch_esef_annual(t, lib, year)
        if not got.startswith("fetched") and web:
            got += "; " + fetch_web_annual(t, lib, year, site, cap)
        row["note"] = got
        if "fetched" in got:
            lib = retriever(lib.root)
            found, _ = rl.local_reports(lib, c.name, c.country, c.lei)
    if "Annual" not in found:
        return row | {"status": "no annual report"}
    annual = found["Annual"]
    row["annual"] = annual.file_name
    text_only = False
    try:
        pdf = as_pdf(Path(annual.path))
        doc = pymupdf.open(pdf)
        texts = [p.get_text() for p in doc]
    except RuntimeError as e:
        # Edge renders nothing for some ESEF files (Banijay, Basic-Fit): read the text with
        # the scraper's converter and save the section's text as a PDF (no table layout)
        from .xhtml_text import html_to_text, text_to_pages
        log.warning("%s: %s; using the text", annual.file_name, e)
        raw = Path(annual.path).read_text(encoding="utf-8", errors="replace")
        texts = [p.text for p in text_to_pages(html_to_text(raw))]
        pdf, doc, text_only = Path(annual.path), None, True
    sec = find_section(texts)
    if sec is None:
        return row | {"status": "no remuneration section", "note": f"{len(texts)} pages"}
    a, b, how = sec
    if text_only:
        how += ", text only (check)"
    row |= {"pages": f"{a + 1}-{b + 1}", "how": how}
    dest, region = target_path(lib, c.name, c.country, year)
    if dry:
        return row | {"status": "would save", "saved_as": dest.name}
    if dest.exists():
        return row | {"status": "already local", "saved_as": dest.name, "note": "file existed"}
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = pymupdf.open()
    if text_only:
        for t_ in texts[a:b + 1]:
            page = part.new_page(width=595, height=842)          # A4
            lines = t_.splitlines()
            # long pages continue on the next PDF page
            for start in range(0, max(1, len(lines)), 70):
                if start:
                    page = part.new_page(width=595, height=842)
                page.insert_textbox(pymupdf.Rect(40, 40, 555, 802),
                                    "\n".join(lines[start:start + 70]), fontsize=8)
    else:
        try:
            part.insert_pdf(doc, from_page=a, to_page=b)
        except Exception:  # noqa: BLE001 - MuPDF 'stack overflow' on big link trees (Bunzl, Barclays)
            part.close()
            part = pymupdf.open()
            part.insert_pdf(doc, from_page=a, to_page=b, links=False, annots=False)
    part.save(dest)
    rel_annual = os.path.relpath(annual.path, lib.root)
    rl.add_report(lib.root, {
        "company": annual.company, "country": c.country, "region": region,
        "report_type": "Remuneration", "format": "pdf", "file_name": dest.name,
        "drive_link": None, "cdp_company_id": annual.cdp_company_id, "lei": annual.lei or c.lei,
        "period_end": annual.period_end, "in_scope_28Oct": annual.in_scope_28Oct,
        "came_from": f"section of {rel_annual}, pages {a + 1}-{b + 1}"
                     + (" of its PDF rendering" if pdf != Path(annual.path) else ""),
        "added_by": f"extract_rem_sections ({how})", "added_at": dt.date.today().isoformat()})
    return row | {"status": "saved" if how == "heading" else "saved (check)",
                  "saved_as": str(dest.relative_to(lib.root))}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m extractor.extract_rem_sections", description=__doc__.split("\n")[0])
    p.add_argument("csv", type=Path)
    p.add_argument("--root", default=rl.default_root())
    p.add_argument("--country")
    p.add_argument("--only")
    p.add_argument("--limit", type=int)
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--dry-run", action="store_true", help="find the sections, save nothing")
    p.add_argument("--workers", type=int, default=3, help="annual reports rendered at once (default 3)")
    p.add_argument("--fetch-annual", action="store_true",
                   help="no annual report in the folder: fetch the FY ESEF filing by LEI (free)")
    p.add_argument("--fetch-annual-web", action="store_true",
                   help="also look for the annual report on the company's website when there is no "
                        "ESEF filing of the year (Firecrawl credits; implies --fetch-annual)")
    p.add_argument("--max-credits-per-company", type=int, default=10)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    if not a.root or not (Path(a.root) / rl.INDEX_FILE).is_file():
        p.error("set LOCAL_REPORTS_DIR in .env or pass --root")
    OUTPUT_DIR.mkdir(exist_ok=True)
    out = a.out or OUTPUT_DIR / f"extract_rem_{a.csv.stem}.csv"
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
    rows = {}
    # websites found by find_rem_reports (output/find_rem_<list>.csv) save a search
    sites = {}
    found_csv = OUTPUT_DIR / f"find_rem_{a.csv.stem}.csv"
    if found_csv.exists():
        with open(found_csv, encoding="utf-8-sig") as f:
            sites = {r["company_id"]: r.get("website") or None for r in csv.DictReader(f)}
    print(f"{len(targets)} companies; results in {out}")
    if a.workers > 1:
        # render the annual reports that need it, several at once (the slow part); the
        # sections are then found and saved one company at a time
        from concurrent.futures import ThreadPoolExecutor
        lib = retriever(a.root)
        todo = []
        for t in targets:
            found, _ = rl.local_reports(lib, t.company.name, t.company.country, t.company.lei)
            if "Annual" in found and "Remuneration" not in found:
                todo.append(Path(found["Annual"].path))
        todo = [p for p in todo if p.suffix.lower() != ".pdf"]
        print(f"Rendering {len(todo)} annual reports with {a.workers} at a time", flush=True)

        def render(path: Path) -> None:
            try:
                as_pdf(path)
            except Exception as e:  # noqa: BLE001 - retried (and reported) in the main loop
                log.warning("render %s: %s", path.name, e)
        with ThreadPoolExecutor(a.workers) as pool:
            for n, _ in enumerate(pool.map(render, todo), 1):
                if n % 10 == 0:
                    print(f"  rendered {n}/{len(todo)}", flush=True)
    for i, t in enumerate(targets, 1):
        lib = retriever(a.root)
        try:
            r = extract_one(t, lib, a.year, a.dry_run, a.fetch_annual or a.fetch_annual_web,
                            a.fetch_annual_web, sites.get(t.company.company_id), a.max_credits_per_company)
        except Exception as e:  # noqa: BLE001 - one company's failure doesn't stop the run
            log.exception("%s failed", t.company.company_id)
            r = {"company_id": t.company.company_id, "company_name": t.company.name,
                 "country": t.company.country or "", "status": "error", "note": str(e)[:150]}
        rows[t.company.company_id] = r
        print(f"[{i}/{len(targets)}] {t.company.name} ({t.company.country}): {r['status']}"
              + (f" pages {r['pages']} by {r['how']}" if r.get("pages") else ""), flush=True)
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows.values())
    counts: dict[str, int] = {}
    for r in rows.values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    retriever(a.root)
    print("Done: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items(), key=lambda x: -x[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
