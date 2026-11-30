"""extractor/cdp_excel.py: the runs' results as CDP's Excel template (cdp_push/CDP_data.xlsx)."""
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from extractor import cdp_excel as ce

LEI = "5493008H3828EMEXB082"     # valid check digits (push_to_cdp checks them)


def cell(value, unit="units", cur="EUR", **kw):
    return {"value": value, "printed": str(value), "unit": unit, "unit_printed": "", "currency_printed": cur,
            "quote": "q", "chunk_id": 0, **kw}


def item(pid, title, rd, rc, cdp_id, *, agg=False, hc=None, disclosure="individual", source="auto", **cells):
    return {"pay_line_id": pid,
            "mapping": {"role_detail": rd, "role_code": rc, "cdp_role_id": cdp_id, "mapping_source": source},
            "line": {"printed_title": title, "person_name": f"P {pid}", "is_aggregate": agg, "aggregate_headcount": hc,
                     "role_disclosure": disclosure, "row_label": title, **cells},
            "quote_check": {f: "exact" for f in cells}, "source_path": "DE_Acme_FY2025_Remuneration.pdf"}


def doc(cid, name, lines, fy="2025", period_end="2025-12-31"):
    return {"company_id": cid, "company_name": name, "country": "DE", "status": "ok", "fiscal_year": fy,
            "period_end": period_end, "chunk_pages": {"0": [12]}, "lines": lines}


@pytest.fixture
def run(tmp_path):
    r = tmp_path / "run"
    (r / "companies").mkdir(parents=True)
    lines = [
        item("a", "CEO", "ceo", "ceo", "R001", base_salary=cell(900, "thousands"), sti_paid=cell(450, "thousands"),
             sti_target=cell(100, form="pct_of_base"), sti_max=cell(150, form="pct_of_target")),
        item("b", "CFO", "cfo", "cfo", "R002", base_salary=cell(500000), sti_paid=cell(-5)),
        item("c", "Other members of the Executive Board", "exec_aggregate", "exec_aggregate", None, agg=True, hc=4,
             base_salary=cell(2000000)),
        item("d", "Chair of the Supervisory Board", "board_chair", "board_chair", None, base_salary=cell(300000)),
        item("e", "Head of Sales", "other_exec", "other_exec", "R050", source="suggestion", base_salary=cell(1)),
        item("f", "COO", "coo", "coo", "R003", base_salary=cell(0)),
    ]
    lines[1]["quote_check"]["sti_paid"] = "missing"
    (r / "companies" / "acme.json").write_text(json.dumps(doc("acme", "ACME AG", lines)), encoding="utf-8")
    # the same company under a second id (a share line): read once
    (r / "companies" / "acme-vz.json").write_text(json.dumps(doc("acme-vz", "ACME AG VZO", [lines[0]])),
                                                  encoding="utf-8")
    # a March year-end: 'FY26' to 29 March 2026 is not FY2025
    (r / "companies" / "late.json").write_text(json.dumps(doc("late", "Late plc", [lines[0]], "FY26", "2026-03-29")),
                                               encoding="utf-8")
    return r


@pytest.fixture
def datapoints(tmp_path):
    p = tmp_path / "dp.csv"
    head = ["company_id", "company_name", "grain", "role_row", "data_point", "value", "unit", "endpoint"]
    vals = [("legal_name", "ACME AG", ""), ("lei", LEI, ""), ("isin", "DE0007164600", ""), ("country_code", "DE", ""),
            ("website", "https://www.acme.de/en", ""), ("exchange", "Xetra (Deutsche Börse)", ""),
            ("listing_status", "listed", ""), ("fiscal_year", "2025", ""), ("revenue", "1234500000", "EUR"),
            ("total_assets", "2000000000", "EUR"), ("headcount", "4200", "employees"),
            ("controlling_owner", "none", ""), ("pe_stake_5pct", "no", "")]
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(head)
        for dp, v, u in vals:
            w.writerow(["acme", "ACME AG", "company", "", dp, v, u, "annual report p. 3"])
        w.writerow(["acme-vz", "ACME AG VZO", "company", "", "lei", LEI, "", "GLEIF"])
    return p


def sheet(path, name):
    rows = list(openpyxl.load_workbook(path, read_only=True)[name].iter_rows(values_only=True))
    return [dict(zip(rows[0], r)) for r in rows[1:]]


def test_same_title_and_salary_preserve_distinct_people(run, datapoints, tmp_path, monkeypatch):
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    path = run / "companies" / "acme.json"
    company = json.loads(path.read_text(encoding="utf-8"))
    second = item("second", "CEO", "ceo", "ceo", "R001", base_salary=cell(900, "thousands"))
    company["lines"].extend([second, second])
    path.write_text(json.dumps(company), encoding="utf-8")
    out = tmp_path / "CDP_data.xlsx"
    ce.build([run], datapoints, None, [], None, 2025, out)
    assert sum(r["role_title_internal"] == "CEO" for r in sheet(out, "Pay")) == 2


