"""extractor.company_targets: which CDP columns a company misses, and which values count as had."""
from extractor import company_targets as ct


def test_missing_columns_expands_whole_rows_and_aliases():
    cols, said = ct.missing_columns({"missing company fields": "business_id, ticker",
                                     "missing financials": "whole Financials row",
                                     "missing ownership": "controlling_owner is unknown"})
    assert cols[:2] == ["business_id", "ticker"]
    assert {"revenue_m", "total_assets_m", "employees", "fiscal_year", "currency"} <= set(cols)
    assert {"controlling_owner", "owner_name", "voting_pct"} <= set(cols)
    assert "whole Financials row" in said


def test_a_value_counts_only_when_collected_and_for_fy2025():
    assert ct.has_value({"value": "120", "note": ""})
    assert not ct.has_value({"value": "", "note": "not found in: GLEIF"})
    assert not ct.has_value({"value": "x", "note": "not collected: this run asked only for pay"})
    assert ct.fy_ok({"data_point": "revenue", "period_end": "2025-12-31"})
    assert not ct.fy_ok({"data_point": "revenue", "period_end": "2024-12-31"})
    assert ct.fy_ok({"data_point": "ticker", "period_end": "2020-01-01"})          # not financial
    assert not ct.fy_ok({"data_point": "fiscal_year", "value": "2024", "period_end": ""})


def test_every_cdp_column_maps_to_known_data_points():
    from extractor import fields
    for col, points in ct.CDP_TO_FIELDS.items():
        assert points and all(p in fields.COMPANY_POINTS for p in points), col
def test_missing_markdown_reviews_annual_report_without_md(monkeypatch):
    from types import SimpleNamespace
    from extractor import company_targets, report_library

    report = SimpleNamespace(file_name="annual.pdf")
    monkeypatch.setattr(report_library, "local_reports",
                        lambda *args: ({"Annual": report}, "exact"))
    index = SimpleNamespace(markdown=lambda got: None)
    target = {"company_id": "123", "company_name": "Example NV", "country": "NL", "lei": ""}

    assert company_targets.missing_markdown_reviews([target], index) == [{
        "company_id": "123", "name": "Example NV", "country": "NL", "mode": "company",
        "reason": "no .md for annual.pdf", "report_file": "annual.pdf",
    }]
