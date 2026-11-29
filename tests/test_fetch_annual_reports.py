"""extractor/fetch_annual_reports.py: the FY annual report for companies with none on disk,
ESEF first, the website only with --web, and an older-year report on disk not counted."""

from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from extractor import esef, fetch_annual_reports as fa, report_library as rl
from extractor.batch import Company
from extractor.datapoints import Target


def rep(path="x.pdf", period_end=None, name="DE_Acme_FY2025_Annual.pdf"):
    return rl.Report(company="Acme AG", country="DE", region="DACH", report_type="Annual", format="pdf",
                     file_name=name, path=path, lei=None, cdp_company_id=None, period_end=period_end,
                     drive_link=None, in_scope_28Oct=None)


def test_cover_year():
    assert fa.cover_year("Annual Report and Accounts for the year ended 31 March 2026") == 2026
    assert fa.cover_year("Geschäftsbericht 2025  Acme AG") == 2025
    assert fa.cover_year("Annual Report 2024/25") == 2025
    assert fa.cover_year("Geschäftsbericht 2024/2025") == 2025
    assert fa.cover_year("Annual Report 2024|25 of AGRANA") == 2025      # year to February 2025
    assert fa.cover_year("Geschäftsbericht 2024–25") == 2025
    assert fa.cover_year("Rapport annuel 2025") == 2025
    # 'year ended' decides over a title's year
    assert fa.cover_year("Annual Report 2025. For the year ended 30 June 2026") == 2026
    # the year before the title; a later 'annual report 2026' (next year's AGM) doesn't win (VZ Holding)
    assert fa.cover_year("VZ Group 2025 Annual report Key figures ... the annual report 2026 will") == 2025
    assert fa.cover_year("ANNUAL FINANCIAL REPORT BUSINESS YEAR 2024/2025 CONTENTS") == 2025   # DO & CO
    assert fa.cover_year("2025 Jahresabschluss und zusammengefasster Lagebericht der Viscom SE") == 2025
    assert fa.cover_year("Accelerating into 2026 Annual Report 2025 Table of Contents") == 2025          # Kuros
    assert fa.cover_year("GESCHÄFTS- BERICHT 2024/25 ... Ausblick Geschäftsjahr 2025/26") == 2025       # TKMS
    assert fa.cover_year("Medartis | Annual Report 2024 ANNUAL REPORT l 2025 ... Annual Report 2025") == 2025
    assert fa.cover_year("Welcome to Acme") is None


def test_report_year_period_end_first(tmp_path):
    assert fa.report_year(rep(period_end="2026-03-31")) == (2026, "period end 2026-03-31")
    f = tmp_path / "a.xhtml"
    f.write_text("<html><body><h1>Annual report 2025</h1></body></html>", encoding="utf-8")
    assert fa.report_year(rep(str(f))) == (2025, "cover")
    assert fa.report_year(rep(str(f)), read_cover=False) == (None, "no period end")


def test_credits_in():
    assert fa.credits_in("ESEF: no ESEF filing; web: fetched from web (7 credits)") == 7
    assert fa.credits_in("web: credit cap (11)") == 11
    assert fa.credits_in("ESEF: no LEI") == 0


@pytest.fixture
def setup(monkeypatch, tmp_path):
    calls = []
    lib = NS(root=str(tmp_path))
    on_disk = {}
    monkeypatch.setattr(fa.rl, "local_reports", lambda lib_, name, cc, lei: (on_disk, ""))
    monkeypatch.setattr(fa, "annual_dest", lambda lib_, name, cc, year, ext: (
        tmp_path / "DACH" / "Germany" / "Annual" / f"DE_Acme_FY{year}_Annual.{ext}", "DACH"))
    esef_result = ["no ESEF filing"]
    web_result = ["fetched from web (6 credits)"]
    monkeypatch.setattr(fa, "fetch_esef_annual", lambda t, l, y: calls.append("esef") or esef_result[0])
    monkeypatch.setattr(fa, "fetch_web_annual", lambda t, l, y, site, cap: calls.append(("web", site, cap)) or web_result[0])
    t = Target(Company("acme", "Acme AG", "DE", website="https://acme.de"))
    return NS(lib=lib, on_disk=on_disk, calls=calls, t=t, esef=esef_result, web=web_result)