def test_build_fills_the_template(run, datapoints, tmp_path, monkeypatch):
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    out = tmp_path / "CDP_data.xlsx"
    s = ce.build([run], datapoints, None, [], None, 2025, out)
    pay = sheet(out, "Pay")
    by = {r["role_title_internal"]: r for r in pay}
    assert set(by) == {"CEO", "CFO", "MGMT"}                       # board, AI suggestion, zero base held
    ceo = by["CEO"]
    assert ceo["comp_base_salary"] == 900000 and ceo["units"] == "units"          # full units
    assert ceo["comp_sti_target"] == 100 and ceo["comp_sti_max"] == 150            # 150% of a 100% target
    assert ceo["role_title_generic"] == "Chief Executive Officer"
    assert ceo["source"].endswith("#page=12 (p. 12)")
    assert by["CFO"]["comp_sti_actual"] is None                     # negative / quote missing: left out
    mgmt = by["MGMT"]
    assert mgmt["is_aggregated"] is True and mgmt["aggregate_headcount"] == 4
    assert mgmt["aggregate_excludes"] == "the CEO"                  # "other members", CEO reported on his own
    assert len(pay) == 3 and s["counts"]["same line under two company ids"] == 1
    held = {r["reason"] for r in sheet(out.with_name("CDP_data_held.xlsx"), "Held pay lines")}
    assert "role proposed by the AI, to be approved" in held
    assert "base salary is zero (CDP needs above 0)" in held
    assert any(h.startswith("fiscal year 2026") for h in held)


def test_executive_aggregate_requires_headcount_and_exclusions(run, datapoints, tmp_path, monkeypatch):
    path = run / "companies" / "acme.json"
    d = json.loads(path.read_text(encoding="utf-8"))
    d["lines"].extend([
        item("g", "Internal Audit Department", "executive_management_group",
             "executive_team_aggregate", None, agg=True, hc=None,
             disclosure="aggregate", base_salary=cell(50000)),
        item("h", "Executive Team", "executive_management_group",
             "executive_team_aggregate", None, agg=True, hc=3,
             disclosure="aggregate", base_salary=cell(60000)),
    ])
    path.write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    out = tmp_path / "CDP_data.xlsx"
    ce.build([run], datapoints, None, [], None, 2025, out)
    pay = sheet(out, "Pay")
    assert len(pay) == 3  # only the valid management aggregate is included
    held = sheet(out.with_name("CDP_data_held.xlsx"), "Held pay lines")
    reasons = {r["reason"] for r in held}
    assert "aggregate without a headcount" in reasons
    assert "executive aggregate without exclusions" in reasons


def test_part_year_executive_without_months_is_held(run, datapoints, tmp_path, monkeypatch):
    path = run / "companies" / "acme.json"
    d = json.loads(path.read_text(encoding="utf-8"))
    part_year = item("g", "CFO", "cfo", "cfo", "R010", base_salary=cell(300000))
    part_year["line"]["period_coverage"] = "joined_in_year"
    part_year["line"]["months_in_role"] = None
    d["lines"].append(part_year)
    path.write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    out = tmp_path / "CDP_data.xlsx"
    ce.build([run], datapoints, None, [], None, 2025, out)
    pay = sheet(out, "Pay")
    assert sum(r["role_title_internal"] == "CFO" for r in pay) == 1
    held = sheet(out.with_name("CDP_data_held.xlsx"), "Held pay lines")
    assert any(r["reason"] == "part-year/former executive missing months in position"
               for r in held)


def test_companies_one_row_per_company(run, datapoints, tmp_path, monkeypatch):
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    out = tmp_path / "CDP_data.xlsx"
    ce.build([run], datapoints, None, [], None, 2025, out)
    comp = [c for c in sheet(out, "Companies") if c["company_name"] != "Late plc"]
    assert len(comp) == 1
    c = comp[0]
    assert (c["company_name"], c["lei"], c["website"], c["exchange_primary"]) == ("ACME AG", LEI, "acme.de", "XETR")
    names = {c["company_name"] for c in sheet(out, "Companies")}
    assert {r["company_name"] for r in sheet(out, "Pay")} <= names
    fin = sheet(out, "Financials")
    assert fin == [{"company_name": "ACME AG", "fiscal_year": 2025, "currency": "EUR", "revenue_m": 1234.5,
                    "total_assets_m": 2000, "employees": 4200, "source": "annual report p. 3"}]
    own = sheet(out, "Ownership")[0]
    assert own["controlling_owner"] == "widely_held" and own["has_pe_stake"] is None


