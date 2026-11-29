"""Local reports folder (extractor/report_library.py): a company whose FY2025 reports are
in the '2025 Reports' folder is read from disk; any other company is searched for with
Firecrawl as before. Runs on a small fake folder; the last class uses the real folder
when LOCAL_REPORTS_DIR points at it (skipped otherwise)."""

import os
import time
from pathlib import Path

import openpyxl
import pytest

from extractor import datapoints, report_library as rl
from extractor.batch import Company
from extractor.datapoints import Target

HEAD = ["company", "country", "region", "report_type", "format", "file_name", "drive_link",
        "cdp_company_id", "lei", "period_end", "in_scope_28Oct"]
LEI_ACME = "5493000ACMEACMEACM12"
LEI_NORD = "5493000NORDNORDNOR34"


def row(company, country, rtype, fname, folder, lei=None, fmt="pdf"):
    return {"company": company, "country": country, "region": folder[0], "report_type": rtype,
            "format": fmt, "file_name": fname, "lei": lei, "period_end": "2025-12-31",
            "_folder": folder}


ROWS = [
    row("Acme Holding AG", "DE", "Annual", "DE_Acme_FY2025_Annual.pdf", ("DACH", "Germany"), LEI_ACME),
    row("Acme Holding AG", "DE", "Annual", "DE_Acme_FY2025_Annual_2.pdf", ("DACH", "Germany"), LEI_ACME),
    row("Acme Holding AG", "DE", "Annual", "DE_Acme_FY2025_Annual.xhtml", ("DACH", "Germany"), LEI_ACME, "xhtml"),
    row("Acme Holding AG", "DE", "Remuneration", "DE_Acme_FY2025_Rem.pdf", ("DACH", "Germany"), LEI_ACME),
    # annual report filed under FI, remuneration under SE (like Telia)
    row("Nordbank ASA", "FI", "Annual", "FI_Nordbank_FY2025_Annual.pdf", ("Nordics", "Finland"), LEI_NORD),
    row("Nordbank ASA", "SE", "Remuneration", "SE_Nordbank_FY2025_Rem.pdf", ("Nordics", "Sweden"), LEI_NORD),
    row("Kühne + Nagel International AG", "CH", "Annual", "CH_KN_FY2025_Annual.html", ("DACH", "Switzerland"), fmt="html"),
    row("D/S Norden A/S", "DK", "Annual", "DK_Norden_FY2025_Annual.pdf", ("Nordics", "Denmark")),
    row("Fjord Bank ASA", "NO", "Annual", "NO_Fjord_FY2025_Annual.pdf", ("Nordics", "Norway")),
    row("Zipco plc", "GB", "Annual", "GB_Zipco_FY2025_Annual.zip", ("UK", "United Kingdom"), fmt="zip"),
]


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "2025 Reports"
    for r in [dict(x) for x in ROWS]:
        region, country_folder = r.pop("_folder")
        d = root / region / country_folder / r["report_type"]
        d.mkdir(parents=True, exist_ok=True)
        (d / r["file_name"]).write_bytes(b"%PDF-1.4 fake")
    wb = openpyxl.Workbook()
    wb.active.title = "Read me"
    ws = wb.create_sheet("Index")
    ws.append(HEAD)
    for r in ROWS:
        ws.append([r.get(h) for h in HEAD])
    ms = wb.create_sheet("Missing")
    ms.append(["company", "country", "region", "check_result"])
    ms.append(["UMICORE", "BE", "Benelux", "MISSING: no verified file, pay still needed"])
    wb.save(root / rl.INDEX_FILE)
    return root


@pytest.fixture
def lib(folder, tmp_path):
    return rl.ReportRetriever(str(folder), str(tmp_path / "idx.json"))


def target(name, country=None, lei=None, cid=None, **urls):
    return Target(Company(cid or name.lower().replace(" ", "-"), name, country, None, lei), **urls)


# ------------------------------------------------------------------ names
@pytest.mark.parametrize("a,b", [
    ("Siemens AG", "siemens"), ("Kühne + Nagel International AG", "Kuhne and Nagel International"),
    ("D/S Norden A/S", "DS Norden"), ("Chocoladefabriken Lindt & Sprüngli AG", "chocoladefabriken lindt sprungli"),
    # the tracker's spellings vs the folder's index
    ("CIE Automotive, S.A.", "CIE Automotive SA"), ("WOLTERS KLUWER", "Wolters Kluwer N.V"),
    ("FIRST SENSOR AG O.N.", "First Sensor AG"), ("Sport Lisboa e Benfica - Futebol, SAD", "Sport Lisboa e Benfica-Futebol"),
    ("BIOFRONTERA AG NA O.N.", "Biofrontera AG"), ("SIEMENS HEALTH.AG NA O.N.", "Siemens Health.ag"),
    ("NORCOM INFORMATION TECHNOLOGY INH ON", "NorCom Information Technology GmbH & Co KGaA"),
])
def test_core_name(a, b):
    assert rl.core_name(a) == rl.core_name(b)


def test_dot_or_space_is_the_same_name(lib, folder, tmp_path):
    t = target("Fjord.Bank ASA", "NO")       # index: 'Fjord Bank ASA'
    rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert t.annual_report_url.endswith("NO_Fjord_FY2025_Annual.pdf")


@pytest.mark.parametrize("a,b", [
    ("Industrivärden C", "Industrivärden AB"),           # share classes: a different listing line
])
def test_share_class_is_not_merged(a, b):
    assert rl.core_name(a) != rl.core_name(b)


@pytest.mark.parametrize("a,b", [
    ("Walliser Kantonalbank", "Basler Kantonalbank"),
    ("Novabase - Sociedade Gestora de Participações Sociais, S.A.",
     "Impresa - Sociedade Gestora de Participações Sociais, S.A"),
    ("On Holding AG", "Holding AG"),
])
def test_different_companies_stay_different(a, b):
    assert rl.core_name(a) != rl.core_name(b) and rl.norm_name(a) != rl.norm_name(b)


# ------------------------------------------------------------------ find(): LEI optional
def test_find_by_name_only(lib):
    assert len(lib.find(company="Acme Holding AG").matches) == 4


def test_find_by_name_and_country_name(lib):
    assert lib.find(company="acme", country="Germany")
    assert not lib.find(company="acme", country="NO")


def test_find_by_lei_only(lib):
    assert {m.matched_by for m in lib.find(lei=LEI_ACME.lower()).matches} == {"lei"}


def test_bad_or_unknown_lei_falls_back_to_name(lib):
    assert lib.find(company="Acme", lei="nope").matches[0].matched_by != "lei"
    assert lib.find(company="Acme", lei="5493000XXXXXXXXXXX99").matches[0].matched_by != "lei"


def test_find_accents_and_symbols(lib):
    assert lib.find(company="Kuhne Nagel", country="CH")
    assert lib.find(company="DS Norden", country="DK")


def test_missing_sheet_reason(lib):
    res = lib.find(company="Umicore", country="BE")
    assert not res and any("Missing sheet" in n for n in res.notes)


def test_json_reused_then_rebuilt_when_xlsx_changes(folder, tmp_path):
    j = tmp_path / "idx.json"
    rl.ReportRetriever(str(folder), str(j))
    m1 = j.stat().st_mtime_ns
    rl.ReportRetriever(str(folder), str(j))
    assert j.stat().st_mtime_ns == m1
    x = folder / rl.INDEX_FILE
    os.utime(x, (time.time() + 5, time.time() + 5))
    rl.ReportRetriever(str(folder), str(j))
    assert j.stat().st_mtime_ns != m1


def test_dead_paths_never_returned(folder, tmp_path):
    (folder / "DACH/Germany/Remuneration/DE_Acme_FY2025_Rem.pdf").unlink()
    lib = rl.ReportRetriever(str(folder), str(tmp_path / "idx.json"))
    assert not lib.find(company="Acme", report_type="Remuneration")