def test_esef_only_without_web(setup):
    r = fa.fetch_one(setup.t, setup.lib, 2025)
    assert setup.calls == ["esef"] and r["status"] == "not found" and r["credits"] == 0


def test_esef_found(setup):
    setup.esef[0] = "fetched ESEF 2025-12-31"
    r = fa.fetch_one(setup.t, setup.lib, 2025, web=True)
    assert setup.calls == ["esef"]
    assert r["status"] == "fetched (ESEF)" and r["saved_as"].endswith("DE_Acme_FY2025_Annual.xhtml")


def test_web_after_esef(setup):
    budget = fa.Budget(100)
    r = fa.fetch_one(setup.t, setup.lib, 2025, web=True, cap=8, budget=budget)
    assert setup.calls == ["esef", ("web", "https://acme.de", 8)]
    assert r["status"] == "fetched (web)" and r["credits"] == 6 and budget.spent == 6
    assert r["saved_as"].endswith("_Annual.pdf")


def test_run_credit_limit(setup):
    budget = fa.Budget(10)
    budget.spend(10)
    r = fa.fetch_one(setup.t, setup.lib, 2025, web=True, budget=budget)
    assert setup.calls == ["esef"] and "run credit limit" in r["note"]


def test_fy2025_on_disk_is_kept(setup):
    setup.on_disk["Annual"] = rep(period_end="2025-12-31")
    r = fa.fetch_one(setup.t, setup.lib, 2025, web=True)
    assert r["status"] == "already local" and setup.calls == []


def test_other_year_on_disk_is_reported_not_replaced(setup):
    setup.on_disk["Annual"] = rep(period_end="2026-03-31")
    r = fa.fetch_one(setup.t, setup.lib, 2025, web=True)
    assert r["status"] == "not FY2025 on disk" and "FY2026" in r["note"] and setup.calls == []


def test_dry_run_fetches_nothing(setup):
    r = fa.fetch_one(setup.t, setup.lib, 2025, dry=True, web=True)
    assert r["status"] == "would fetch" and setup.calls == []


def test_esef_prefers_english_filing(monkeypatch):
    zh = {"period_end": "2025-12-31", "json_url": "/a/zh.json", "report_url": "/a/reports/hsbc-2025-12-31-zh.xhtml"}
    en = {"period_end": "2025-12-31", "json_url": "/a/en.json", "report_url": "/a/reports/hsbc-2025-12-31-en.xhtml"}
    old = {"period_end": "2024-12-31", "json_url": "/a/old.json", "report_url": "/a/reports/hsbc-2024-12-31-en.xhtml"}
    monkeypatch.setattr(esef, "list_filings", lambda lei: [zh, en, old])
    asked = []

    class R:
        def __init__(self, url):
            self.url = url

        def json(self):
            return {"facts": {}}
    monkeypatch.setattr(esef, "_get", lambda url, *a, **k: asked.append(url) or R(url))
    monkeypatch.setattr(esef, "annual_figures", lambda facts, pe: {"total_assets": 1})
    f = esef.latest_annual_filing("LEI", 2025)
    assert f.report_url.endswith("-en.xhtml") and asked[0].endswith("/a/en.json")


def test_year_pdf_in_annual_report_folder_ranks_first():
    """ATOSS: the 2025 PDF sits in the report's folder under a name without 'annual report';
    it goes before the reports pages that link to it."""
    from extractor import documents as d
    t = d.DOC_TYPES["annual_report"]
    urls = {"https://www.atoss.com/de/geschaeftsberichte": "Geschäftsberichte",
            "https://www.atoss.com/de/geschaeftsbericht/2025-produktivitaet-neu-entfesseln": "Geschäftsbericht 2025",
            "https://www.atoss.com/en/annual-report/2025-unleashing-productivity/assets//"
            "2025unleashingproductivity_2026-03-10_07-20-10.pdf": "",
            "https://www.atoss.com/en/annual-report/2024-the-future-is-on-our-side_0/assets//"
            "2024thefutureisonourside_2025-03-21_08-37-05.pdf": ""}
    cands = [c for c in (d.classify(u, t, x, 2025) for u, x in urls.items()) if c]
    best = max(cands, key=lambda c: d._rank(c, 2025))
    assert best.url.endswith("2025unleashingproductivity_2026-03-10_07-20-10.pdf")