def test_company_data_only_keeps_identity_without_financial_year(datapoints, tmp_path, monkeypatch):
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    with open(datapoints, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(["new", "New SA", "company", "", "legal_name", "New SA", "", "annual report"])
    companies = tmp_path / "companies.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Companies"
    ws.append(["company_id", "country", "isin"])
    ws.append(["acme", "DE", "DE0007164600"])
    ws.append(["new", "FR", "FR0000000001"])
    wb.save(companies)
    out = tmp_path / "CDP_data.xlsx"

    assert ce.main(["--datapoints", str(datapoints), "--companies", str(companies),
                    "--out", str(out)]) == 0
    rows = sheet(out, "Companies")
    assert {r["company_name"] for r in rows} == {"ACME AG", "New SA"}
    assert next(r for r in rows if r["company_name"] == "New SA")["country_code"] == "FR"
    assert sheet(out, "Pay") == []


def test_cdp_names_from_an_earlier_workbook(run, datapoints, tmp_path, monkeypatch):
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    earlier = tmp_path / "earlier.xlsx"
    wb = openpyxl.load_workbook(ce.TEMPLATE)
    ws = wb["Companies"]
    ws.delete_rows(2, ws.max_row)
    head = [c.value for c in ws[1]]
    ws.append([{"company_name": "Acme Aktiengesellschaft", "lei": LEI}.get(h) for h in head])
    wb.save(earlier)
    out = tmp_path / "CDP_data.xlsx"
    ce.build([run], datapoints, None, [earlier], None, 2025, out)
    assert {r["company_name"] for r in sheet(out, "Pay")} >= {"Acme Aktiengesellschaft"}


def test_value_checks_keep_values_out(run, datapoints, tmp_path, monkeypatch):
    """extractor.pay_values runs first: a flagged base salary holds the line, a flagged optional
    value is emptied, and the values workbook is written next to the CDP workbook."""
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    p = run / "companies" / "acme.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["lines"].append(item("g", "Deputy CEO", "deputy_ceo", "deputy_ceo", "R004",
                           base_salary=cell(900000, "thousands", printed="900")))      # x1000: a scale error
    cfo = next(x for x in d["lines"] if x["pay_line_id"] == "b")
    cfo["line"]["pension"] = cell(70000, printed="7,000")                               # not the printed figure
    cfo["quote_check"]["pension"] = "exact"
    p.write_text(json.dumps(d), encoding="utf-8")
    out = tmp_path / "CDP_data.xlsx"
    s = ce.build([run], datapoints, None, [], None, 2025, out)
    pay = {r["role_title_internal"]: r for r in sheet(out, "Pay")}
    assert "Deputy CEO" not in pay and pay["CFO"]["pension_contribution"] is None
    held = sheet(out.with_name("CDP_data_held.xlsx"), "Held pay lines")
    assert any(h["reason"] == "base salary: value check: value is printed x1000+ (pre-scaled)" for h in held)
    emptied = sheet(out.with_name("CDP_data_held.xlsx"), "Fields emptied")
    assert [(e["field"], e["why"]) for e in emptied] == [("pension", "value check: value differs from printed (sum or other)")]
    assert s["values_file"] == tmp_path / "pay_values.xlsx" and s["values_file"].exists()


def test_cdp_rules_with_fx(run, datapoints, tmp_path, monkeypatch):
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    fx = tmp_path / "fx.csv"
    fx.write_text("currency_code,year,rate_to_usd\nEUR,2025,1.08\n", encoding="utf-8")
    s = ce.build([run], datapoints, None, [], fx, 2025, tmp_path / "CDP_data.xlsx")
    assert s["cdp_rules"] and s["pay_rows"] == 3


@pytest.mark.parametrize("name,mic", [("London Stock Exchange", "XLON"), ("\tEuronext Athens Single Member", "XATH"),
                                      ("Bme - Bolsas Y Mercados Espanoles", "XMAD"), ("Wiener Börse", "XWBO"),
                                      ("Somewhere Else", None), ("", None)])
def test_exchange_mic(name, mic):
    assert ce.exchange_mic(name) == mic


def test_target_pct():
    base = Decimal(500000)
    assert ce.target_pct(Decimal(250), "amount", base=base, scale=Decimal(1000)) == 50
    assert ce.target_pct(Decimal(6), "months_of_salary", base=base, scale=Decimal(1)) == 50
    assert ce.target_pct(Decimal(2), "pct_of_target", base=base, scale=Decimal(1), target=Decimal(60)) == 120
    assert ce.target_pct(Decimal(2), "shares", base=base, scale=Decimal(1)) is None


def test_the_push_script_accepts_the_file(run, datapoints, tmp_path, monkeypatch):
    """push_to_cdp's own Pay plan, offline: CDP stood in by a stub holding the companies."""
    monkeypatch.setattr(ce.rl, "default_root", lambda: None)
    out = tmp_path / "CDP_data.xlsx"
    ce.build([run], datapoints, None, [], None, 2025, out)
    monkeypatch.syspath_prepend(str(ce.PUSH_DIR))
    import push_to_cdp as push
    comp = push.read_sheet(str(out), "Companies")
    assert not [e for r in comp for e in push._company_fields(r)[2]]

    class Stub:
        def live_names(self):
            return [{"company_id": f"c{i}", "company_name": r["company_name"],
                     "normalized_name": push.normalized_name(r["company_name"]), "aliases": None}
                    for i, r in enumerate(comp)]

        def fx(self, currencies):
            return {("EUR", 2025): Decimal("1.08")}

        def staged_hashes(self, hashes):
            return set()

    plan = push.plan_pay(Stub(), str(out), "test")
    assert [x["action"] for x in plan.lines] == ["stage"] * 3, [x.get("reason") for x in plan.lines]
    sys.modules.pop("push_to_cdp", None)
