"""extractor/pay_ranges.py: pay ranges per role from the CDP pushes, and the new runs placed in them."""
import json

import openpyxl
import pytest

from extractor import cdp_excel as ce, pay_ranges as pr, ref_roles

REF_OK = True
try:
    REF = ref_roles.load()
except Exception:  # noqa: BLE001 - the role workbook is outside the repo
    REF_OK = False
needs_ref = pytest.mark.skipif(not REF_OK, reason="ref_roles.xlsx not found (REF_ROLES_XLSX)")


def push_workbook(path, rows, companies):
    wb = openpyxl.load_workbook(ce.TEMPLATE)
    for name, data in (("Pay", rows), ("Companies", companies)):
        ws = wb[name]
        ws.delete_rows(2, ws.max_row)
        head = [c.value for c in ws[1]]
        for r in data:
            ws.append([r.get(h) for h in head])
    wb.save(path)


def pay_row(company, country, title, base, units="units", cur="EUR", **kw):
    return {"reporting_year": 2025, "company_name": company, "location_country": country, "role_title_internal": title,
            "currency_code": cur, "units": units, "comp_base_salary": base, "is_aggregated": False, **kw}


@pytest.fixture
def fx(tmp_path):
    p = tmp_path / "fx.csv"
    p.write_text("year,currency_code,rate_to_usd\n2025,EUR,1.10\n2025,GBP,1.25\n", encoding="utf-8")
    return pr.load_fx(p)


@needs_ref
def test_reference_maps_titles_and_converts(tmp_path, fx):
    wb = tmp_path / "push.xlsx"
    rows = [pay_row("A AG", "DE", "Vorstandsvorsitzender", 1000, units="thousands", comp_sti_target=100,
                    comp_sti_target_basis="pct_of_base", comp_sti_max=200, comp_sti_max_basis="pct_of_target"),
            pay_row("B plc", None, "CFO", 400000, cur="GBP", comp_sti_target=200000, comp_sti_target_basis="amount"),
            pay_row("C SA", "ES", "Something unknown", 100),
            dict(pay_row("D NV", "NL", "MGMT", 900000), is_aggregated=True)]
    push_workbook(wb, rows, [{"company_name": "B plc", "country_code": "GB"}])
    refv, unmapped = pr.reference([wb], fx, REF)
    got = {(r.role, r.field): round(r.value, 1) for r in refv.itertuples()}
    assert got[("ceo", "base_salary")] == 1_100_000.0          # 1,000 thousand EUR x 1.10
    assert got[("ceo", "sti_target")] == 100 and got[("ceo", "sti_max")] == 200   # 200% of a 100% target
    assert got[("cfo", "base_salary")] == 500_000.0            # GBP x 1.25, country from Companies
    assert got[("cfo", "sti_target")] == 50.0                   # an amount turned into % of base
    assert set(refv["region"]) == {"DACH", "UK"}
    assert list(unmapped["title"]) == ["Something unknown"]     # group line left out, unknown title listed


def test_ranges_and_bands():
    import pandas as pd
    vals = [100_000 * (1 + i / 10) for i in range(20)]
    refv = pd.DataFrame({"company": [f"c{i}" for i in range(20)], "country": "DE", "region": "DACH", "role": "ceo",
                         "role label": "Chief Executive Officer", "field": "base_salary", "value": vals})
    by_all, arrays = pr.ranges(refv, "all")
    rec = by_all.iloc[0]
    assert rec["Values"] == 20 and rec["Companies"] == 20 and rec["Q1"] < rec["Median"] < rec["Q3"]
    r = arrays[("all", "ceo", "base_salary", "")][1]
    assert pr.band(rec["Median"], r) == "within quartiles"
    assert pr.band(r["Upper extreme"] * 2, r) == "far above (extreme)"
    assert pr.band(r["Lower fence"] * 0.99, r).startswith(("below", "far below"))


def test_place_uses_the_most_specific_range():
    import pandas as pd
    refv = pd.DataFrame({"company": [f"c{i}" for i in range(30)], "role": "ceo", "role label": "CEO", "field": "base_salary",
                         "country": ["DE"] * 10 + ["AT"] * 20, "region": "DACH", "value": [5e5 + i * 1e4 for i in range(30)]})
    arrays = {}
    for level in ("all", "region", "country"):
        arrays.update(pr.ranges(refv, level)[1])
    new = pd.DataFrame([{"Country": "DE", "Region": "DACH", "role": "ceo", "field": "base_salary", "Group": "executive", "Value": 5.5e5},
                        {"Country": "CH", "Region": "DACH", "role": "ceo", "field": "base_salary", "Group": "executive", "Value": 5.5e5},
                        {"Country": "SE", "Region": "Nordics", "role": "ceo", "field": "base_salary", "Group": "executive", "Value": 5.5e5},
                        {"Country": "DE", "Region": "DACH", "role": "board_chair", "field": "base_salary", "Group": "board", "Value": 1e5}])
    out = pr.place(new, arrays, min_group=8)
    assert list(out["Compared with"][:3]) == ["DE", "DACH", "all regions"]
    assert out["Band"][3] == "no reference (board role)"


