"""extractor/pay_values.py: every pay value of the pay_roles runs, checked (value checks,
outliers, review flags), and what of it stays out of the CDP workbook."""
import json

import openpyxl
import pytest

from extractor import pay_values as pv


def cell(value, printed=None, unit="units", cur="EUR", **kw):
    return {"value": value, "printed": printed if printed is not None else f"{value:,}", "unit": unit,
            "unit_printed": "", "currency_printed": cur, "quote": "q", "chunk_id": 0, **kw}


def item(pid, title="CEO", rd="ceo", rc="ceo", **cells):
    return {"pay_line_id": pid, "mapping": {"role_detail": rd, "role_code": rc, "mapping_source": "auto"},
            "line": {"printed_title": title, "person_name": f"P {pid}", "role_disclosure": "individual", **cells},
            "quote_check": {f: "exact" for f in cells}}


def doc(cid, lines, cc="DE", fy="2025"):
    return {"company_id": cid, "company_name": cid.upper(), "country": cc, "status": "ok", "fiscal_year": fy,
            "period_end": "2025-12-31", "chunk_pages": {"0": [7]}, "lines": lines}


@pytest.mark.parametrize("s,v", [("1,250", 1250), ("1.250", 1250), ("1 250,5", 1250.5), ("1'250", 1250),
                                 ("(12)", 12), ("-3", -3), ("€ 900k", 900), ("n/a", None)])
def test_printed_number(s, v):
    assert pv.printed_number(s) == v


def checked(lines_by_company):
    docs = {cid: doc(cid, lines) for cid, lines in lines_by_company.items()}
    d, stats, zeros = pv.check(docs, 2025)
    return d.set_index(["pay_line_id", "Field"])


def test_value_checks():
    d = checked({"acme": [
        item("scaled", base_salary=cell(900000, "900", unit="thousands")),           # AI kept x1000, unit thousands
        item("sum", base_salary=cell(1500, "1,000")),
        item("tiny", base_salary=cell(5000)),                                          # executive base under 10,000
        item("big", base_salary=cell(9_000_000)),                                      # over the 6m executive limit
        item("ok", base_salary=cell(800_000), total=cell(700_000), sti_paid=cell(-10)),
        item("pct", sti_target=cell(150, "150%", form="pct_of_base")),                 # a percent: no scale check
    ]})
    vc = d["Value check"]
    assert vc[("scaled", "Base salary / board fee")] == "value is printed x1000+ (pre-scaled)"
    assert vc[("sum", "Base salary / board fee")] == "value differs from printed (sum or other)"
    assert vc[("tiny", "Base salary / board fee")] == "executive base under 10,000"
    assert vc[("big", "Base salary / board fee")] == "individual over size limit"
    assert vc[("ok", "Total remuneration")] == "total below one of its parts"
    assert vc[("ok", "STI paid")] == "negative"
    assert vc[("ok", "Base salary / board fee")] == "" and vc[("pct", "STI target")] == ""
    assert pd_isna(d.loc[("pct", "STI target"), "Value in full units"])


def pd_isna(v):
    return v is None or v != v


def test_outliers_within_field_role_currency():
    lines = {f"c{i}": [item(f"p{i}", base_salary=cell(500_000 + i * 10_000))] for i in range(12)}
    lines["c99"] = [item("p99", base_salary=cell(50_000_000, "50,000,000"))]    # 100x the others
    d = checked(lines)
    assert d.loc[("p99", "Base salary / board fee"), "Outlier"].startswith("extreme (high")
    assert (d["Outlier"].drop(("p99", "Base salary / board fee")) == "").all()


def test_small_groups_are_not_tested():
    d = checked({f"c{i}": [item(f"p{i}", base_salary=cell(v))] for i, v in enumerate([1e5, 2e5, 3e5, 9e7])})
    assert (d["Outlier"] == "").all()


def test_review_flags():
    d = checked({"acme": [item("a", base_salary=cell(100_000, cur="SEK"), sti_paid=cell(900_000, cur="SEK"),
                               pension=cell(250_000, cur="SEK"), sti_max=cell(800, "800%", form="pct_of_base"))]})
    assert d.loc[("a", "STI paid"), "Review flags"] == "STI paid over 8x base; currency unusual for the country"
    assert "benefits or pension over 2x base" in d.loc[("a", "Pension"), "Review flags"]
    assert "target or maximum over 500%" in d.loc[("a", "STI max"), "Review flags"]


def test_blocking_names_the_reason():
    d, _, _ = pv.check({"acme": doc("acme", [item("s", base_salary=cell(900000, "900", unit="thousands"))])}, 2025)
    assert pv.blocking(d) == {("s", "base_salary"): "value check: value is printed x1000+ (pre-scaled)"}


def test_workbook_and_cli(tmp_path):
    run = tmp_path / "run" / "companies"
    run.mkdir(parents=True)
    (run / "acme.json").write_text(json.dumps(doc("acme", [item("a", base_salary=cell(800_000)),
                                                            item("b", base_salary=cell(5000))])), encoding="utf-8")
    (run / "gone.error.json").write_text("{}", encoding="utf-8")
    out = tmp_path / "pay_values.xlsx"
    assert pv.main(["--pay-run", str(tmp_path / "run"), "--out", str(out)]) == 0
    wb = openpyxl.load_workbook(out, read_only=True)
    assert wb.sheetnames == ["Summary", "All values", "Value checks", "Outliers", "Outside CDP range", "Review first",
                             "Statistics", "Zero values", "Notes"]
    rows = list(wb["Value checks"].iter_rows(values_only=True))
    head = rows[0]
    assert len(rows) == 2 and rows[1][head.index("Value check")] == "executive base under 10,000"


def test_cli_needs_a_run(tmp_path):
    with pytest.raises(SystemExit):
        pv.main(["--pay-run", str(tmp_path / "nothing")])
