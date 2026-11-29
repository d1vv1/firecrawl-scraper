"""The role-based pay runner (extractor/pay_roles.py), with the reports folder, the report
text and the AI all faked: no files outside tmp_path are read or written, and no AI is asked."""

import csv
import json
import logging

import pytest

from extractor import pay_roles as pr, ref_roles, report_library as rl
from extractor.datapoints import Origin
from extractor.pay_roles_schema import CORE_FIELDS, FIELDS
from extractor.scraper import Page
from extractor.sections import Chunk
from tests.test_ref_roles import write


def report(name, country="SE", path=None, fmt="pdf"):
    return rl.Report(company=name, country=country, region="Nordics", report_type="Remuneration",
                     format=fmt, file_name=f"{country}_{name}_FY2025_Remuneration.pdf",
                     path=path or f"C:/reports/{country}_{name}.pdf", lei=None,
                     cdp_company_id=None, period_end="2025-12-31", drive_link=None,
                     in_scope_28Oct="yes")


def test_read_origin_uses_markdown_for_the_exact_report(tmp_path):
    pdf = tmp_path / "annual.pdf"

    class Retriever:
        def markdown_for_path(self, path):
            assert path == pdf
            return (object(), "<!-- page 9 -->\nPay disclosure")

    origin, key = pr.read_origin({"path": str(pdf), "format": "pdf"}, md_only=True,
                                 retriever=Retriever())
    assert key.startswith("md_") and origin.pages[0].number == 9
    assert origin.pdf is None and origin.url.startswith("file:///")


def test_role_prompt_preserves_printed_titles_and_months_from_dates():
    prompt = " ".join(pr.prompts.system_prompt("role", CORE_FIELDS).split())
    assert "Do not replace it with `role_detail`, a role category" in prompt
    assert "count the inclusive" in prompt
    assert "Never guess the headcount or exclusions" in prompt


def test_clean_printed_title_removes_markdown_and_html_formatting():
    assert pr.clean_printed_title(
        "_CHIEF EXECUTIVE OFFICER / EXECUTIVE BOARD_<br>_MEMBER (FROM 01/01/2025)_"
    ) == "CHIEF EXECUTIVE OFFICER / EXECUTIVE BOARD MEMBER (FROM 01/01/2025)"


def cell(value=None, quote=None):
    c = {k: None for k in FIELDS["base_salary"].cell.model_fields}
    if value is not None:
        c.update(value=value, printed=f"{value:,.0f}".replace(",", " "), unit_printed="tkr",
                 unit="thousands", currency_printed="SEK", quote=quote or f"Grundlön|{value}",
                 chunk_id=1)
    return c


def line(title, base=None, suggested=None, name=None, aggregate=False):
    out = {"row_label": name or title, "printed_title": title, "person_name": name,
           "is_aggregate": aggregate,
           "aggregate_headcount": 7 if aggregate else None, "aggregate_excludes": None,
           "role_disclosure": "aggregate" if aggregate else "individual",
           "period_coverage": "full_year", "months_in_role": None, "period_quote": None,
           "suggested_role_detail": suggested, "suggested_cdp_role_id": None,
           "suggestion_reason": None, "quote": title, "chunk_id": 1}
    for f in CORE_FIELDS:
        out[f] = {k: None for k in FIELDS[f].cell.model_fields}
    out["base_salary"] = cell(base)
    return out


ANSWER = {"fiscal_year": "2025", "period_end": "2025-12-31", "lines": [
    line("Verkställande direktör", 12400, suggested="ceo", name="Anna A"),
    line("Tidigare VD (till 31 mars)", 3100, suggested="ceo", name="Bo B"),
    line("Head of Group Sustainability", 2900, suggested="exco_member", name="Cy C"),
    line("Senior adviser", 800, suggested=None, name="Di D"),
]}


