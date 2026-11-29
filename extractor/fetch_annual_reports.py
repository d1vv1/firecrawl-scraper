"""The FY annual report for every company in a list that has none on disk
(python -m extractor.fetch_annual_reports).

For each company without an FY<year> annual report in LOCAL_REPORTS_DIR:
  1. the FY<year> ESEF filing from filings.xbrl.org, by LEI (free; extract_rem_sections.
     fetch_esef_annual). Germany, Ireland and Switzerland are not in that index;
  2. with --web only: the annual report on the company's website (Firecrawl credits, at
     most --max-credits-per-company each and --max-run-credits in all; extract_rem_sections.
     fetch_web_annual).
Saved as <Region>/<Country>/Annual/<CC>_<Name>_FY<year>_Annual.<xhtml|pdf> and recorded in
00_ADDITIONS.json.

An annual report already on disk counts only when it is FY<year>: the period end in the index,
else the year its cover names ('year ended 31 March 2026', 'Geschäftsbericht 2025'). One of
another year is reported as 'not FY<year> on disk' and left alone: its file is named FY<year>,
so a new one would land on it (decide by hand).

    python -m extractor.fetch_annual_reports ../../Reports/dach_remuneration_input.csv [--country AT] [--dry-run]
    python -m extractor.fetch_annual_reports ../../Reports/dach_remuneration_input.csv --web --max-run-credits 2000

Writes output/fetch_annual_<input name>.csv: status, note, saved_as and credits per company.
"""

import argparse
import collections
import csv
import logging
import re
import sys
import threading
import time
from pathlib import Path

from . import report_library as rl
from .config import OUTPUT_DIR
from .datapoints import read_targets
from .extract_rem_sections import annual_dest, fetch_esef_annual, fetch_web_annual
from .find_rem_reports import retriever

log = logging.getLogger(__name__)

FIELDS = ["company_id", "company_name", "country", "status", "note", "saved_as", "credits"]

# the year a report covers, from its cover
ENDED = re.compile(r"(?:year|period|exercice|ejercicio|esercizio)\s+(?:ended|ending|to|clos\w*|cerrado|chiuso)\s+"
                   r"(?:(?:on|at|le|al|el)\s+)?(?:\d{1,2}(?:st|nd|rd|th)?\.?\s+)?[A-Za-zéû]+\.?\s+(?:\d{1,2},?\s+)?(20\d\d)",
                   re.I)
# a report's title word, with its year after it ('Annual Report 2025', 'Geschäftsbericht 2024/25')
# or before it ('2025 Annual report', '2025 Jahresabschluss')
TITLE_WORDS = (r"(?:(?:integrated\s+)?annual\s+(?:financial\s+)?report(?:\s+and\s+(?:financial\s+statements|accounts))?|"
               r"gesch(?:ä|ae)fts-?\s*bericht|gesch(?:ä|ae)ftsjahr|jahresbericht|jahresfinanzbericht|jahresabschluss|"
               r"lagebericht|integrated\s+report|group\s+report|group\s+review|business\s+year|"
               r"rapport\s+(?:annuel|financier\s+annuel|de\s+gestion)|rapporto\s+(?:annuale|di\s+gestione)|"
               r"jaarverslag|relazione\s+finanziaria\s+annuale|informe\s+anual|relat[óo]rio\s+(?:e\s+contas|anual)|"
               r"års(?:redovisning|rapport|beretning)|vuosikertomus)")
SPLIT = r"(?:\s*[/|–-]\s*(\d{2,4})\b)?"
TITLE = re.compile(TITLE_WORDS + r"\W{0,5}(?:[|l]\s+)?(?:for\s+(?:the\s+)?(?:financial\s+|fiscal\s+)?year\s+)?(20\d\d)" + SPLIT, re.I)
PRE_TITLE = re.compile(r"(?<!\d)(20\d\d)" + SPLIT + r"\s{0,3}" + TITLE_WORDS, re.I)
# 'ANNUAL REPORT 25 26' (Barry Callebaut): two consecutive two-digit years after a title
SHORT = re.compile(TITLE_WORDS + r"\s+([2-3]\d)\s*[/|–-]?\s*([2-3]\d)(?!\d)", re.I)