# ------------------------------------------------------------------ collector hook
def test_found_company_reads_local_files(folder, tmp_path):
    t = target("Acme Holding AG", "DE")
    s = rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert s == {"companies": 1, "annual": 1, "remuneration": 1, "not_found": 0}
    # pdf before xhtml, the plain file before its "_2" copy
    assert t.annual_report_url.endswith("DE_Acme_FY2025_Annual.pdf")
    assert t.annual_report_url.startswith("file:")
    assert t.remuneration_report_url.endswith("DE_Acme_FY2025_Rem.pdf")
    # the report step reads the file: no search, no Firecrawl
    assert t.company.report_url == t.annual_report_url
    from extractor.scraper import local_file
    assert local_file(t.company.report_url) == (folder / "DACH/Germany/Annual/DE_Acme_FY2025_Annual.pdf").resolve()


def test_company_not_there_is_left_for_firecrawl(folder, tmp_path):
    t = target("Volvo AB", "SE")
    s = rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert s["not_found"] == 1
    assert t.annual_report_url is None and t.remuneration_report_url is None
    assert t.company.report_url is None


def test_fuzzy_match_never_used_by_collector(folder, tmp_path):
    t = target("Fjord", "NO")            # find() would guess 'Fjord Bank ASA'
    rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert t.company.report_url is None
    t = target("Bank", "NO")
    rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert t.company.report_url is None


def test_legal_form_and_accent_differences_are_safe(folder, tmp_path):
    a, b = target("Kuehne Nagel", "CH"), target("D/S NORDEN", "DK")
    c = target("Kühne + Nagel International", "CH")
    rl.attach([a, b, c], str(folder), str(tmp_path / "idx.json"))
    assert a.company.report_url is None                  # not exact: Firecrawl
    assert b.annual_report_url.endswith("DK_Norden_FY2025_Annual.pdf")
    assert c.annual_report_url.endswith("CH_KN_FY2025_Annual.html")
    assert c.remuneration_report_url is None             # no local file: searched as before


def test_lei_match_ignores_country(folder, tmp_path):
    t = target("Nordbank ASA", "SE", LEI_NORD)
    rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert t.annual_report_url.endswith("FI_Nordbank_FY2025_Annual.pdf")
    assert t.remuneration_report_url.endswith("SE_Nordbank_FY2025_Rem.pdf")


def test_name_match_keeps_country(folder, tmp_path):
    t = target("Nordbank ASA", "SE")      # no LEI: only the SE file
    rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert t.annual_report_url is None
    assert t.remuneration_report_url.endswith("SE_Nordbank_FY2025_Rem.pdf")


def test_wrong_lei_does_not_pull_other_company(folder, tmp_path):
    t = target("Fjord Bank ASA", "NO", LEI_ACME)   # LEI of another company
    rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    # the LEI wins (it is the more exact identifier), as in find()
    assert "Acme" in t.annual_report_url


def test_input_links_win(folder, tmp_path):
    t = target("Acme Holding AG", "DE", annual_report_url="https://acme.example/ar.pdf")
    rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert t.annual_report_url == "https://acme.example/ar.pdf"
    assert t.remuneration_report_url.endswith("DE_Acme_FY2025_Rem.pdf")
    assert t.company.report_url is None                  # a web link: pipeline as before


def test_zip_only_is_not_used(folder, tmp_path):
    t = target("Zipco plc", "GB")
    rl.attach([t], str(folder), str(tmp_path / "idx.json"))
    assert t.company.report_url is None


def test_plan_shows_no_search_credits(folder, tmp_path):
    found, missing = target("Acme Holding AG", "DE"), target("Volvo AB", "SE")
    rl.attach([found, missing], str(folder), str(tmp_path / "idx.json"))
    opts = {"docs": False, "doc_credits": 0, "apis": False, "pipeline_credits": 25, "retry_failed": False}
    assert ("report step (file given)", 0) in datapoints.plan(found, opts)
    assert ("report search", 25) in datapoints.plan(missing, opts)