def test_financing_subsidiary_cover_refused():
    from extractor.extract_rem_sections import financing_subsidiary
    assert financing_subsidiary("BMW Finance N.V.\nAnnual Report 2025\nAnnual Management Report",
                                "BAY.MOTOREN WERKE AG ST") == "BMW Finance N.V."
    assert financing_subsidiary("Commerzbank The bank at your side 2025 Annual Report", "COMMERZBANK AG") is None
    assert financing_subsidiary("Annual Report 2025 Key figures", "Accelleron Industries AG") is None
    assert financing_subsidiary("Intermediate Capital plc Annual Report 2025", "Intermediate Capital Group plc") is None


def test_cover_year_two_digit_split():
    from extractor.fetch_annual_reports import cover_year
    assert cover_year("+ 1 1 ANNUAL REPORT 25 26 3 This is Barry Callebaut 4 Key Figures") == 2026
    assert cover_year("Annual report 24 25 Contents") == 2025


def test_names_company():
    assert fa.name_tokens("DT.TELEKOM AG NA") >= {"telekom"}
    assert fa.names_company("Deutsche Telekom Das Geschäftsjahr 2025", "DT.TELEKOM AG NA")
    assert fa.names_company("Württembergische Konzern Geschäftsbericht 2025", "WUESTENROT+WUERTTEMBERGISCHE AG O.N.")
    assert not fa.names_company("Berner Oberland-Bahnen AG Geschäftsbericht 2025", "Jungfraubahn Holding AG")
    assert fa.search_name("BAY.MOTOREN WERKE AG ST") == "BAY.MOTOREN WERKE AG"


def _pdf(path, pages, first):
    import pymupdf
    d = pymupdf.open()
    for i in range(pages):
        d.new_page().insert_text((72, 72), first if i == 0 else f"page {i}")
    d.save(path)
    return path


def test_check_annual_pdf(tmp_path):
    ok = _pdf(tmp_path / "a.pdf", 30, "Acme AG Annual Report 2025")
    assert fa.check_annual_pdf(ok, "Acme AG", 2025, True, True) is None
    assert "FY2026" in fa.check_annual_pdf(_pdf(tmp_path / "b.pdf", 30, "Acme AG Annual Report 2025/26"), "Acme AG", 2025, True, True)
    assert "pages" in fa.check_annual_pdf(_pdf(tmp_path / "c.pdf", 5, "Acme AG Annual Report 2025"), "Acme AG", 2025, True, True)
    assert "name" in fa.check_annual_pdf(_pdf(tmp_path / "d.pdf", 30, "Other Corp Annual Report 2025"), "Acme AG", 2025, True, True)
    assert "no year" in fa.check_annual_pdf(_pdf(tmp_path / "e.pdf", 30, "Acme AG Annual Report"), "Acme AG", 2025, True, True)
    assert fa.check_annual_pdf(tmp_path / "e.pdf", "Acme AG", 2025, False, False) is None


def test_link_is_fetched_without_esef_or_search(setup, monkeypatch, tmp_path):
    saved = []
    monkeypatch.setattr(fa, "download_pdf", lambda url, folder: _pdf(tmp_path / "x.pdf", 30, "Acme AG Annual Report 2025"))
    monkeypatch.setattr(fa, "save_annual_pdf", lambda t, lib, y, p, url, how: saved.append((url, how)))
    r = fa.fetch_one(setup.t, setup.lib, 2025, url="https://acme.de/ar25.pdf", search=True, tmp=tmp_path)
    assert r["status"] == "fetched (link)" and setup.calls == [] and saved == [("https://acme.de/ar25.pdf", "url")]