def cover_text(path: str) -> str:
    """The first three pages of a PDF, or the first 30,000 characters of an ESEF file's text."""
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        import pymupdf
        with pymupdf.open(p) as d:
            return " ".join(d[i].get_text() for i in range(min(3, len(d))))
    with open(p, encoding="utf-8", errors="replace") as f:
        raw = f.read(400_000)
    raw = re.sub(r"&nbsp;|&#160;", " ", re.sub(r"<[^>]+>", " ", raw))
    return re.sub(r"\s+", " ", raw)[:30_000]


def cover_year(text: str) -> int | None:
    """The year a report covers, from its cover: 'for the year ended 31 March 2026' first, else
    a title with a year ('Annual Report 2025', '2025 Annual report', 'Geschäftsbericht 2024/25'
    -> 2025). The most common of the first three such mentions (a tie: the first); None when
    the cover names none."""
    years = [int(m.group(1)) for m in ENDED.finditer(text)][:3]
    if not years:
        # the first three title mentions, in the order they stand on the cover
        after = list(TITLE.finditer(text))
        # a year in front of a title that has its own year after it belongs to something else
        # ('Accelerating into 2026 Annual Report 2025')
        before = [m for m in PRE_TITLE.finditer(text) if not any(m.start() < t.start() < m.end() for t in after)]
        hits = sorted([*after, *before], key=lambda m: m.start())
        for m in hits[:3]:
            y, y2 = int(m.group(1)), m.group(2)
            if y2:            # a split year ends in its second year
                y = int(y2) if len(y2) == 4 else 2000 + int(y2)
            years.append(y)
        if not years:
            years = [2000 + int(m.group(2)) for m in SHORT.finditer(text)
                     if int(m.group(2)) == int(m.group(1)) + 1][:3]
    return collections.Counter(years).most_common(1)[0][0] if years else None


def report_year(rep: rl.Report, read_cover: bool = True) -> tuple[int | None, str]:
    """The fiscal year an annual report on disk covers (the year its period ends), and how
    that is known: the index's period end, else the cover."""
    if rep.period_end and re.match(r"20\d\d", rep.period_end):
        return int(rep.period_end[:4]), f"period end {rep.period_end}"
    if not read_cover:
        return None, "no period end"
    try:
        y = cover_year(cover_text(rep.path))
    except Exception as e:  # noqa: BLE001 - an unreadable file counts as unknown
        return None, f"cover unreadable: {str(e)[:60]}"
    return y, ("cover" if y else "no year on the cover")


# --- a report PDF from a known link (--urls) or from a web search (--search) -----------------

GENERIC = {"group", "holding", "holdings", "international", "industries", "technologies", "technology",
           "bank", "werke", "real", "estate", "invest", "immobilien", "beteiligungs", "gruppe", "konzern",
           "systems", "solutions", "services", "global", "europe", "swiss", "schweiz", "deutsche"}
LISTING_TAGS = re.compile(r"\b(?:O\.?\s?N\.?|NA|INH|ST|VZ|EO\s*\d+|I\.A\.|SP|NAM\.?-?AKT\.?)(?=\s|$)", re.I)
NOT_ANNUAL = re.compile(r"half|semi-?annual|interim|quarter|\bq[1-4]\b|halbjahr|zwischen|quartal|remuneration|verg(?:ü|ue)tung|"
                        r"compensation|sustainab|nachhaltig|\besg\b|invitation|einladung|agenda|press|praesentation|"
                        r"presentation|factsheet|fact-sheet", re.I)
MIN_PAGES = 20
FOREIGN_ENTITY = re.compile(r"\bA/S\b|\bCVR\b|Company reg\.?|\bBidco\b", re.I)


def _flat(s: str) -> str:
    """'württembergische' and 'wuerttembergische' -> 'wurttembergische' (after norm_name)."""
    return s.replace("ae", "a").replace("oe", "o").replace("ue", "u")


def name_tokens(name: str) -> set[str]:
    """Words of a company name to find on its report's cover: 'DT.TELEKOM AG NA' -> {'dttelekom',
    'telekom'}, 'BAY.MOTOREN WERKE AG ST' -> {'baymotoren', 'motoren'}."""
    out = []
    for t in rl.core_name(LISTING_TAGS.sub(" ", name)).split():
        out.append(t)
        for pre in ("dt", "bay", "dtsch"):
            if t.startswith(pre) and len(t) - len(pre) >= 4:
                out.append(t[len(pre):])
    return {_flat(t) for t in out if len(t) >= 4 and t not in GENERIC}