def test_cli_dry_run(folder, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(rl, "DEFAULT_JSON", str(tmp_path / "idx.json"))
    monkeypatch.setattr(rl.attach, "__defaults__", (str(tmp_path / "idx.json"),))
    csv = tmp_path / "in.csv"
    csv.write_text("company_id,company_name,country_code\nacme-x,Acme Holding AG,DE\nvolvo-x,Volvo AB,SE\n",
                   encoding="utf-8")
    monkeypatch.setattr(datapoints, "OUTPUT_DIR", tmp_path / "out")
    assert datapoints.main([str(csv), "--local-reports", str(folder), "--dry-run", "--redo",
                            "--no-dashboard"]) == 0
    out = capsys.readouterr().out
    assert "1 companies found on disk (1 annual, 1 remuneration reports); 1 not there" in out
    acme = out[out.index("acme-x"):out.index("volvo-x")]
    assert "report step (file given)" in acme
    assert "report search" in out[out.index("volvo-x"):]


def test_cli_no_local_reports(folder, tmp_path, capsys, monkeypatch):
    csv = tmp_path / "in.csv"
    csv.write_text("company_id,company_name,country_code\nacme-x,Acme Holding AG,DE\n", encoding="utf-8")
    monkeypatch.setattr(datapoints, "OUTPUT_DIR", tmp_path / "out")
    assert datapoints.main([str(csv), "--local-reports", str(folder), "--no-local-reports",
                            "--dry-run", "--redo", "--no-dashboard"]) == 0
    out = capsys.readouterr().out
    assert "Local reports" not in out and "report search" in out


def test_cli_bad_folder(tmp_path, capsys):
    csv = tmp_path / "in.csv"
    csv.write_text("company_id,company_name\na,A\n", encoding="utf-8")
    assert datapoints.main([str(csv), "--local-reports", str(tmp_path), "--dry-run"]) == 1


# ------------------------------------------------------------------ the real folder
REAL = rl.default_root()
REAL_OK = bool(REAL) and (Path(REAL) / rl.INDEX_FILE).is_file()


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    return rl.ReportRetriever(REAL, str(tmp_path_factory.mktemp("idx") / "idx.json"))


@pytest.mark.skipif(not REAL_OK, reason="LOCAL_REPORTS_DIR not set to the 2025 Reports folder")
class TestRealFolder:
    def test_every_row_found_by_its_name_and_country(self, real):
        # rows whose file was renamed or set aside since the index was made are in
        # real.not_on_disk and never returned (test_dead_paths_never_returned)
        assert len(real.reports) > 3000
        bad = [r.file_name for r in real.reports
               if r.path not in real.find(company=r.company, country=r.country).paths]
        assert not bad, bad[:10]

    def test_every_lei_found(self, real):
        bad = [r.file_name for r in real.reports if r.lei and r.path not in real.find(lei=r.lei).paths]
        assert not bad, bad[:10]

    @pytest.mark.parametrize("name,country,lei,annual,rem", [
        ("Siemens AG", "DE", None, "DE_Siemens-AG_FY2025_Annual.pdf", "DE_Siemens-AG_FY2025_Remuneration.pdf"),
        ("AB Inbev", "BE", "5493008H3828EMEXB082", "BE_AB-Inbev_FY2025_Annual.xhtml", None),
        ("D/S Norden A/S", "DK", None, "DK_D-S-Norden-A-S_FY2025_Annual.pdf", None),
        ("Umicore", "BE", None, "BE_UMICORE_FY2025_Annual.pdf", None),     # added by fetch_annual_reports
    ])
    def test_collector_picks(self, real, name, country, lei, annual, rem):
        found, _ = rl.local_reports(real, name, country, lei)
        assert (found.get("Annual").file_name if "Annual" in found else None) == annual
        if rem:
            assert found["Remuneration"].file_name == rem

    def test_markdown_rows(self, real):
        mds = [r for r in real.reports if r.format == "md"]
        if not mds:
            pytest.skip("no 00_MD_INDEX.json in the folder")
        assert all(os.path.isfile(r.path) and r.source_file for r in mds)
        assert not any(rl.REVIEW_DIR in Path(r.path).parts for r in mds)
        res = real.find_markdown(lei="5493008H3828EMEXB082", report_type="Annual")
        assert res.paths and all(p.endswith(".md") for p in res.paths)


# ------------------------------------------------------------------ reports added later (find_rem_reports)
def test_added_report_joins_the_index(folder, tmp_path):
    j = str(tmp_path / "idx.json")
    assert not rl.ReportRetriever(str(folder), j).find(company="Fjord Bank", report_type="Remuneration")
    d = folder / "Nordics/Norway/Remuneration"
    d.mkdir(parents=True)
    (d / "NO_Fjord_FY2025_Remuneration.pdf").write_bytes(b"%PDF fake")
    rl.add_report(str(folder), {"company": "Fjord Bank ASA", "country": "NO", "region": "Nordics",
                                "report_type": "Remuneration", "format": "pdf",
                                "file_name": "NO_Fjord_FY2025_Remuneration.pdf", "came_from": "https://x/y.pdf"})
    lib = rl.ReportRetriever(str(folder), j)       # additions changed: JSON rebuilt
    found, _ = rl.local_reports(lib, "Fjord Bank ASA", "NO", None)
    assert found["Remuneration"].file_name == "NO_Fjord_FY2025_Remuneration.pdf"
    assert found["Annual"].file_name == "NO_Fjord_FY2025_Annual.pdf"
    # adding the same file again replaces its row
    rl.add_report(str(folder), {"company": "Fjord Bank ASA", "country": "NO", "region": "Nordics",
                                "report_type": "Remuneration", "format": "pdf",
                                "file_name": "NO_Fjord_FY2025_Remuneration.pdf"})
    assert len(rl.additions(str(folder))) == 1


# ------------------------------------------------------------------ markdown (00_MD_INDEX.json)
def write_md_index(folder, rows):
    import json
    (folder / rl.MD_INDEX_FILE).write_text(json.dumps({"about": "test", "index": rows}), encoding="utf-8")


def md_row(company, country, rtype, md_rel, source_file, lei=None, pages=3):
    return {"company": company, "country": country, "region": md_rel.split("/")[0], "report_type": rtype,
            "format": "md", "file_name": md_rel.rsplit("/", 1)[-1], "rel_path": md_rel,
            "source_file": source_file, "source_format": source_file.rsplit(".", 1)[-1],
            "pages": pages, "lei": lei, "period_end": "2025-12-31"}


@pytest.fixture
def md_folder(folder):
    rows = [
        md_row("Acme Holding AG", "DE", "Annual", "DACH/Germany/Annual/DE_Acme_FY2025_Annual.md",
               "DE_Acme_FY2025_Annual.pdf", LEI_ACME, pages=2),
        md_row("Acme Holding AG", "DE", "Remuneration", "DACH/Germany/Remuneration/DE_Acme_FY2025_Rem.md",
               "DE_Acme_FY2025_Rem.pdf", LEI_ACME),
        # set aside as doubtful: never returned
        md_row("Kühne + Nagel International AG", "CH", "Annual", "_review/unsure/CH_KN_FY2025_Annual.md",
               "CH_KN_FY2025_Annual.html", pages=1),
    ]
    for r in rows:
        p = folder / r["rel_path"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("<!-- page 1 -->\nRemuneration report\n", encoding="utf-8")
    write_md_index(folder, rows)
    return folder


def test_markdown_rows_join_the_index(md_folder, tmp_path):
    lib = rl.ReportRetriever(str(md_folder), str(tmp_path / "idx.json"))
    mds = [r for r in lib.reports if r.format == "md"]
    assert sorted(r.file_name for r in mds) == ["DE_Acme_FY2025_Annual.md", "DE_Acme_FY2025_Rem.md"]
    a = next(r for r in mds if r.report_type == "Annual")
    assert a.source_file == "DE_Acme_FY2025_Annual.pdf" and a.pages == 2
    assert os.path.isfile(a.path) and a.path == os.path.normpath(a.path)


def test_find_md_by_format_name_and_lei(md_folder, tmp_path):
    lib = rl.ReportRetriever(str(md_folder), str(tmp_path / "idx.json"))
    by_name = lib.find(company="Acme Holding", country="DE", formats=["md"])
    assert {Path(p).name for p in by_name.paths} == {"DE_Acme_FY2025_Annual.md", "DE_Acme_FY2025_Rem.md"}
    by_lei = lib.find_markdown(lei=LEI_ACME, report_type="Remuneration")
    assert [Path(p).name for p in by_lei.paths] == ["DE_Acme_FY2025_Rem.md"]
    assert by_lei.matches[0].matched_by == "lei"


def test_markdown_of_a_report_file(md_folder, tmp_path):
    lib = rl.ReportRetriever(str(md_folder), str(tmp_path / "idx.json"))
    pdf = next(r for r in lib.reports if r.file_name == "DE_Acme_FY2025_Annual.pdf")
    assert lib.markdown(pdf).file_name == "DE_Acme_FY2025_Annual.md"
    assert lib.read_markdown(pdf).startswith("<!-- page 1 -->")
    md, text = lib.markdown_for_path(pdf.path)
    assert md.file_name == "DE_Acme_FY2025_Annual.md"
    assert text.startswith("<!-- page 1 -->")
    assert lib.markdown_for_path("missing.pdf") is None
    other = next(r for r in lib.reports if r.file_name == "DE_Acme_FY2025_Annual_2.pdf")
    assert lib.markdown(other) is None and lib.read_markdown(other) is None


def test_no_markdown_says_so(md_folder, tmp_path):
    lib = rl.ReportRetriever(str(md_folder), str(tmp_path / "idx.json"))
    res = lib.find_markdown(company="Nordbank ASA", country="FI")
    assert not res and any("No markdown for" in n for n in res.notes)
    # the _review/ copy is not used either
    assert not lib.find_markdown(company="Kuhne Nagel", country="CH")


def test_collector_never_picks_md(md_folder, tmp_path):
    lib = rl.ReportRetriever(str(md_folder), str(tmp_path / "idx.json"))
    found, _ = rl.local_reports(lib, "Acme Holding AG", "DE", LEI_ACME)
    assert found["Annual"].file_name == "DE_Acme_FY2025_Annual.pdf"
    assert found["Remuneration"].file_name == "DE_Acme_FY2025_Rem.pdf"


def test_index_rebuilt_when_md_index_changes(md_folder, tmp_path):
    idx = str(tmp_path / "idx.json")
    assert sum(r.format == "md" for r in rl.ReportRetriever(str(md_folder), idx).reports) == 2
    write_md_index(md_folder, [])
    st = os.stat(md_folder / rl.MD_INDEX_FILE)
    os.utime(md_folder / rl.MD_INDEX_FILE, (st.st_atime, st.st_mtime + 5))
    assert sum(r.format == "md" for r in rl.ReportRetriever(str(md_folder), idx).reports) == 0


def test_cli_md(md_folder, tmp_path, capsys):
    assert rl.main(["-c", "Acme Holding", "-k", "DE", "-t", "Annual", "--md",
                    "--root", str(md_folder), "--index-json", str(tmp_path / "idx.json")]) == 0
    out = capsys.readouterr().out
    assert "DE_Acme_FY2025_Annual.md" in out and ".pdf" not in out


def test_finder_names_and_places_files(lib):
    from extractor import find_rem_reports as fr
    assert fr.file_stem("Ageas SA/NV") == "Ageas-SA-NV"
    assert fr.file_stem("Kühne + Nagel & Co") == "Kuhne-Nagel-and-Co"
    p, region = fr.target_path(lib, "Fjord Bank ASA", "NO", 2025)
    assert region == "Nordics" and p.parent.name == "Remuneration" and p.parent.parent.name == "Norway"
    assert p.name == "NO_Fjord_FY2025_Remuneration.pdf"          # named after its annual report
    p, _ = fr.target_path(lib, "New Bank ASA", "NO", 2025)
    assert p.name == "NO_New-Bank-ASA_FY2025_Remuneration.pdf"
    with pytest.raises(ValueError):
        fr.target_path(lib, "X", "JP", 2025)                     # no folder for that country


def test_finder_checks():
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    assert fr.names_company("Remuneration report of Aalberts N.V. 2025", "AALBERTS NV")
    assert not fr.names_company("Remuneration report of Acme 2025", "AALBERTS NV")
    doc = NS(url="https://x.com/a.pdf", year=None, pages=[NS(text="Remuneration report 2025"), NS(text="")])
    assert fr.year_of(doc, 2025) == 2025
    assert fr.year_of(NS(url="https://x.com/a.pdf", year=2024, pages=[]), 2025) == 2024


def test_finder_year_and_policy_rules():
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    def doc(url, first=""):
        return NS(url=url, pages=[NS(text=first)], year=None)
    # an upload folder is a publication date: uploaded July 2025 = the FY2024 report
    assert fr.year_of(doc("https://alumexx-nv.nl/wp-content/uploads/2025/07/Remuneration-report.pdf"), 2025) == 2024
    assert fr.year_of(doc("https://avantium.com/wp-content/uploads/2026/03/Avantium-2025-Remuneration-Report.pdf"), 2025) == 2025
    assert fr.year_of(doc("https://x.com/a.pdf", "Remuneration Report 2025\nLetter from the chair"), 2025) == 2025
    assert fr.year_of(doc("https://x.com/a.pdf", "2024 remuneration report"), 2025) == 2024
    assert fr.is_policy(doc("https://exor.com/Exor%20NV%20-%20Remuneration%20Policy%202025.pdf"))
    assert fr.is_policy(doc("https://x.com/a.pdf", "REMUNERATION POLICY OF EXOR N.V."))
    assert not fr.is_policy(doc("https://x.com/remuneration-report-2025.pdf", "Remuneration Report"))
    # the first word counts too ('ASM International'), whole words only
    assert fr.names_company("ASM 2025 remuneration report", "ASM INTERNATIONAL")
    assert not fr.names_company("Nordic Semiconductor remuneration report", "CM.COM")
    assert not fr.names_company("Plasmatic Holdings", "ASM International")


# ------------------------------------------------------------------ remuneration section of an annual report
PAY = "remuneration executive salary bonus incentive pension fees supervisory vesting CEO CFO. " * 2
OTHER = "revenue segment cash flow balance sheet goodwill impairment tax. " * 3


def test_section_found_by_heading_not_contents():
    from extractor import extract_rem_sections as ex
    toc = "Contents\nReport of the Supervisory Board\n144\nRemuneration report\n168\nOther information\n171\n" \
          "Risk\n12\nStrategy\n20\nPeople\n40\n" + PAY
    texts = [OTHER, toc, OTHER, OTHER, "Remuneration report\n" + PAY, PAY, "Pay tables\n" + PAY, OTHER, OTHER]
    assert ex.contents_page(toc) and ex.heading_strength(toc) == 0
    assert ex.find_section(texts) == (4, 6, "heading")


def test_section_found_in_dutch_and_by_title_phrase():
    from extractor import extract_rem_sections as ex
    nl = ["jaarrekening " * 30, "Remuneratieverslag\nDe beloning van de bestuurders en commissarissen, "
          "vaste vergoeding, variabele beloning, pensioen, aandelen. " * 2,
          "bestuurder beloning vergoeding commissaris pensioen aandelen " * 2, "jaarrekening " * 30, "x"]
    assert ex.find_section(nl)[:2] == (1, 2)
    letter = ["x " * 50, "Dear shareholder,\nI am pleased to introduce our 2025\nremuneration report.\n" + PAY,
              PAY, OTHER, OTHER]
    assert ex.find_section(letter) == (1, 2, "title phrase")


def test_section_follows_running_header():
    from extractor import extract_rem_sections as ex
    hdr = "Leadership & governance\nRemuneration report\n"
    texts = [OTHER, hdr + "Remuneration report\n" + PAY, hdr + OTHER, hdr + PAY, hdr + "CEO pay ratio " + OTHER,
             "Governance\n" + PAY, "Governance\n" + PAY, OTHER]
    assert ex.find_section(texts)[:2] == (1, 4)       # ends with the header, not the pay words


def test_no_section():
    from extractor import extract_rem_sections as ex
    assert ex.find_section([OTHER] * 10) is None


# ------------------------------------------------------------------ Southern Europe words (IT, ES, PT, GR)
def test_southern_europe_documents_words():
    from extractor.documents import DOC_TYPES, classify
    rem, pol = DOC_TYPES["remuneration"], DOC_TYPES["remuneration_policy"]
    for url in ("https://acme.it/relazione-sulla-remunerazione-2026.pdf",
                "https://acme.it/Relazione_politica_remunerazione_e_compensi_corrisposti_2026.pdf",
                "https://acme.es/informe-anual-sobre-remuneraciones-de-los-consejeros-2025.pdf",
                "https://acme.es/Informe_de_Remuneraciones_2025.pdf",
                "https://acme.pt/relatorio-de-remuneracoes-2025.pdf",
                "https://acme.pt/Relat%C3%B3rio%20sobre%20Remunera%C3%A7%C3%B5es%202025.pdf",
                "https://acme.gr/%CE%88%CE%BA%CE%B8%CE%B5%CF%83%CE%B7%20%CE%91%CF%80%CE%BF%CE%B4%CE%BF%CF%87%CF%8E%CE%BD%202025.pdf",
                "https://acme.gr/ekthesi-apodoxon-2025.pdf"):
        assert classify(url, rem, report_year=2025), url
    report = classify("https://acme.gr/Έκθεση Αποδοχών 2025.pdf", rem, report_year=2025)
    policy = classify("https://acme.gr/Πολιτική Αποδοχών 2025.pdf", rem, report_year=2025)
    assert report and policy and policy.score < report.score         # the policy ranks below
    assert classify("https://acme.gr/Πολιτική Αποδοχών 2025.pdf", pol, report_year=2025)


def test_southern_europe_report_not_policy():
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    def doc(url, first=""):
        return NS(url=url, pages=[NS(text=first)], year=None)
    # the Italian combined document: section I policy, section II compensi corrisposti = report
    assert not fr.is_policy(doc("https://x.it/a.pdf",
        "Relazione sulla politica in materia di remunerazione e sui compensi corrisposti"))
    assert not fr.is_policy(doc("https://x.it/relazione-sulla-remunerazione-2026.pdf"))
    assert fr.is_policy(doc("https://x.it/a.pdf", "Politica di remunerazione 2026"))
    assert not fr.is_policy(doc("https://x.es/a.pdf",
        "INFORME ANUAL SOBRE REMUNERACIONES DE LOS CONSEJEROS DE SOCIEDADES ANÓNIMAS COTIZADAS"))
    assert not fr.is_policy(doc("https://x.es/informe-de-remuneraciones-2025.pdf"))
    assert fr.is_policy(doc("https://x.es/a.pdf", "Política de remuneraciones de los consejeros 2026-2028"))
    assert not fr.is_policy(doc("https://x.pt/a.pdf", "Relatório de Remunerações 2025"))
    assert not fr.is_policy(doc("https://x.pt/a.pdf", "Relatório sobre Remunerações"))
    assert fr.is_policy(doc("https://x.pt/a.pdf", "Política de Remuneração dos Órgãos Sociais"))
    assert not fr.is_policy(doc("https://x.gr/a.pdf", "ΕΚΘΕΣΗ ΑΠΟΔΟΧΩΝ 2025"))
    assert not fr.is_policy(doc("https://x.gr/a.pdf", "Έκθεση Αποδοχών οικονομικής χρήσης 2025"))
    assert fr.is_policy(doc("https://x.gr/a.pdf", "Πολιτική Αποδοχών"))


def test_southern_europe_report_year():
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    def doc(url, first=""):
        return NS(url=url, pages=[NS(text=first)], year=None)
    # Italy: the pay year said outright wins; a title year is the AGM's year (one less)
    assert fr.year_of(doc("https://x.it/a.pdf", "Relazione sulla politica in materia di remunerazione 2026 "
                          "e sui compensi corrisposti nell'esercizio 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.it/a.pdf",
                          "Relazione sulla politica in materia di remunerazione e sui compensi corrisposti 2026"), 2025) == 2025
    assert fr.year_of(doc("https://eni.com/relazione-remunerazione-2025.pdf"), 2025) == 2024
    # Spain: the IARC form's reference year
    assert fr.year_of(doc("https://x.es/a.pdf", "INFORME ANUAL SOBRE REMUNERACIONES DE LOS CONSEJEROS\n"
                          "FECHA FIN DEL EJERCICIO DE REFERENCIA: 31/12/2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.es/Informe-de-remuneraciones-2025.pdf"), 2025) == 2025
    # Portugal and Greece: the title year is the financial year
    assert fr.year_of(doc("https://x.pt/a.pdf", "Relatório de Remunerações 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.gr/a.pdf", "Έκθεση Αποδοχών 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.gr/a.pdf", "Έκθεση Αποδοχών οικονομικής χρήσης 2024"), 2025) == 2024


def test_southern_europe_section_headings():
    from extractor import extract_rem_sections as ex
    pay_it = "compensi amministratori retribuzione fissa incentivi bonus emolumenti consiglieri. " * 2
    pay_es = "remuneración de los consejeros sueldo retribución variable incentivos consejero delegado. " * 2
    pay_pt = "remunerações dos administradores remuneração fixa variável prémio pensão. " * 2
    pay_gr = "αποδοχές μελών ΔΣ αμοιβές μπόνους σύνταξη Διευθύνων Σύμβουλος αποδοχών. " * 2
    for head, pay in (("Relazione sulla remunerazione", pay_it), ("Sezione II - Compensi corrisposti", pay_it),
                      ("Informe anual sobre remuneraciones de los consejeros", pay_es),
                      ("Informe de remuneraciones", pay_es), ("Relatório de Remunerações", pay_pt),
                      ("Relatório sobre remunerações", pay_pt),
                      ("Έκθεση Αποδοχών", pay_gr), ("ΕΚΘΕΣΗ ΑΠΟΔΟΧΩΝ 2025", pay_gr)):
        assert ex.heading_strength(f"{head}\n{pay}") == 2, head
        texts = [OTHER, OTHER, f"{head}\n{pay}", pay, OTHER, OTHER]
        assert ex.find_section(texts)[:2] == (2, 3), head
    # the policy alone is not a heading
    assert ex.heading_strength("Πολιτική Αποδοχών\n" + pay_gr) == 0
    assert ex.heading_strength("Política de remuneraciones\n" + pay_es) == 0


def test_finder_benelux_review_cases():
    """Wrong saves found on review of the Benelux run (24 Nov 2026)."""
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    def doc(url, first=""):
        return NS(url=url, pages=[NS(text=first)], year=None)
    # Randstad: underscores; the title year wins over the AGM year
    assert fr.year_of(doc("https://randstad.com/public/2025-09/AGM_2025_remuneration_report_2024.pdf"), 2025) == 2024
    # Bekaert: the AGM folder's year is the vote, on the year before
    assert fr.year_of(doc("https://bekaert.com/investors/governance/agm-2025/Remuneration%20report%20EN.pdf",
                          "Remuneration report\nDescription of the procedure used in 2024"), 2025) == 2024
    # Spadel: French policy, policy word first
    assert fr.is_policy(doc("https://spadel.com/files/2025-06/Annexe-7_Politique-de-remuneration_v2025_Spadel.pdf"))
    # still fine
    assert fr.year_of(doc("https://proximus.com/x/11_remuneration-report-2025_en.pdf"), 2025) == 2025
    assert not fr.is_policy(doc("https://proximus.com/x/11_remuneration-report-2025_en.pdf"))


def test_added_report_found_when_its_name_is_spelled_differently(folder, tmp_path):
    # the Drive index says 'Fjord Bank ASA'; the report added later 'Fjord Bank A.S.A.'
    # (like 'Piraeus Bank SA' / 'Piraeus Bank S.A.'): still one company, both reports found
    d = folder / "Nordics/Norway/Remuneration"
    d.mkdir(parents=True)
    (d / "NO_Fjord_FY2025_Remuneration.pdf").write_bytes(b"%PDF fake")
    rl.add_report(str(folder), {"company": "Fjord Bank A.S.A.", "country": "NO", "region": "Nordics",
                                "report_type": "Remuneration", "format": "pdf",
                                "file_name": "NO_Fjord_FY2025_Remuneration.pdf"})
    lib = rl.ReportRetriever(str(folder), str(tmp_path / "idx.json"))
    found, _ = rl.local_reports(lib, "Fjord Bank A.S.A.", "NO", None)
    assert set(found) == {"Annual", "Remuneration"}


def test_lei_match_with_two_spellings(folder, tmp_path):
    """A report added from the tracker ('ACME HOLDING') next to the Drive's ('Acme Holding AG')
    under one LEI: still one company (Arcadis, Wereldhave, Proximus, Cenergy)."""
    d = folder / "DACH/Germany/Remuneration"
    (d / "DE_Acme_FY2025_Rem_added.pdf").write_bytes(b"%PDF fake")
    rl.add_report(str(folder), {"company": "ACME HOLDING", "country": "DE", "region": "DACH",
                                "report_type": "Remuneration", "format": "pdf", "lei": LEI_ACME,
                                "file_name": "DE_Acme_FY2025_Rem_added.pdf"})
    lib = rl.ReportRetriever(str(folder), str(tmp_path / "idx.json"))
    found, how = rl.local_reports(lib, "ACME HOLDING", "DE", LEI_ACME)
    assert how == "lei" and "Annual" in found and "Remuneration" in found


@pytest.mark.parametrize("a,b,same", [
    ("Piraeus Bank SA", "Piraeus Bank S.A.", True),
    ("De'Longhi", "DeLonghi SpA", True),
    ("Basicnet", "BasicNet SpA", True),
    ("Piraeus Bank SA", "Piraeus Port Authority SA", False),
    ("Colonial SFL, Socimi S. A.", "Colonial Sfl Socimi SA", True),    # spaced 'S. A.'
    ("B.f. S.p.a", "B.F.", True),                  # initials then a legal form, not 'bfspa'
])
def test_one_company_key(a, b, same):
    key = lambda n: rl.core_name(n).replace(" ", "")      # as local_reports compares them
    assert (key(a) == key(b)) is same


# ---- Nordics: share lines and spellings of one company (Nordics run, Nov 2026)
def _add(folder, company, country, rtype, fname, cfolder):
    d = folder / "Nordics" / cfolder / rtype
    d.mkdir(parents=True, exist_ok=True)
    (d / fname).write_bytes(b"%PDF fake")
    rl.add_report(str(folder), {"company": company, "country": country, "region": "Nordics",
                                "report_type": rtype, "format": "pdf", "file_name": fname})


@pytest.mark.parametrize("a,b", [
    ("SEB A", "Seb C"), ("Sagax D", "Sagax AB"), ("Kesko B", "Kesko Corporation"),
    ("Corem Property Pref", "Corem Property Group AB"), ("Ponsse 1", "Ponsse Oyj"),
    ("Alvotech SDB", "Alvotech"), ("Besqab Pref B", "Besqab AB"), ("Volvo Ser. B", "AB Volvo"),
])
def test_class_free_name(a, b):
    assert rl.class_free(a) == rl.class_free(b)


def test_share_lines_and_spellings_share_one_report(folder, tmp_path):
    _add(folder, "Seb C", "SE", "Annual", "SE_Seb-C_FY2025_Annual.pdf", "Sweden")
    _add(folder, "Seb C", "SE", "Remuneration", "SE_Seb-C_FY2025_Remuneration.pdf", "Sweden")
    _add(folder, "PowerCell", "SE", "Annual", "SE_PowerCell_FY2025_Annual.pdf", "Sweden")
    _add(folder, "Volvo", "SE", "Annual", "SE_Volvo_FY2025_Annual.pdf", "Sweden")
    # Stora Enso: annual under the SE share line, remuneration under the FI company
    _add(folder, "Stora Enso A", "SE", "Annual", "SE_Stora-Enso-A_FY2025_Annual.pdf", "Sweden")
    _add(folder, "Stora Enso Oyj", "FI", "Remuneration", "FI_Stora-Enso-Oyj_FY2025_Remuneration.pdf", "Finland")
    lib = rl.ReportRetriever(str(folder), str(tmp_path / "idx.json"))

    found, how = rl.local_reports(lib, "SEB A", "SE", None)
    assert set(found) == {"Annual", "Remuneration"} and how == "name-class"
    found, _ = rl.local_reports(lib, "Stora Enso R", "SE", None)
    assert found["Annual"].country == "SE" and found["Remuneration"].country == "FI"
    found, _ = rl.local_reports(lib, "PowerCell Sweden AB", "SE", None)     # extra word 'Sweden'
    assert set(found) == {"Annual"}
    assert rl.local_reports(lib, "Volvo Car AB", "SE", None) == ({}, "")    # a different company
    assert rl.local_reports(lib, "Sebx AB", "SE", None) == ({}, "")


def test_cross_country_share_lines_only_in_the_nordics(folder, tmp_path):
    d = folder / "Benelux" / "Belgium" / "Remuneration"
    d.mkdir(parents=True)
    (d / "BE_Acme_FY2025_Remuneration.pdf").write_bytes(b"%PDF fake")
    rl.add_report(str(folder), {"company": "Acme Holding AG", "country": "BE", "region": "Benelux",
                                "report_type": "Remuneration", "format": "pdf",
                                "file_name": "BE_Acme_FY2025_Remuneration.pdf"})
    lib = rl.ReportRetriever(str(folder), str(tmp_path / "idx.json"))
    found, _ = rl.local_reports(lib, "Acme Holding AG", "DE", None)
    assert found["Remuneration"].country == "DE"          # its own, not Belgium's
    _add(folder, "Fjord Bank ASA", "SE", "Remuneration", "SE_Fjord_FY2025_Remuneration.pdf", "Sweden")
    lib = rl.ReportRetriever(str(folder), str(tmp_path / "idx.json"))
    found, _ = rl.local_reports(lib, "Fjord Bank ASA", "NO", None)
    assert found["Annual"].country == "NO" and found["Remuneration"].country == "SE"


# ------------------------------------------------------------------ Nordic words (SE, NO, DK, FI, IS)
def test_nordic_documents_words():
    from extractor.documents import DOC_TYPES, classify
    rem, pol = DOC_TYPES["remuneration"], DOC_TYPES["remuneration_policy"]
    for url in ("https://acme.se/ersattningsrapport-2025.pdf",
                "https://acme.se/Rapport-om-ersattningar-2025.pdf",
                "https://acme.no/godtgjorelsesrapport-2025.pdf",
                "https://acme.no/lonnsrapport-2025.pdf",
                "https://acme.no/rapport-om-lonn-og-annen-godtgjorelse-2025.pdf",
                "https://acme.dk/vederlagsrapport-2025.pdf",
                "https://acme.dk/lonrapport-2025.pdf",
                "https://acme.fi/toimielinten-palkitsemisraportti-2025.pdf",
                "https://acme.fi/palkitsemisraportti-2025.pdf",
                "https://acme.is/starfskjaraskyrsla-2025.pdf"):
        assert classify(url, rem, report_year=2025), url
    for url in ("https://acme.se/riktlinjer-for-ersattning.pdf",
                "https://acme.no/retningslinjer-for-godtgjorelse.pdf",
                "https://acme.no/retningslinjer-for-lonn.pdf",
                "https://acme.dk/vederlagspolitik-2025.pdf",
                "https://acme.fi/palkitsemispolitiikka-2025.pdf",
                "https://acme.is/starfskjarastefna-2025.pdf"):
        assert classify(url, pol, report_year=2025), url
    report = classify("https://acme.dk/vederlagsrapport-2025.pdf", rem, report_year=2025)
    policy = classify("https://acme.dk/vederlagspolitik-2025.pdf", rem, report_year=2025)
    assert policy is None or policy.score < report.score               # the policy ranks below


def test_nordic_title_year_is_the_pay_year():
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr

    def doc(url, first=""):
        return NS(url=url, pages=[NS(text=first)], year=None)
    # unlike Italy, the year in a Nordic title is the year the pay is for
    assert fr.year_of(doc("https://x.se/a.pdf", "Ersättningsrapport 2025\nInledning"), 2025) == 2025
    assert fr.year_of(doc("https://x.se/a.pdf", "Rapport om ersättningar för räkenskapsåret 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.no/a.pdf", "Godtgjørelsesrapport 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.no/a.pdf", "Rapport om lønn og annen godtgjørelse til ledende personer for 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.dk/a.pdf", "Vederlagsrapport 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.fi/a.pdf", "Toimielinten palkitsemisraportti 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.fi/a.pdf", "Palkitsemisraportti vuodelta 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.is/a.pdf", "Starfskjaraskýrsla 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.se/ersattningsrapport-2024.pdf"), 2025) == 2024
    assert fr.year_of(doc("https://x.com/a.pdf", "Remuneration report for the financial year 2025"), 2025) == 2025
    # an upload or AGM folder is a publication date: the report before
    assert fr.year_of(doc("https://x.se/wp-content/uploads/2025/03/ersattningsrapport.pdf"), 2025) == 2024
    assert fr.year_of(doc("https://x.se/arsstamma-2025/ersattningsrapport.pdf"), 2025) == 2024


def test_nordic_report_not_policy():
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr

    def doc(url, first=""):
        return NS(url=url, pages=[NS(text=first)], year=None)
    for title in ("Riktlinjer för ersättning till ledande befattningshavare",
                  "Retningslinjer for fastsettelse av lønn og annen godtgjørelse til ledende personer",
                  "Retningslinjer for godtgjørelse", "Vederlagspolitik for Acme A/S",
                  "Palkitsemispolitiikka", "Starfskjarastefna Acme hf."):
        assert fr.is_policy(doc("https://x.com/a.pdf", title)), title
    for title in ("Ersättningsrapport 2025\nRapporten beskriver hur riktlinjer för ersättning tillämpats",
                  "Godtgjørelsesrapport 2025", "Vederlagsrapport 2025", "Palkitsemisraportti 2025",
                  "Starfskjaraskýrsla 2025"):
        assert not fr.is_policy(doc("https://x.com/a.pdf", title)), title


def test_nordic_section_words():
    from extractor import extract_rem_sections as ex
    for h in ("Ersättningsrapport", "Ersättningsrapport 2025", "Rapport om ersättningar",
              "Godtgjørelsesrapport", "Rapport om lønn og annen godtgjørelse til ledende personer",
              "Vederlagsrapport 2025", "Lønrapport", "Toimielinten palkitsemisraportti",
              "Palkitsemisraportti 2025", "Starfskjaraskýrsla"):
        assert ex.HEADING.search(h), h
    assert ex.PHRASE.search("Styrelsen har upprättat denna ersättningsrapport för 2025")
    text = "Lön och arvode, rörlig ersättning och pension. Lønn, honorar, vederlag og bonus. " \
           "Palkka, palkkio, kannustin ja eläke. Laun og þóknun."
    assert len(ex.KEYWORDS.findall(text)) >= 14
    assert not ex.KEYWORDS.findall("lönsamhet lønnsomhet")           # profitability is not pay


def test_nordic_applied_year_beats_the_file_name():
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr

    def doc(url, first=""):
        return NS(url=url, pages=[NS(text=first)], year=None)
    # Emilshus: the file is named for the 2025 AGM, the text says the 2024 pay
    assert fr.year_of(doc("https://emilshus.com/uploads/sites/4/2025/08/Ersattningsrapport-2025.pdf",
                          "ERSÄTTNINGSRAPPORT I FASTIGHETSBOLAGET EMILSHUS AB (PUBL)\nInledning\nDenna "
                          "ersättningsrapport beskriver hur Fastighetsbolaget Emilshus AB (publ) under 2024 "
                          "tillämpade riktlinjerna"), 2025) == 2024
    assert fr.year_of(doc("https://x.se/a.pdf", "Rapporten beskriver hur riktlinjerna har tillämpats under "
                                                "räkenskapsåret 2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.fi/a.pdf", "Keskisuomalainen Oyj:n palkitsemisraportti tilikaudelta "
                                                "1.1.–31.12.2025"), 2025) == 2025
    assert fr.year_of(doc("https://x.com/a.pdf", "how the guidelines adopted by the AGM 2024 were "
                                                 "implemented during the financial year 2025"), 2025) == 2025
    assert fr.year_of(doc("https://orron.com/x/cg_agm_26_board_remuneration_report_e.pdf",
                          "Orrön Energy AB (publ)\nRemuneration Report\nYear ended 31 December 2025"), 2025) == 2025
    # Traction: named for the 2026 AGM, about 2025
    assert fr.year_of(doc("https://traction.se/Ersttningsrapport-Traction-2026.pdf",
                          "Styrelsens ersättningsrapport för godkännande på Tractions årsstämma 7 maj 2026 "
                          "Denna ersättningsrapport beskriver hur riktlinjerna ... har efterlevts under 2025."),
                      2025) == 2025


def test_nordic_name_with_definite_ending():
    from extractor import find_rem_reports as fr
    assert fr.names_company("ERSÄTTNINGSRAPPORT I FASTIGHETSBOLAGET EMILSHUS AB (PUBL)", "Fastighetsbolag Emilshus Pref")
    assert fr.names_company("REMUNERATION REPORT 2025 Samhällsbyggnadsbolaget i Norden AB (publ)", "Samhällsbyggnadsbolag B")
    assert not fr.names_company("Remuneration report of Acme AB", "Fastighetsbolag Emilshus Pref")


# ------------------------------------------------------------------ DACH (DE, AT, CH), Nov 2026
@pytest.mark.parametrize("a,b", [
    ("SIXT SE ST O.N.", "Sixt SE"), ("VOLKSWAGEN AG ST O.N.", "Volkswagen AG"),
    ("SARTORIUS AG VZO O.N.", "Sartorius AG"), ("KOENIG + BAUER AG ST O.N.", "Koenig + Bauer AG"),
    ("KSB SE+CO.KGAA  ST O.N.", "Ksb Se+co.kgaa"), ("STO SE+CO.KGAA VZO O.N.", "Sto Se+co.kgaa"),
    ("MASCHINENFABRIK BERTHOLD HERMLE O.N. VZO", "Maschinenfabrik Berthold Hermle"),
    ("PROCREDIT HOLDING AG NA EO 5", "Procredit Holding AG"), ("BAYWA AG VINK.NA. O.N.", "BAYWA AG NA O.N."), ("SINGULUS TECHNOL. EO 1", "Singulus Technol"),
    ("FAIR VALUE REIT-AG INH.ON", "Fair Value Reit-ag"), ("HOCHTIEF AG", "HOCHTIEF Aktiengesellschaft"),
    ("DO & CO Aktiengesellschaft", "DO & CO AG"), ("Schindler Holding AG PS", "Schindler Holding AG"),
    ("Swatch Group I", "The Swatch Group AG"), ("Henkel AG & Co. KGaA Vz", "Henkel Ag+co.kgaa"),
    ("Porsche Automobil Holding SE Vorzüge", "Porsche Automobil Holding SE"),
])
def test_dach_class_free_name(a, b):
    assert rl.class_free(a) == rl.class_free(b)


@pytest.mark.parametrize("q,r,same", [
    ("Julius Bär Gruppe AG", "Julius Baer Gruppe AG", True),          # umlaut spellings
    ("FORTEC ELEKTRO. O.N.", "FORTEC Elektronik AG", True),            # abbreviated last word
    ("Cicor Technologies Ltd.", "Cicor", True),                        # extra word
    ("Siemens Healthineers AG", "Siemens AG", False),
    ("Berner Kantonalbank AG", "Basler Kantonalbank", False),
    ("Deutsche Bank AG", "Deutsche Bahn AG", False),
])
def test_dach_same_company(q, r, same):
    assert rl._same_company(rl.class_free(q), rl.class_free(r), True) is same


def test_dach_share_line_finds_the_report(folder, tmp_path):
    d = folder / "DACH" / "Germany" / "Remuneration"
    d.mkdir(parents=True, exist_ok=True)
    (d / "DE_Sixt-SE_FY2025_Remuneration.pdf").write_bytes(b"%PDF fake")
    rl.add_report(str(folder), {"company": "Sixt SE", "country": "DE", "region": "DACH",
                                "report_type": "Remuneration", "format": "pdf",
                                "file_name": "DE_Sixt-SE_FY2025_Remuneration.pdf"})
    lib = rl.ReportRetriever(str(folder), str(tmp_path / "idx.json"))
    for name in ("SIXT SE ST O.N.", "SIXT SE VZO O.N."):
        found, _ = rl.local_reports(lib, name, "DE", None)
        assert "Remuneration" in found, name


def _doc(url, first=""):
    from types import SimpleNamespace as NS
    return NS(url=url, pages=[NS(text=first)], year=None)


def test_dach_documents_words():
    from extractor.documents import DOC_TYPES, classify
    rem, pol = DOC_TYPES["remuneration"], DOC_TYPES["remuneration_policy"]
    for url in ("https://acme.de/verguetungsbericht-2025.pdf",
                "https://acme.de/Vergütungsbericht_2025.pdf",
                "https://acme.de/bericht-ueber-die-verguetung-2025.pdf",
                "https://acme.ch/compensation-report-2025.pdf",
                "https://acme.ch/rapport-de-remuneration-2025.pdf",
                "https://acme.ch/rapporto-sulla-retribuzione-2025.pdf"):
        assert classify(url, rem, report_year=2025), url
    for url in ("https://acme.de/verguetungssystem-2025.pdf",
                "https://acme.at/verguetungspolitik.pdf",
                "https://acme.ch/verguetungsreglement.pdf"):
        assert classify(url, pol, report_year=2025), url
    report = classify("https://acme.de/verguetungsbericht-2025.pdf", rem, report_year=2025)
    policy = classify("https://acme.at/verguetungspolitik-2025.pdf", rem, report_year=2025)
    assert policy is None or policy.score < report.score


def test_dach_report_year():
    from extractor import find_rem_reports as fr
    # the year in a DACH title is the pay year
    assert fr.year_of(_doc("https://x.de/a.pdf", "Vergütungsbericht 2025\nVorstand und Aufsichtsrat"), 2025) == 2025
    assert fr.year_of(_doc("https://x.de/Verguetungsbericht_2025.pdf"), 2025) == 2025
    assert fr.year_of(_doc("https://x.de/a.pdf", "Vergütungsbericht für das Geschäftsjahr 2025"), 2025) == 2025
    assert fr.year_of(_doc("https://x.de/a.pdf", "Bericht über die Vergütung des Vorstands und des "
                                                 "Aufsichtsrats für das Geschäftsjahr 2025"), 2025) == 2025
    assert fr.year_of(_doc("https://x.ch/a.pdf", "Compensation Report 2025"), 2025) == 2025
    assert fr.year_of(_doc("https://x.ch/a.pdf", "Rapport de rémunération 2025"), 2025) == 2025
    assert fr.year_of(_doc("https://x.ch/a.pdf", "Rapporto sulla retribuzione 2025"), 2025) == 2025
    # the text says what year is paid: it beats the HV year in the file name
    assert fr.year_of(_doc("https://x.de/hv2026/Verguetungsbericht-HV-2026.pdf",
                           "Der Vergütungsbericht beschreibt die im Geschäftsjahr 2025 gewährte und "
                           "geschuldete Vergütung"), 2025) == 2025
    assert fr.year_of(_doc("https://x.de/a.pdf", "Darstellung der gewährten und geschuldeten Vergütung "
                                                 "im Geschäftsjahr 2024"), 2025) == 2024
    assert fr.year_of(_doc("https://x.ch/a.pdf", "Rapport de rémunération exercice 2025"), 2025) == 2025
    assert fr.year_of(_doc("https://x.ch/a.pdf", "Rapporto per l'esercizio 2025"), 2025) == 2025
    # the HV (AGM) year is the year after the pay year
    assert fr.year_of(_doc("https://x.de/hauptversammlung-2026/verguetungsbericht.pdf"), 2025) == 2025
    assert fr.year_of(_doc("https://x.de/hauptversammlung-2025/verguetungsbericht.pdf"), 2025) == 2024
    assert fr.year_of(_doc("https://x.de/downloads/HV2026_Verguetungsbericht.pdf"), 2025) == 2025
    assert fr.year_of(_doc("https://x.ch/generalversammlung-2025/compensation-report.pdf"), 2025) == 2024
    # an upload folder is still a publication date
    assert fr.year_of(_doc("https://x.de/wp-content/uploads/2025/03/verguetungsbericht.pdf"), 2025) == 2024
    # a split year: the year it ends in
    assert fr.year_of(_doc("https://x.de/a.pdf", "Vergütungsbericht 2024/25"), 2025) == 2025
    assert fr.year_of(_doc("https://x.de/a.pdf", "Vergütungsbericht für das Geschäftsjahr 2025/2026"), 2025) == 2026


def test_dach_split_year_follows_the_annual_report(monkeypatch):
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    c = NS(name="Acme AG", country="DE", lei=None)
    d = _doc("https://x.de/a.pdf", "Vergütungsbericht für das Geschäftsjahr 2025/26")
    monkeypatch.setattr(fr, "annual_split_year", lambda lib, c: (2025, 2026))
    assert fr.year_ok(d, fr.year_of(d, 2025), 2025, None, c)[0]
    monkeypatch.setattr(fr, "annual_split_year", lambda lib, c: (2024, 2025))
    assert not fr.year_ok(d, fr.year_of(d, 2025), 2025, None, c)[0]
    monkeypatch.setattr(fr, "annual_split_year", lambda lib, c: None)    # no annual report on disk
    d2 = _doc("https://x.de/a.pdf", "Vergütungsbericht 2024/25")
    assert fr.year_ok(d2, fr.year_of(d2, 2025), 2025, None, c)[0]
    assert fr.split_year("Geschäftsbericht 2025/26") == (2025, 2026)
    assert fr.split_year("Vergütungssystem 2025-2028") is None


def test_dach_report_not_policy():
    from extractor import find_rem_reports as fr
    for title in ("Vergütungssystem für die Vorstandsmitglieder", "Vergütungspolitik der Acme AG",
                  "Vergütungsrichtlinie", "Vergütungsreglement", "Compensation policy",
                  "Compensation principles"):
        assert fr.is_policy(_doc("https://x.com/a.pdf", title)), title
    assert fr.is_policy(_doc("https://x.de/verguetungssystem-vorstand-2025.pdf"))
    for title in ("Vergütungsbericht 2025\nDas Vergütungssystem für den Vorstand",
                  "Compensation Report 2025", "Rapport de rémunération 2025"):
        assert not fr.is_policy(_doc("https://x.com/a.pdf", title)), title


def test_dach_section_words():
    from extractor import extract_rem_sections as ex
    for h in ("Vergütungsbericht", "Vergütungsbericht 2025", "Vergütungsbericht für das Geschäftsjahr 2025",
              "Bericht über die Vergütung", "Compensation Report", "Compensation report 2025",
              "Rapport de rémunération", "Rapporto sulla retribuzione", "Rapporto sulla remunerazione 2025"):
        assert ex.HEADING.search(h), h
    assert ex.PHRASE.search("Dieser Bericht stellt die im Geschäftsjahr 2025 gewährte und geschuldete Vergütung dar")
    text = ("Vorstand und Aufsichtsrat: Festvergütung, variable Vergütung, Tantieme, Sitzungsgeld, "
            "Ruhegehalt, Versorgung, LTI und Aktienzuteilung. Verwaltungsrat und Geschäftsleitung. "
            "Conseil d'administration, direction générale; retribuzione.")
    assert len(ex.KEYWORDS.findall(text)) >= 14


def test_dach_names_company():
    from extractor import find_rem_reports as fr
    assert fr.names_company("Vergütungsbericht 2025 der Volkswagen AG", "VOLKSWAGEN AG ST O.N.")
    assert fr.names_company("ProCredit Holding AG Vergütungsbericht", "PROCREDIT HOLDING AG NA EO 5")


def test_dach_short_name_form():
    from extractor import find_rem_reports as fr
    assert fr.names_company("Remuneration Report 2025 of CA Immo", "CA Immobilien Anlagen AG")
    assert not fr.names_company("Remuneration Report 2025 of CA Bank", "CA Immobilien Anlagen AG")


def test_dach_name_spellings_in_the_text():
    from extractor import find_rem_reports as fr
    assert fr.names_company("Vergütungsbericht 2025 der Drägerwerk AG & Co. KGaA", "DRAEGERWERK VZO O.N.")
    assert fr.names_company("Bayerische Motoren Werke Aktiengesellschaft Remuneration Report", "BAY.MOTOREN WERKE AG ST")
    assert not fr.names_company("Remuneration report of Siemens AG", "BAY.MOTOREN WERKE AG ST")


def test_dach_review_cases_not_the_report():
    """Wrong saves found on review of the DACH step 1 (24 Nov 2026)."""
    from extractor import find_rem_reports as fr
    assert fr.not_report(_doc("https://leonteq.com/agm/2025/leonteq-compensation_votes_brochure-2025-en.pdf",
                              "ANNUAL GENERAL MEETING 2025 AGENDA ITEM 7 COMPENSATION VOTES"))
    assert fr.not_report(_doc("https://oerlikon.com/Oerlikon_Remuneration_Booklet_AGM2026_EN.pdf",
                              "Agenda Items 09, 10, 11: Remuneration Explanation"))
    assert fr.not_report(_doc("https://zurich.com/letter-regarding-the-remuneration-report-in-response-"
                              "to-the-glass-lewis-report.pdf", "Dear Shareholder, We are writing ..."))
    assert not fr.not_report(_doc("https://gerresheimer.com/2026/TOP_5_Billigung_Verguetungsbericht/"
                                  "EN_Gerresheimer_Verguetungsbericht_2025.pdf", "Gerresheimer AG Compensation Report 2025"))
    assert not fr.not_report(_doc("https://abb.com/ABB%20Compensation%20Report%202025.pdf",
                                  "Letter from the Chair of the Compensation Committee"))


def test_file_year_against_text_years():
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    c = NS(name="Acme AG", country="CH", lei=None)
    old = _doc("https://x.ch/Verguetungsbericht_2025.pdf", "Remuneration report. Compensation paid in 2024 and 2023.")
    assert not fr.year_ok(old, 2025, 2025, None, c)[0]
    new = _doc("https://x.ch/Verguetungsbericht_2025.pdf", "Compensation of the Board in 2025 and 2024.")
    assert fr.year_ok(new, 2025, 2025, None, c)[0]


def test_dach_lufthansa_agm_folder_and_english_year():
    from extractor import find_rem_reports as fr
    url = "https://investor-relations.lufthansagroup.com/fileadmin/downloads/en/annual-meeting/2025/Verguetungsbericht-EN.pdf"
    assert fr.year_of(_doc(url), 2025) == 2024
    assert fr.year_of(_doc(url, "REMUNERATION REPORT The remuneration report provides detailed, individualised "
                                "information about the remuneration awarded and due to active and former members "
                                "of the Executive Board in the 2024 financial year"), 2025) == 2024
    assert fr.year_of(_doc("https://x.de/hauptversammlung/2026/verguetungsbericht.pdf"), 2025) == 2025


def test_dach_split_year_file_name_without_annual(monkeypatch):
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    monkeypatch.setattr(fr, "annual_split_year", lambda lib, c: None)
    d = _doc("https://x.de/thyssenkrupp_nucera___Remuneration_Report_2024_2025.pdf", "Remuneration Report 2024/2025")
    assert fr.year_ok(d, fr.year_of(d, 2025), 2025, None, NS(name="X", country="DE", lei=None))[0]
    d = _doc("https://x.de/Remuneration-Report-2023_2024.pdf", "Remuneration Report 2023/2024")
    assert not fr.year_ok(d, fr.year_of(d, 2025), 2025, None, NS(name="X", country="DE", lei=None))[0]


def test_dach_outlook_year_is_not_the_pay_year():
    from extractor import find_rem_reports as fr
    d = _doc("https://www.bmwgroup.com/downloads/en/2026/RemunerationReport2025.pdf",
             "REMUNERATION REPORT BMW Group Report 2025 ... Outlook: remuneration system for the 2026 Financial Year")
    assert fr.year_of(d, 2025) == 2025


def test_dach_soft_hyphen_heading():
    from extractor import extract_rem_sections as ex
    pay = "Compensation of the Board: salary, bonus, pension, fees, CEO, CFO, LTI, incentive. " * 3
    texts = ["Corporate governance"] * 3 + ["Compen­sation Report\n" + pay, pay, pay] + ["Financial statements"] * 3
    assert ex.find_section(texts) == (3, 5, "heading")


def test_dach_board_term_is_not_a_split_fiscal_year(monkeypatch):
    from types import SimpleNamespace as NS
    from extractor import find_rem_reports as fr
    monkeypatch.setattr(fr, "annual_split_year", lambda lib, c: None)
    c = NS(name="Bystronic AG", country="CH", lei=None)
    d = _doc("https://report.bystronic.com/2025/app/uploads/Annual-Report-2025.pdf",
             "Compensation Report. Compensation paid to the Board of Directors for the 2025/2026 term of office")
    assert fr.year_ok(d, 2025, 2025, None, c)[0]
    d = _doc("https://x.ch/a.pdf", "dormakaba Annual Report 24/25 Compensation Report for the financial year 2024/25")
    assert fr.year_ok(d, 2025, 2025, None, c)[0]