@needs_ref
def test_cli_writes_the_workbook(tmp_path, fx):
    wb = tmp_path / "push.xlsx"
    push_workbook(wb, [pay_row(f"Co{i} AG", "DE", "CEO", 500000 + i * 10000) for i in range(10)], [])
    run = tmp_path / "run" / "companies"
    run.mkdir(parents=True)
    line = {"pay_line_id": "x", "mapping": {"role_detail": "ceo", "role_code": "ceo", "mapping_source": "auto"},
            "line": {"printed_title": "CEO", "person_name": "P", "role_disclosure": "individual",
                     "base_salary": {"value": 9_000_000, "printed": "9,000,000", "unit": "units", "currency_printed": "EUR",
                                     "quote": "q", "chunk_id": 0}},
            "quote_check": {"base_salary": "exact"}}
    (run / "x.json").write_text(json.dumps({"company_id": "x", "company_name": "X AG", "country": "DE", "status": "ok",
                                            "fiscal_year": "2025", "period_end": "2025-12-31", "lines": [line]}), encoding="utf-8")
    fxp = tmp_path / "fx.csv"
    fxp.write_text("year,currency_code,rate_to_usd\n2025,EUR,1.10\n", encoding="utf-8")
    out = tmp_path / "ranges.xlsx"
    assert pr.main(["--reference", str(wb), "--pay-run", str(tmp_path / "run"), "--fx", str(fxp), "--out", str(out)]) == 0
    book = openpyxl.load_workbook(out, read_only=True)
    assert book.sheetnames[:8] == ["Summary", "By region", "Ranges by role", "Ranges by region", "Ranges by country",
                                   "New run values", "Beyond range", "Unmapped titles"]
    rows = list(book["New run values"].iter_rows(values_only=True))
    head = rows[0]
    assert rows[1][head.index("Band")] == "far above (extreme)" and rows[1][head.index("Compared with")] == "DE"


@needs_ref
def test_cdp_excel_keeps_out_values_far_outside_the_cdp_range(tmp_path):
    """With --reference: a full-year value far outside its role's range in the pushed pay is kept out
    (a base salary holds the line); the same value for someone who joined in the year is a review flag."""
    push = tmp_path / "push.xlsx"
    push_workbook(push, [pay_row(f"Co{i} AG", "DE", "CEO", 500000 + i * 10000) for i in range(10)], [])
    fxp = tmp_path / "fx.csv"
    fxp.write_text("year,currency_code,rate_to_usd\n2025,EUR,1.10\n", encoding="utf-8")
    run = tmp_path / "run" / "companies"
    run.mkdir(parents=True)

    def line(pid, base, period):
        return {"pay_line_id": pid, "mapping": {"role_detail": "ceo", "role_code": "ceo", "cdp_role_id": "R001",
                                                "mapping_source": "auto"},
                "line": {"printed_title": "CEO", "person_name": pid, "role_disclosure": "individual",
                         "period_coverage": period,
                         "months_in_role": 6 if period == "joined_in_year" else None,
                         "base_salary": {"value": base, "printed": f"{base:,}", "unit": "units", "currency_printed": "EUR",
                                         "quote": "q", "chunk_id": 0}},
                "quote_check": {"base_salary": "exact"}}

    for cid, pid, base, period in (("a", "full", 4_000_000, "full_year"), ("b", "joined", 4_000_000, "joined_in_year"),
                                   ("c", "normal", 560_000, "full_year")):
        (run / f"{cid}.json").write_text(json.dumps({"company_id": cid, "company_name": f"{cid.upper()} AG", "country": "DE",
                                                    "status": "ok", "fiscal_year": "2025", "period_end": "2025-12-31",
                                                    "lines": [line(pid, base, period)]}), encoding="utf-8")
    out = tmp_path / "CDP_data.xlsx"
    s = ce.build([tmp_path / "run"], None, None, [], fxp, 2025, out, references=[push])
    pay = [r for r in openpyxl.load_workbook(out, read_only=True)["Pay"].iter_rows(min_row=2, values_only=True) if r[0]]
    assert sorted(r[8] for r in pay) == [560000, 4000000]           # the full-year 4m line is held
    held = openpyxl.load_workbook(out.with_name("CDP_data_held.xlsx"), read_only=True)["Held pay lines"]
    reasons = [r[0] for r in held.iter_rows(min_row=2, values_only=True)]
    assert any(x.startswith("base salary: CDP range: far above (extreme) vs DE") for x in reasons)
    vals = openpyxl.load_workbook(s["values_file"], read_only=True)["All values"]
    rows = list(vals.iter_rows(values_only=True))
    h = rows[0]
    flags = {r[h.index("Name of person")]: (r[h.index("Range band")], r[h.index("Review flags")]) for r in rows[1:]}
    assert flags["normal"][0] == "within quartiles"
    assert flags["joined"][0] == "far above (extreme)" and "outside the CDP range" in flags["joined"][1]