def names_company(text: str, name: str, short_ok: bool = True) -> bool:
    """Does the cover name the company (one of its distinctive name words)? When the name has no
    such word ('C Capital Holdings AG'): short_ok (a search found the PDF, so False: JPMorgan's
    report was taken for C Capital's)."""
    toks = name_tokens(name)
    flat = _flat(rl.norm_name(text))
    if not toks:
        return short_ok
    return any(re.search(rf"\b{re.escape(t)}", flat) for t in toks)


def search_name(name: str) -> str:
    """The name to search with: 'BAY.MOTOREN WERKE AG ST' -> 'BAY.MOTOREN WERKE AG'."""
    return " ".join(LISTING_TAGS.sub(" ", name).replace("+", " ").split())


def download_pdf(url: str, folder: Path) -> Path | None:
    """The PDF at url, saved in folder; None when it is not a PDF (a download gate, a web page)."""
    import requests
    try:
        r = requests.get(url, timeout=90, headers={"User-Agent": "Mozilla/5.0 (annual-report fetcher)"})
    except Exception as e:  # noqa: BLE001
        log.info("download failed %s: %s", url, e)
        return None
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        log.info("not a PDF (%s, %s bytes): %s", r.status_code, len(r.content), url)
        return None
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{abs(hash(url))}.pdf"
    p.write_bytes(r.content)
    return p


URL_ANNUAL = r"(?:annual[-_ ]?report|integrated[-_ ]?report|gesch(?:ae|ä)ftsbericht|jahresbericht|(?<![a-z])(?:ar|gb))"


def url_says(url: str, name: str, year: int) -> tuple[bool, bool]:
    """(year, name): does the link's file name say 'annual report <year>' ('PPG_Annual_Report_2025.pdf',
    'galderma_ar_2025_...pdf', 'GB2025.pdf'), and does its address name the company? Used when the
    cover's title is an image."""
    from urllib.parse import unquote, urlparse
    u = urlparse(url)
    fname = unquote(u.path.rsplit("/", 1)[-1]).lower()
    says_year = bool(re.search(URL_ANNUAL + r"[-_ ]?(?:fy)?[-_ ]?" + str(year) + r"(?!\d|[-_/ ]?(?:20)?" + f"{(year + 1) % 100:02d}" + r"(?!\d))", fname)
                     or re.search(r"(?<!\d)" + str(year) + r"[-_ ]?" + URL_ANNUAL, fname))
    host = _flat(rl.norm_name(u.netloc.replace(".", " ")))
    says_name = any(t in host.replace(" ", "") for t in name_tokens(name))
    return says_year, says_name


def check_annual_pdf(path: Path, name: str, year: int, need_year: bool, need_name: bool,
                     url: str = "") -> str | None:
    """Why the PDF at path is not company `name`'s FY<year> annual report, or None when it is.
    A link whose file name says 'annual report <year>' stands in for a cover without a readable
    year, and one whose address names the company for a cover without its name."""
    import pymupdf
    from .extract_rem_sections import financing_subsidiary
    try:
        doc = pymupdf.open(path)
        pages = doc.page_count
        cover = " ".join(doc[i].get_text() for i in range(min(3, pages)))
    except Exception as e:  # noqa: BLE001
        return f"unreadable PDF ({str(e)[:40]})"
    if pages < MIN_PAGES:
        return f"only {pages} pages"
    y = cover_year(cover)
    if y and y != year:
        return f"its cover says FY{y}"
    url_year, url_name = url_says(url, name, year) if url else (False, False)
    if need_year and not y and not url_year:
        return "no year on its cover"
    sub = financing_subsidiary(cover, name)
    if sub:
        return f"it is {sub}'s (a financing subsidiary)"
    if need_name and not names_company(cover, name, short_ok=False) and not url_name:
        return "its cover does not name the company"
    # a search hit can be a namesake's: 'Pepperl + Fuchs A/S' for FUCHS SE, 'Comet Bidco Limited'
    if need_name and (m := FOREIGN_ENTITY.search(" ".join(cover.split())[:400])) \
            and not re.search(r"\bA/?S\b|bidco", name, re.I):
        return f"its cover is another entity's ({m.group(0)})"
    return None