def gap_cells(user):
    """The fake AI's gap-fill answer: every asked cell found again as 99, quoted from the text."""
    out = []
    for ln in user.split("Cells to check:")[1].split("\n\n")[0].strip().splitlines():
        ref, title, field = [p.strip() for p in ln[len("- line_ref "):].split("|")][:3]
        out.append({"line_ref": ref, "field": field, "found": True, "value": 99, "printed": "99",
                    "unit_printed": "tkr", "unit": "thousands", "currency_printed": "SEK",
                    "form": None, "includes": None, "quote": "Totalt|20 000", "chunk_id": 1,
                    "not_found_reason": None})
    return out


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """A fake reports folder, report text and AI; runs and cache in tmp_path."""
    xlsx = write(tmp_path / "ref_roles.xlsx")
    calls = []

    def call_llm(system, user, schema, images=None):
        calls.append({"system": system, "user": user, "schema": schema.__name__})
        logging.getLogger("extractor.llm").info("LLM %s: %d prompt + %d completion tokens",
                                                schema.__name__, 1000, 200)
        if schema.__name__ == "GapAnswer":
            return schema.model_validate({"cells": gap_cells(user)})
        return schema.model_validate(ANSWER)

    def read_origin(rep):
        pages = [Page(1, "Ersättning till ledande befattningshavare\nVD|12 400\n"
                         "Grundlön|12400\nGrundlön|3100\nGrundlön|2900\nGrundlön|800\n"
                         "Totalt|20 000")]
        chunks = {1: Chunk(1, pages[0].text, [1])}
        return Origin("pdf", "file:///x.pdf", "x.pdf (PDF)", "PARSE", "now", pages, chunks), "k"

    reports = {"Acme AB": report("Acme"), "Acme B": report("Acme"),     # same PDF: share lines
               "Nordbolag AB": report("Nordbolag")}

    def local_reports(lib, name, country, lei):
        if name == "Noreport Oy":
            return {"Annual": rl.Report(**{**report("Noreport", "FI").__dict__,
                                           "report_type": "Annual", "file_name": "FI_ann.pdf"})}, "name-exact"
        return ({"Remuneration": reports[name]}, "name-exact") if name in reports else ({}, "")

    monkeypatch.setattr(pr.llm, "call_llm", call_llm)
    monkeypatch.setattr(pr.llm, "model_name", lambda: "fake-model")
    monkeypatch.setattr(pr, "read_origin", read_origin)
    monkeypatch.setattr(pr.rl, "local_reports", local_reports)
    monkeypatch.setattr(pr.rl, "default_root", lambda: str(tmp_path))
    monkeypatch.setattr(pr.rl, "ReportRetriever", lambda root: object())
    monkeypatch.setattr(pr, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(pr, "load_cdp_roles", lambda repo, ref: [("R011", "Chief Strategy Officer")])
    companies = tmp_path / "companies.csv"
    with companies.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["company_id", "company_name", "country", "lei", "run_required"])
        for row in [("acme-a", "Acme AB", "SE", "", "Pay Data"), ("acme-b", "Acme B", "SE", "", ""),
                    ("nord", "Nordbolag AB", "SE", "", "Company Data"),
                    ("nore", "Noreport Oy", "FI", "", "Pay Data"),
                    ("dk1", "Dansk A/S", "DK", "", "Pay Data")]:
            w.writerow(row)
    base = ["--companies", str(companies), "--ref-roles", str(xlsx), "--images", "off"]
    return {"tmp": tmp_path, "calls": calls, "args": base, "xlsx": xlsx}


def summary(env, run_id):
    with (env["tmp"] / "runs" / run_id / "summary.csv").open(encoding="utf-8-sig") as fh:
        return {r["company_id"]: r for r in csv.DictReader(fh)}