def test_search_takes_the_first_good_pdf(setup, monkeypatch, tmp_path):
    class FC:
        def __init__(self, *a, **k):
            self.credits = NS(total=0)

        def search(self, q, limit):
            self.credits.total += 2
            return [{"url": "https://acme.de/halfyear-2025.pdf", "title": ""},
                    {"url": "https://acme.de/ar-2024.pdf", "title": ""},
                    {"url": "https://acme.de/ar-2025.pdf", "title": ""}]
    import extractor.firecrawl_client as fcm
    import extractor.config as cfg
    monkeypatch.setattr(fcm, "FirecrawlClient", FC)
    monkeypatch.setattr(cfg, "load_settings", lambda: None)
    got = []
    pdfs = {"https://acme.de/ar-2024.pdf": "Acme AG Annual Report 2024", "https://acme.de/ar-2025.pdf": "Acme AG Annual Report 2025"}
    monkeypatch.setattr(fa, "download_pdf", lambda url, folder: got.append(url) or _pdf(tmp_path / f"{len(got)}.pdf", 30, pdfs[url]))
    monkeypatch.setattr(fa, "save_annual_pdf", lambda t, lib, y, p, url, how: None)
    r = fa.fetch_one(setup.t, setup.lib, 2025, search=True, esef=False, budget=fa.Budget(50), tmp=tmp_path)
    assert r["status"] == "fetched (search)" and r["credits"] == 2
    assert got == ["https://acme.de/ar-2025.pdf"]          # this year's first; the half-year one skipped


def test_url_says():
    assert fa.url_says("https://www.polypeptide.com/ar/25/app/uploads/PPG_Annual_Report_2025.pdf", "PolyPeptide Group AG", 2025) == (True, True)
    assert fa.url_says("https://www.galderma.com/sites/2026-03/galderma_ar_2025_consolidated-doc_8b_260304_-_full.pdf", "Galderma Group AG", 2025) == (True, True)
    assert fa.url_says("https://x.com/GB2025.pdf", "Acme AG", 2025) == (True, False)
    assert fa.url_says("https://x.com/Annual_Report_2025_26_en.pdf", "Acme AG", 2025)[0] is False
    assert fa.url_says("https://x.com/annual-report-2024.pdf", "Acme AG", 2025)[0] is False
    assert fa.url_says("https://x.com/2025-annual-report.pdf", "Acme AG", 2025)[0] is True


def test_link_stands_in_for_an_image_cover(tmp_path):
    p = _pdf(tmp_path / "a.pdf", 30, "Contents Letter to shareholders")
    assert fa.check_annual_pdf(p, "PolyPeptide Group AG", 2025, True, True) == "no year on its cover"
    assert fa.check_annual_pdf(p, "PolyPeptide Group AG", 2025, True, True,
                               url="https://www.polypeptide.com/ar/PPG_Annual_Report_2025.pdf") is None
    q = _pdf(tmp_path / "b.pdf", 30, "Acme Annual Report 2025/26")
    assert "FY2026" in fa.check_annual_pdf(q, "Acme AG", 2025, True, True, url="https://acme.de/annual_report_2025.pdf")


def test_search_refuses_namesakes(tmp_path):
    p = _pdf(tmp_path / "a.pdf", 30, "Pepperl + Fuchs A/S Annual report 2025 CVR No. 13387540")
    assert "another entity" in fa.check_annual_pdf(p, "FUCHS SE O.N.", 2025, True, True)
    q = _pdf(tmp_path / "b.pdf", 30, "JPMorgan Chase Annual Report 2025")
    assert "does not name" in fa.check_annual_pdf(q, "C Capital Holdings AG", 2025, True, True)
    assert fa.check_annual_pdf(q, "C Capital Holdings AG", 2025, False, False) is None
    assert fa.NOT_ANNUAL.search("SF Urban Properties Semi-annual Report 2025")