def save_annual_pdf(t, lib: rl.ReportRetriever, year: int, path: Path, url: str, how: str) -> Path:
    import datetime as dt
    import shutil
    c = t.company
    dest, region = annual_dest(lib, c.name, c.country, year, "pdf")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        shutil.copy2(path, dest)
    rl.add_report(lib.root, {
        "company": c.name, "country": c.country, "region": region, "report_type": "Annual",
        "format": "pdf", "file_name": dest.name, "drive_link": None, "cdp_company_id": None,
        "lei": c.lei, "period_end": None, "in_scope_28Oct": None, "came_from": url,
        "added_by": f"fetch_annual_reports ({how})", "added_at": dt.date.today().isoformat()})
    return dest


def fetch_url_annual(t, lib: rl.ReportRetriever, year: int, url: str, tmp: Path, year_check: bool = True) -> str:
    """A report link found by hand (--urls): downloaded and saved unless its cover says another
    year, it is too short or a financing subsidiary's. No credits. year_check=False for a report
    checked by hand whose title names the year it starts in (Burckhardt's 'Annual Report 2024' is
    the year to 31 March 2025)."""
    p = download_pdf(url, tmp)
    if not p:
        return f"link is not a PDF: {url}"
    why = check_annual_pdf(p, t.company.name, year if year_check else 0, need_year=False, need_name=False)
    if why and not (not year_check and why.startswith("its cover says")):
        return f"link refused, {why}: {url}"
    save_annual_pdf(t, lib, year, p, url, "url")
    return "fetched from link (0 credits)"


def fetch_search_annual(t, lib: rl.ReportRetriever, year: int, cap: int, tmp: Path, tries: int = 3) -> str:
    """The annual report found by a web search (--search): '<name> annual report <year> pdf', then
    for DE/AT/CH '<name> Geschäftsbericht <year> pdf' (2 Firecrawl credits per search). The first
    `tries` PDF results of each are downloaded (free) and the first whose cover names the company
    and FY<year> is saved."""
    from .config import load_settings
    from .firecrawl_client import CreditBudgetExceeded, FirecrawlClient
    c = t.company
    fc = FirecrawlClient(load_settings(), max_credits=cap)
    queries = [f"{search_name(c.name)} annual report {year} pdf"]
    if (c.country or "") in ("DE", "AT", "CH", "LI"):
        queries.append(f"{search_name(c.name)} Geschäftsbericht {year} pdf")
    seen, refused = set(), []
    try:
        for q in queries:
            hits = fc.search(q, limit=10)
            pdfs = [h for h in hits if h.get("url") and h["url"] not in seen
                    and (".pdf" in h["url"].lower() or "pdf" in (h.get("title") or "").lower())
                    and not NOT_ANNUAL.search(h["url"] + " " + (h.get("title") or ""))]
            pdfs.sort(key=lambda h: str(year) not in h["url"])     # this year's first
            for h in pdfs[:tries]:
                seen.add(h["url"])
                p = download_pdf(h["url"], tmp)
                if not p:
                    refused.append(f"not a PDF {h['url'][-60:]}")
                    continue
                why = check_annual_pdf(p, c.name, year, need_year=True, need_name=True, url=h["url"])
                if why:
                    refused.append(f"{why} {h['url'][-60:]}")
                    continue
                save_annual_pdf(t, lib, year, p, h["url"], "search")
                return f"fetched from search ({fc.credits.total} credits)"
    except CreditBudgetExceeded:
        return f"credit cap ({fc.credits.total})"
    return (f"no FY{year} annual report in search results ({fc.credits.total} credits)"
            + (f"; refused: {' | '.join(refused[:4])}" if refused else ""))


RATE_LIMIT_TRIES, RATE_LIMIT_WAIT = 4, 60     # seconds, times the attempt number
CREDITS = re.compile(r"\((\d+) credits\)|credit cap \((\d+)\)")


def credits_in(note: str) -> int:
    return sum(int(a or b) for a, b in CREDITS.findall(note or ""))