class TestRun:
    def test_role_run_end_to_end(self, env):
        rc = pr.main(["--mode", "role", "--roles", "required", "--countries", "SE,FI",
                      "--run-id", "r1"] + env["args"])
        assert rc == 0
        s = summary(env, "r1")
        assert set(s) == {"acme-a", "acme-b", "nord", "nore"}           # DK filtered out
        assert s["acme-a"]["status"] == "ok" and s["acme-a"]["lines"] == "4"
        assert s["acme-b"]["status"] == "duplicate_of:acme-a"
        assert s["nore"]["status"] == "no_local_report"
        assert s["nore"]["note"] == "annual_only:FI_ann.pdf"
        assert s["acme-a"]["prompt_tokens"] == "1000" and s["acme-a"]["cached"] == "False"
        # acme-a and nord: two AI calls; the duplicate and the missing one ask nothing
        assert len(env["calls"]) == 2
        assert "Roles to extract:" in env["calls"][0]["user"]
        assert "- R011: Chief Strategy Officer" in env["calls"][0]["user"]
        run = json.loads((env["tmp"] / "runs" / "r1" / "run.json").read_text(encoding="utf-8"))
        assert run["mode"] == "role" and run["ref_roles_version"].startswith("0.1-test+")
        assert run["statuses"] == {"ok": 2, "duplicate_of": 1, "no_local_report": 1}

    def test_lines_are_mapped_in_code_first(self, env):
        pr.main(["--mode", "all", "--only", "acme-a", "--run-id", "r2"] + env["args"])
        saved = json.loads((env["tmp"] / "runs" / "r2" / "companies" / "acme-a.json")
                           .read_text(encoding="utf-8"))
        m = {x["line"]["printed_title"]: x["mapping"] for x in saved["lines"]}
        assert m["Verkställande direktör"]["mapping_source"] == "auto"
        assert m["Verkställande direktör"]["cdp_role_id"] == "R001"
        former = m["Tidigare VD (till 31 mars)"]
        assert (former["role_detail"], former["title_part_year"]) == ("ceo", True)
        assert (m["Head of Group Sustainability"]["mapping_source"],
                m["Head of Group Sustainability"]["mapping_confidence"]) == ("suggestion", "medium")
        assert m["Senior adviser"]["mapping_source"] == "unmapped"
        assert saved["lines"][0]["line"]["base_salary"]["printed"] == "12 400"   # verbatim
        assert saved["report"]["file_name"] == "SE_Acme_FY2025_Remuneration.pdf"

    def test_resume_skips_done_companies_and_cache_skips_the_ai(self, env):
        args = ["--mode", "all", "--countries", "SE", "--run-id", "r3"] + env["args"]
        pr.main(args)
        n = len(env["calls"])
        pr.main(args)                                   # resume: everything done
        assert len(env["calls"]) == n
        pr.main(args + ["--force"])                     # forced: same requests, from the cache
        assert len(env["calls"]) == n
        assert summary(env, "r3")["acme-a"]["cached"] == "True"

    def test_dry_run_asks_nothing_and_writes_nothing(self, env, capsys, monkeypatch):
        from extractor import ocr
        monkeypatch.setattr(ocr, "ENABLED", True)
        rc = pr.main(["--mode", "role", "--countries", "SE", "--dry-run"] + env["args"])
        assert rc == 0 and env["calls"] == []
        assert ocr.ENABLED is False                     # scans are reported, not read by the AI
        assert not (env["tmp"] / "runs").exists()
        assert "estimated prompt tokens" in capsys.readouterr().out

    def test_by_field_asks_only_those_fields(self, env):
        global ANSWER
        pr.main(["--mode", "field", "--fields", "base_salary", "--only", "nord",
                 "--run-id", "r4"] + env["args"])
        assert "### base_salary" in env["calls"][0]["system"]
        assert "### pension" not in env["calls"][0]["system"]

    def test_a_failing_company_does_not_stop_the_run(self, env, monkeypatch):
        def boom(rep):
            raise RuntimeError("unreadable PDF")
        monkeypatch.setattr(pr, "read_origin", boom)
        rc = pr.main(["--mode", "all", "--countries", "SE", "--run-id", "r5"] + env["args"])
        assert rc == 1
        s = summary(env, "r5")
        assert s["acme-a"]["status"] == "error" and "unreadable PDF" in s["acme-a"]["note"]
        assert (env["tmp"] / "runs" / "r5" / "companies" / "acme-a.error.json").exists()

    def test_recheck_grades_quotes_again_without_the_ai(self, env):
        pr.main(["--mode", "all", "--only", "acme-a", "--run-id", "rc"] + env["args"])
        path = env["tmp"] / "runs" / "rc" / "companies" / "acme-a.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        for it in doc["lines"]:
            it["quote_check"] = {"base_salary": False}          # an old, ungraded run
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        n = len(env["calls"])
        assert pr.main(["--recheck", "rc"]) == 0
        assert len(env["calls"]) == n
        doc = json.loads(path.read_text(encoding="utf-8"))
        assert doc["lines"][0]["quote_check"]["base_salary"] == "exact"

    def test_remap_uses_the_current_workbook_without_the_ai(self, env):
        pr.main(["--mode", "all", "--only", "acme-a", "--run-id", "rm"] + env["args"])
        path = env["tmp"] / "runs" / "rm" / "companies" / "acme-a.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        for it in doc["lines"]:
            it["mapping"] = {"mapping_source": "unmapped", "role_detail": "", "role_code": ""}
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        n = len(env["calls"])
        assert pr.main(["--remap", "rm", "--ref-roles", str(env["xlsx"])]) == 0
        assert len(env["calls"]) == n
        doc = json.loads(path.read_text(encoding="utf-8"))
        assert doc["lines"][0]["mapping"]["role_detail"] == "ceo" and doc["mapped_auto"] >= 1

    def test_bad_requests(self, env, capsys):
        assert pr.main(["--mode", "field"] + env["args"]) == 1             # no fields
        assert pr.main(["--mode", "role", "--roles", "wizard"] + env["args"]) == 1
        assert pr.main(["--mode", "gapfill"] + env["args"]) == 1           # needs --from-run
        assert pr.main(["--mode", "gapfill", "--from-run", "nope"] + env["args"]) == 1