class Budget:
    """Firecrawl credits left for the run (threads share it)."""

    def __init__(self, total: int | None):
        self.total, self.spent, self._lock = total, 0, threading.Lock()

    def left(self) -> bool:
        with self._lock:
            return self.total is None or self.spent < self.total

    def spend(self, n: int) -> None:
        with self._lock:
            self.spent += n


def fetch_one(t, lib: rl.ReportRetriever, year: int, dry: bool = False, web: bool = False,
              site: str | None = None, cap: int = 10, budget: Budget | None = None,
              read_cover: bool = True, url: str | None = None, search: bool = False,
              esef: bool = True, tmp: Path | None = None) -> dict:
    """One company: its FY<year> annual report if there is none on disk. Returns the CSV row.
    url: a report link found by hand (fetched instead of anything else); search: a web search
    after ESEF/web; esef=False skips the ESEF lookup (already tried)."""
    c = t.company
    row = {"company_id": c.company_id, "company_name": c.name, "country": c.country or "", "credits": 0}
    found, _ = rl.local_reports(lib, c.name, c.country, c.lei)
    if "Annual" in found:
        rep = found["Annual"]
        y, how = report_year(rep, read_cover)
        if y is None or y == year:
            return row | {"status": "already local", "saved_as": rep.file_name,
                          "note": "" if y else f"year not checked ({how})"}
        return row | {"status": f"not FY{year} on disk", "saved_as": rep.file_name,
                      "note": f"FY{y} by {how}; left alone (a new FY{year} file would take its name)"}
    if dry:
        return row | {"status": "would fetch", "note": "LEI " + (c.lei or "to look up in GLEIF")
                      + ("; then the website" if web else "")}
    tmp = tmp or OUTPUT_DIR / "annual_downloads"
    if url:
        url, year_check = (url, True) if isinstance(url, str) else url
        got = fetch_url_annual(t, lib, year, url, tmp, year_check)
        row["note"] = "link: " + got
        if got.startswith("fetched"):
            dest, _ = annual_dest(lib, c.name, c.country, year, "pdf")
            return row | {"status": "fetched (link)", "saved_as": str(dest.relative_to(lib.root))}
        return row | {"status": "not found"}
    notes = []
    got = fetch_esef_annual(t, lib, year) if esef else "skipped"
    notes.append("ESEF: " + got)
    ext = "xhtml"
    if not got.startswith("fetched") and search:
        if budget and not budget.left():
            notes.append("search: run credit limit reached")
        else:
            s = fetch_search_annual(t, lib, year, cap, tmp)
            row["credits"] = credits_in(s)
            if budget:
                budget.spend(row["credits"])
            notes.append("search: " + s)
            if s.startswith("fetched"):
                row["note"] = "; ".join(notes)
                dest, _ = annual_dest(lib, c.name, c.country, year, "pdf")
                return row | {"status": "fetched (search)", "saved_as": str(dest.relative_to(lib.root))}
    if not got.startswith("fetched") and web:
        if budget and not budget.left():
            notes.append("web: run credit limit reached")
        else:
            w = fetch_web_annual(t, lib, year, site or c.website, cap)
            row["credits"] += credits_in(w)
            if budget:
                budget.spend(credits_in(w))
            notes.append("web: " + w)
            got, ext = w, "pdf"
    row["note"] = "; ".join(notes)
    if got.startswith("fetched"):
        dest, _ = annual_dest(lib, c.name, c.country, year, ext)
        return row | {"status": "fetched (ESEF)" if ext == "xhtml" else "fetched (web)",
                      "saved_as": str(dest.relative_to(lib.root))}
    return row | {"status": "not found"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m extractor.fetch_annual_reports", description=__doc__.split("\n")[0])
    p.add_argument("csv", type=Path, help="company list (as for extractor.datapoints)")
    p.add_argument("--root", default=rl.default_root(), help="the 2025 Reports folder (default: LOCAL_REPORTS_DIR)")
    p.add_argument("--country", help="only these countries, e.g. AT,DE")
    p.add_argument("--only", help="comma-separated company_ids")
    p.add_argument("--limit", type=int)
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--dry-run", action="store_true", help="list who would be fetched; fetch nothing")
    p.add_argument("--web", action="store_true",
                   help="no ESEF filing of the year: look on the company's website (Firecrawl credits)")
    p.add_argument("--search", action="store_true",
                   help="no ESEF filing: a web search for the report PDF (2 credits per search, at most 2)")
    p.add_argument("--no-esef", action="store_true", help="skip the ESEF lookup (already tried)")
    p.add_argument("--urls", type=Path,
                   help="CSV company_id,url: report links found by hand, fetched as they are (no credits)")
    p.add_argument("--sites", type=Path,
                   help="CSV company_id,website: websites found by hand (override find_rem's)")
    p.add_argument("--max-credits-per-company", type=int, default=10)
    p.add_argument("--max-run-credits", type=int, help="stop the web search once the run has spent this many")
    p.add_argument("--no-cover-check", action="store_true",
                   help="trust an annual report on disk without a period end (don't read its cover)")
    p.add_argument("--workers", type=int, default=4, help="companies at once (default 4)")
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    if not a.root or not (Path(a.root) / rl.INDEX_FILE).is_file():
        p.error("set LOCAL_REPORTS_DIR in .env or pass --root")
    OUTPUT_DIR.mkdir(exist_ok=True)
    out = a.out or OUTPUT_DIR / f"fetch_annual_{a.csv.stem}.csv"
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
    # websites found by find_rem_reports (output/find_rem_<list>.csv) save a search
    sites = {}
    found_csv = OUTPUT_DIR / f"find_rem_{a.csv.stem}.csv"
    if found_csv.exists():
        with open(found_csv, encoding="utf-8-sig") as f:
            sites = {r["company_id"]: r.get("website") or None for r in csv.DictReader(f)}
    if a.sites:
        with open(a.sites, encoding="utf-8-sig") as f:
            sites |= {r["company_id"]: r["website"] for r in csv.DictReader(f) if r.get("website")}
    urls = {}
    if a.urls:
        with open(a.urls, encoding="utf-8-sig") as f:
            # optional column skip_year_check=yes: the title names the year's start (checked by hand)
            urls = {r["company_id"]: (r["url"], (r.get("skip_year_check") or "").lower() != "yes")
                    for r in csv.DictReader(f) if r.get("url")}
    budget = Budget(a.max_run_credits)
    lib = retriever(a.root)
    print(f"{len(targets)} companies; results in {out}", flush=True)
    rows: dict[str, dict] = {}
    lock = threading.Lock()

    def one(t):
        # filings.xbrl.org answers 429 when several runs query it at once: wait and try again
        for attempt in range(RATE_LIMIT_TRIES):
            try:
                r = fetch_one(t, lib, a.year, a.dry_run, a.web, sites.get(t.company.company_id),
                              a.max_credits_per_company, budget, not a.no_cover_check,
                              url=urls.get(t.company.company_id), search=a.search, esef=not a.no_esef)
                break
            except Exception as e:  # noqa: BLE001 - one company's failure doesn't stop the run
                if "429" in str(e) and attempt < RATE_LIMIT_TRIES - 1:
                    log.warning("%s: %s; waiting %ss", t.company.company_id, e, RATE_LIMIT_WAIT * (attempt + 1))
                    time.sleep(RATE_LIMIT_WAIT * (attempt + 1))
                    continue
                log.exception("%s failed", t.company.company_id)
                r = {"company_id": t.company.company_id, "company_name": t.company.name,
                     "country": t.company.country or "", "status": "error", "note": str(e)[:150], "credits": 0}
                break
        with lock:
            rows[t.company.company_id] = r
            print(f"[{len(rows)}/{len(targets)}] {t.company.name} ({t.company.country}): {r['status']}"
                  + (f" - {r['note'][:120]}" if r.get("note") and r["status"] != "already local" else ""), flush=True)
            with open(out, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows[x.company.company_id] for x in targets if x.company.company_id in rows)
        return r

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max(1, a.workers)) as pool:
        list(pool.map(one, targets))
    counts = collections.Counter(r["status"] for r in rows.values())
    retriever(a.root)       # rebuild the index with the new files
    print("Done: " + ", ".join(f"{v} {k}" for k, v in counts.most_common())
          + f"; {budget.spent} Firecrawl credits")
    return 0


if __name__ == "__main__":
    sys.exit(main())