class TestMapRole:
    @pytest.fixture()
    def ref(self, tmp_path):
        return ref_roles.load(write(tmp_path / "ref_roles.xlsx"))

    @pytest.fixture()
    def real_like(self, tmp_path):
        """A workbook with former_* rows and a group title, like the real one."""
        from tests.test_ref_roles import DETAILS, ROLES, TITLES
        roles = ROLES + [("executive_team_aggregate", "Y")]
        details = DETAILS + [("former_ceo", "Y", "ceo", "R001"),
                             ("former_executive", "Y", "other_executive", "R338"),
                             ("former_board_member", "Y", "board_member", ""),
                             ("executive_management_group", "Y", "executive_team_aggregate", "")]
        titles = TITLES + [("executive_management_group", "Executive Board Group", "en",
                            "phrase", "agreed", "")]
        return ref_roles.load(write(tmp_path / "real_like.xlsx", roles=roles, details=details,
                                    titles=titles))

    def test_workbook_title_beats_the_suggestion(self, ref):
        m = pr.map_role(ref, line("Group CFO", suggested="ceo"), "SE", set())
        assert (m["role_detail"], m["mapping_source"], m["note"]) == ("cfo", "auto", "AI suggested ceo")

    def test_cdp_role_only_from_the_list_given(self, ref):
        ln = line("Chief Strategy Officer")
        ln["suggested_cdp_role_id"] = "R011"
        assert pr.map_role(ref, ln, "SE", {"R011"})["cdp_role_id"] == "R011"
        assert pr.map_role(ref, ln, "SE", set())["mapping_source"] == "unmapped"

    def test_row_label_is_matched_when_the_title_is_not(self, ref):
        ln = line("Henrik Lind", suggested="non_executive_director")      # a name as title
        ln["row_label"] = "Henrik Lind, Styrelseordförande"
        m = pr.map_role(ref, ln, "SE", set())
        assert (m["role_detail"], m["mapping_source"]) == ("board_chair", "auto")

    def test_a_holder_who_left_gets_the_former_role(self, real_like):
        ln = line("CFO until 30 June", suggested="former_executive")
        ln["period_coverage"] = "left_in_year"
        m = pr.map_role(real_like, ln, "SE", set())
        assert (m["role_detail"], m["role_code"], m["held_role_detail"]) == \
            ("former_executive", "cfo", "cfo")
        assert "note" not in m                          # agrees with the AI now
        ln["printed_title"], ln["suggested_role_detail"] = "CEO", "former_ceo"
        assert pr.map_role(real_like, ln, "SE", set())["role_detail"] == "former_ceo"
        ln["period_coverage"] = "joined_in_year"         # a new CEO is not a former one
        assert pr.map_role(real_like, ln, "SE", set())["role_detail"] == "ceo"

    def test_group_title_on_a_person_line_is_a_member_of_the_group(self, real_like):
        # 29 Nov 2026: the group's title over one person's row is a plain member, in code
        ln = line("Member of the Executive Board Group", suggested="exco_member")
        m = pr.map_role(real_like, ln, "SE", set())
        assert (m["role_detail"], m["mapping_source"], m["mapping_confidence"]) == \
            ("exco_member", "auto", "medium")
        assert "group title" in m["note"] and "member of the group" in m["note"]
        ln["suggested_role_detail"] = ""                 # no suggestion: still a member
        assert pr.map_role(real_like, ln, "SE", set())["role_detail"] == "exco_member"
        ln["is_aggregate"] = True                        # the group's own line
        m = pr.map_role(real_like, ln, "SE", set())
        assert (m["role_detail"], m["mapping_source"]) == ("executive_management_group", "auto")

    def test_a_function_the_ai_saw_beats_the_group_title(self, real_like):
        ln = line("Executive Board Group", suggested="cfo")   # the CFO's row under the heading
        m = pr.map_role(real_like, ln, "SE", set())
        assert (m["role_detail"], m["mapping_source"]) == ("cfo", "suggestion")
        assert "group title" in m["note"]

    def test_a_former_member_under_the_group_title_stays_former(self, real_like):
        ln = line("Ehemalige Executive Board Group", suggested="former_executive")
        m = pr.map_role(real_like, ln, "DE", set())
        assert (m["role_detail"], m["mapping_source"]) == ("former_executive", "auto")

    def test_a_printed_function_beats_a_membership_title(self, real_like):
        ln = line("Member of the Management Board (CFO)", suggested="exco_member")
        m = pr.map_role(real_like, ln, "DE", set())
        assert (m["role_detail"], m["role_code"], m["mapping_source"]) == ("cfo", "cfo", "auto")
        assert "printed with a membership title" in m["note"]
        assert "also_role_details" not in m
        ln = line("Member of the Management Board", suggested="cfo")   # CFO not printed
        assert pr.map_role(real_like, ln, "DE", set())["role_detail"] == "exco_member"

    def test_group_member_picks_supervisory_or_board(self):
        M = type("M", (), {})
        b = M(); b.role_code, b.title = "board_aggregate", "Non-executive directors"
        s = M(); s.role_code, s.title = "board_aggregate", "Supervisory Board"
        assert pr.group_member(b, {"printed_title": "Non-Executive Directors"}) == "non_executive_director"
        assert pr.group_member(s, {"printed_title": "Member of Supervisory Board"}) == "supervisory_board_member"
        b2 = M(); b2.role_code, b2.title = "board_aggregate", "Aufsichtsrat"
        assert pr.group_member(b2, {"printed_title": "Mitglieder des Aufsichtsrats"}) == "supervisory_board_member"

    def test_nomination_committee_member_is_excluded(self, ref):
        ln = line("Head of nomination committee")           # committee fee only, no board fee
        assert pr.map_role(ref, ln, "NO", set())["excluded"].startswith("nomination committee")
        ln = line("Board member and member of the nomination committee", 275)   # a board fee
        assert "excluded" not in pr.map_role(ref, ln, "NO", set())
        ln = line("Ledamot i valberedningen")
        assert "excluded" in pr.map_role(ref, ln, "SE", set())

    def test_a_second_function_in_the_title_is_recorded(self, ref):
        ln = line("Deputy CEO and CFO")
        m = pr.map_role(ref, ln, "FI", set())
        assert m["role_detail"] == "deputy_ceo" and m["also_role_details"] == ["cfo"]

    def test_unknown_suggestion_is_unmapped(self, ref):
        m = pr.map_role(ref, line("Chief Wizard", suggested="wizard"), "SE", set())
        assert m["mapping_source"] == "unmapped" and "wizard" in m["note"]


GOODTECH_PAGE = """| Name | Role | Year | Fee | Committee | Other | Total |
|---|---|---|---|---|---|---|
|Mimi Kristine Berdal|Chairerson|2025|550|30|82|**662**|
||p|2024|535|10||**545**|
|Benedicte Willumsen Grie|Board member|2025|275|35||**310**|
|g||2024|138|||**138**|"""

CUT_TABLE = """| Name | Base salary | Pension | Total |
|---|---|---|---|
| Anna A | 1 000 | 100 | 1 100 |

| Bo B | 900 | 90 | 990 |
|---|---|---|---|
| Cy C | 800 | 80 | 880 |"""

CLEAN = """| Name | Base salary | Pension | Total |
|---|---|---|---|
| Anna A | 1 000 | 100 | 1 100 |
| Bo B | 900 | 90 | 990 |"""


class TestBrokenTables:
    def test_wrapped_labels_are_fragment_rows(self):
        found = pr.broken_tables(GOODTECH_PAGE)
        assert any(f.startswith("fragment row: |g|") for f in found)
        assert any("||p|2024" in f for f in found)

    def test_cut_table_shows_figures_as_header(self):
        found = pr.broken_tables(CUT_TABLE)
        assert any(f.startswith("figures in a header row") for f in found)
        assert any(f.startswith("table cut in two") for f in found)

    def test_clean_table(self):
        assert pr.broken_tables(CLEAN) == []
        assert pr.broken_tables("no tables here") == []

    def test_year_headers_are_fine_split_years_are_not(self):
        assert pr.broken_tables("|Tkr|2025|2024|2023|\n|---|---|---|---|\n|VD|4 100|3 900|3 500|") == []
        assert pr.broken_tables("||**2025**||**2024**||\n|---|---|---|---|---|---|") == []
        assert pr.broken_tables("||**20**|**25**|**20**|**24**|\n|---|---|---|---|---|")

    def test_auto_images_only_for_broken_pages(self, monkeypatch, tmp_path):
        pdf = tmp_path / "x.pdf"
        pdf.write_bytes(b"%PDF")
        origin = Origin("pdf", "u", "s", "PARSE", "now",
                        [Page(1, CLEAN), Page(2, GOODTECH_PAGE)], {}, pdf=pdf)
        monkeypatch.setattr(pr.pay, "table_pages", lambda chunks, texts: [1, 2])
        assert pr.image_pages("auto", [], origin) == [2]
        assert pr.image_pages("on", [], origin) == [1, 2]
        assert pr.image_pages("off", [], origin) == []


def test_blank_company_ids_get_a_stable_fallback(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("company_id,company_name,country,lei\n,Stora Enso A,SE,\n,Stora Enso R,SE,\n"
                 "x1,Acme,SE,\n", encoding="utf-8")
    ids = [c.company_id for c in pr.read_companies(p, set(), set(), 0)]
    assert ids == ["noid-stora-enso-a-se", "noid-stora-enso-r-se", "x1"]
    # one id on two rows: share lines of one company ("SEB A", "SEB C"), read once
    p.write_text("company_id,company_name,country,lei\nseb,SEB A,SE,\nseb,SEB C,SE,\n",
                 encoding="utf-8")
    (seb,) = pr.read_companies(p, set(), set(), 0)
    assert (seb.company_name, seb.also_listed_as) == ("SEB A", ["SEB C"])


def test_pay_line_id_is_stable():
    a = pr.pay_line_id("c1", "2025", {"printed_title": "VD ", "person_name": "Anna"})
    assert a == pr.pay_line_id("c1", "2025", {"printed_title": "vd", "person_name": "anna"})
    assert a != pr.pay_line_id("c1", "2024", {"printed_title": "VD", "person_name": "Anna"})


def test_undo_table_gives_the_ai_figure_back():
    ln = line("CFO", 2062)
    ln["base_salary"].update(previous={"value": 2026, "printed": "2 026", "quote": "q"},
                             table_note="Camelot")
    ln["pension"] = {**cell(103), "table_note": "Camelot", "previous": None}
    item = {"line": ln, "table_check": {"base_salary": "table_replaced",
                                        "pension": "table_added"}, "table_row": {}}
    pr.undo_table(item)
    assert ln["base_salary"]["value"] == 2026 and "table_note" not in ln["base_salary"]
    assert ln["pension"] is None and "table_check" not in item


def test_a_failed_gapfill_call_keeps_the_first_pass(monkeypatch, tmp_path):
    from types import SimpleNamespace
    doc = {"company_id": "c1", "company_name": "Eukedos", "country": "IT", "status": "ok",
           "report": {}, "lines": [{"pay_line_id": "p1", "line": line("CEO", 5)}]}
    monkeypatch.setattr(pr, "gaps_of", lambda d: [("p1", "total")])
    monkeypatch.setattr(pr.ref_roles, "load", lambda p: None)
    monkeypatch.setattr(pr, "build_request", lambda *a: (None, [], "", "", [], "k"))

    def boom(*a):
        raise ValueError("length limit")
    monkeypatch.setattr(pr, "ask", boom)
    req = SimpleNamespace(ref_path=None, from_run="r1")
    row = pr.run_gapfill(doc, req, tmp_path)
    saved = json.loads((tmp_path / "companies" / "c1.json").read_text(encoding="utf-8"))
    assert row["status"] == "ok" and "first-pass lines kept" in row["note"]
    assert len(saved["lines"]) == 1 and "error" in saved["gapfill"]


def test_find_reports_reads_the_annual_report_with_source_annual(monkeypatch):
    rem = report("Acme")
    ann = rl.Report(**{**report("Acme").__dict__, "report_type": "Annual",
                       "file_name": "SE_Acme_FY2025_Annual.pdf", "path": "C:/reports/ann.pdf"})
    monkeypatch.setattr(pr.rl, "local_reports",
                        lambda lib, n, c, lei: ({"Remuneration": rem, "Annual": ann}, "name-exact"))
    a, b = pr.Company("a", "Acme AB", "SE", ""), pr.Company("b", "Acme AB", "SE", "")
    pr.find_reports([a], object())
    pr.find_reports([b], object(), "annual")
    assert a.report["path"] == rem.path and b.report["path"] == ann.path


class TestMapRoleNov29:
    """29 Nov 2026 role fixes, on a workbook like the real one."""

    @pytest.fixture()
    def ref(self, tmp_path):
        from tests.test_ref_roles import DETAILS, ROLES, TITLES
        roles = ROLES + [("executive_team_aggregate", "Y")]
        details = DETAILS + [("former_executive", "Y", "other_executive", "R338"),
                             ("executive_management_group", "Y", "executive_team_aggregate", "")]
        titles = TITLES + [("executive_management_group", "Senior management", "en", "phrase", "agreed", "")]
        return ref_roles.load(write(tmp_path / "r.xlsx", roles=roles, details=details, titles=titles))

    def test_a_function_in_the_row_label_only_does_not_count(self, ref):
        ln = line("Senior Management Member", suggested="exco_member")
        ln["row_label"] = "Marco Bassetti, who is also Chief Executive Officer of a subsidiary (CEO)"
        m = pr.map_role(ref, ln, "FR", set())
        assert m["role_detail"] == "exco_member"

    def test_former_in_the_title_and_the_ai_agrees(self, ref):
        ln = line("Former Member of the Management Board", suggested="former_executive")
        m = pr.map_role(ref, ln, "DE", set())
        assert (m["role_detail"], m["role_code"], m["held_role_detail"]) == \
            ("former_executive", "other_executive", "exco_member")

    def test_a_past_function_in_the_title_does_not_count(self, ref):
        ln = line("Member of the Management Board (previously CEO of Insurance)", suggested="exco_member")
        assert pr.map_role(ref, ln, "GB", set())["role_detail"] == "exco_member"

    def test_a_proposed_membership_title_gives_way_to_the_ais_function(self, tmp_path):
        from tests.test_ref_roles import DETAILS, ROLES, TITLES
        titles = TITLES + [("exco_member", "Management Board member", "en", "phrase", "proposed", "")]
        ref = ref_roles.load(write(tmp_path / "p.xlsx", roles=ROLES, details=DETAILS, titles=titles))
        ln = line("Management Board member", suggested="ceo")
        m = pr.map_role(ref, ln, "NL", set())
        assert (m["role_detail"], m["mapping_source"]) == ("ceo", "suggestion")
        assert "proposed membership title" in m["note"]
        ln = line("Member of the Management Board", suggested="ceo")   # an agreed title stands
        assert pr.map_role(ref, ln, "NL", set())["role_detail"] == "exco_member"

def test_report_listing_distinguishes_index_from_pay_table():
    from extractor.scraper import Page

    index = ("Relazione sulla remunerazione Sezione I (pubblicato 26/03/2026)\n"
             "Relazione sulla remunerazione Sezione II (pubblicato 26/03/2026)")
    assert pr.report_listing([Page(1, index)])
    assert not pr.report_listing([Page(1, index + "\n|Name|CEO|Salary|")])
    assert not pr.report_listing([Page(1, "Executive report\nCEO salary")])

def test_internal_audit_department_is_excluded_as_an_executive_group(monkeypatch):
    monkeypatch.setattr(pr, "_map_role", lambda *a: {"role_code": "executive_team_aggregate", "mapping_source": "auto"})
    item = {"printed_title": "Internal Audit Department", "is_aggregate": True}
    # No workbook title matching is needed for these exact department labels.
    from types import SimpleNamespace
    ref = SimpleNamespace(details={}, titles=[])
    assert pr.map_role(ref, item, "GR", set())["excluded"].startswith("internal audit")
