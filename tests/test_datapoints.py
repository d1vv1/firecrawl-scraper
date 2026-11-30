"""Data-point rows: where values come from, which value wins, and the CSV format."""

from pathlib import Path
from types import SimpleNamespace

from extractor import datapoints as dp
from extractor.apis import Found
from extractor.batch import Company
from extractor.schemas import DataPointFacts
from extractor.scraper import Page
from extractor.sections import Chunk

ROOT = Path(__file__).resolve().parent.parent


def _origin(kind="pdf"):
    pages = [Page(1, "Contents"), Page(7, "Net sales|3|2,326.2|1,827.3"),
             Page(8, "The CEO's pension is defined contribution, 25 percent of base salary.")]
    chunks = {0: Chunk(0, "Net sales|3|2,326.2|1,827.3\nThe CEO's pension is defined contribution, "
                          "25 percent of base salary.", [7, 8])}
    return dp.Origin(kind, "https://x.com/ar.pdf", "Annual report (PDF)", "PARSE",
                     "2026-10-19T00:00:00+00:00", pages, chunks)


def test_columns_match_the_requested_format():
    assert dp.COLUMNS == ["company_id", "company_name", "segment", "tier", "country", "lei", "grain",
                          "role_row", "data_point", "value", "unit", "period_end", "source",
                          "endpoint", "method", "retrieved_at", "confidence", "note", "scraper_version"]


def test_local_only_keeps_api_route_and_skips_firecrawl_without_a_report(tmp_path, monkeypatch):
    monkeypatch.setattr(dp.report_library, "default_root", lambda: "fake-reports")
    monkeypatch.setattr(dp.report_library, "ReportRetriever", lambda root: object())
    monkeypatch.setattr(dp.report_library, "local_reports", lambda *a: ({}, ""))
    monkeypatch.setattr(dp, "identify_lei", lambda *a, **k: {"record": None})
    monkeypatch.setattr(dp, "from_apis", lambda *a: ([], [], []))
    monkeypatch.setattr(dp, "DP_DIR", tmp_path)
    monkeypatch.setattr(dp, "FirecrawlClient",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("web client created")))
    c = Company("local-only", "No Report AB", "SE")
    t = dp.Target(c, fields=frozenset({"revenue"}))
    meter = {}
    dp.collect(t, docs=True, meter=meter, use_apis=True, local_only=True)
    assert meter["review"] == {"reason": "no annual report", "report_file": ""}


def test_local_annual_review_accepts_exact_supplied_pdf_with_markdown(tmp_path):
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    t = dp.Target(Company("exact-report", "Example SA", "LI"),
                  annual_report_url=pdf.as_uri())
    report = SimpleNamespace(path=str(pdf), report_type="Annual", format="pdf")

    class Library:
        reports = [report]

        def markdown(self, selected):
            assert selected is report
            return object()

    assert dp.selected_local_annual(t, Library()) is report
    assert dp.local_annual_review(t, Library()) is None


def test_pdf_value_gets_the_page_of_its_quote():
    endpoint, conf, note, _ = _origin().where("pension is defined contribution, 25 percent", 0)
    assert endpoint == "https://x.com/ar.pdf#page=8"
    assert conf == "B"
    assert note.startswith("PDF page 8:")


def test_quote_with_wrong_chunk_id_is_still_found():
    loc = dp.locate("Net sales|3|2,326.2", 99, _origin().chunks, _origin().pages)
    assert loc == dp.Located(7, True)


def test_quote_not_in_the_source_is_confidence_c():
    endpoint, conf, note, _ = _origin().where("Revenue rose to 9,999", 0)
    assert conf == "C" and "not found verbatim" in note


def test_html_report_links_to_the_quote_text():
    endpoint, conf, _, _ = _origin("xhtml").where("pension is defined contribution, 25 percent", 0)
    assert endpoint.startswith("https://x.com/ar.pdf#:~:text=pension%20is%20defined")
    # table rows never match a rendered page: no fragment
    assert dp.text_fragment("https://x.com/a", "Net sales|3|2,326.2") == "https://x.com/a"


def test_exact_source_beats_ai_and_differences_are_noted():
    vals = [Found("headcount", 470, source="Annual report (PDF)", method="PARSE", confidence="B"),
            Found("headcount", 512, source="Brønnøysund", method="API", confidence="A"),
            Found("isin", "SE0015657788", method="SCRAPE", confidence="C")]
    chosen = dp.best(vals)
    assert chosen["headcount"].value == 512
    assert "other source says 470" in chosen["headcount"].note
    assert chosen["isin"].method == "SCRAPE"


def test_every_data_point_gets_a_row_with_a_reason():
    c = Company("x-1", "X AB", "SE", "nordic_uk_unlisted")
    chosen = {"listing_status": Found("listing_status", "unlisted", method="PARSE", confidence="B")}
    rows = dp.finish(dp.Target(c), chosen, ["Annual report (PDF)"], None)
    assert [r.data_point for r in rows] == dp.NAMES
    by = {r.data_point: r for r in rows}
    assert by["market_cap_band"].note.startswith("not applicable")       # unlisted
    assert by["ticker"].note.startswith("not applicable")
    assert by["cik"].note.startswith("not applicable")
    assert by["revenue"].note == "not found in: Annual report (PDF)"
    assert by["lei"].note.startswith("not found: only an official API")    # no API ran
    assert by["sector_code"].note.startswith("not found: no business description")


def test_an_isin_makes_the_company_listed():
    c = Company("x-1", "X AB", "SE")
    chosen = {"isin": Found("isin", "SE0015657788", method="PARSE", confidence="B", note="p. 34")}
    rows = {r.data_point: r for r in dp.finish(dp.Target(c), chosen, [], None)}
    assert rows["isin"].confidence == "B"
    assert rows["listing_status"].value == "listed"       # has an ISIN of its own shares


def _facts(**over) -> DataPointFacts:
    none_t = {"value": None, "quote": None, "chunk_id": None}
    none_n = {"value": None, "unit": None, "currency": None, "period_end": None, "quote": None,
              "chunk_id": None}
    none_h = {"name": None, "holder_type": None, "stake_pct": None, "quote": None, "chunk_id": None}
    none_b = {"items": [], "unit": None, "currency": None, "basis": None, "quote": None,
              "chunk_id": None}
    d = {k: none_n for k in ("revenue", "total_assets", "fte", "headcount", "shares_outstanding",
                             "treasury_shares")}
    d |= {k: none_t for k in ("legal_name", "business_id", "country_code", "other_names",
                              "ultimate_parent", "head_office_city", "website", "ticker", "isin",
                              "exchange", "exchange_segment", "listing_date", "is_listed",
                              "sub_sector", "fiscal_year_end", "reporting_currency",
                              "accounting_basis", "pension_type", "benefits",
                              "shareholding_requirement")}
    d |= {"controlling_owner": none_h, "major_shareholders": [], "revenue_by_country": none_b,
          "staff_by_country": none_b, "revenue_by_segment": none_b, "staff_by_segment": none_b,
          "ebitda": {"value": None, "unit": None, "currency": None, "measure": None,
                     "company_defined": None, "label_in_report": None, "quote": None,
                     "chunk_id": None},
          "share_price": {"value": None, "currency": None, "date": None, "quote": None,
                          "chunk_id": None}}
    return DataPointFacts.model_validate(d | over)


def test_owner_facts_map_to_golden_categories():
    owner = {"name": "EQT X", "holder_type": "private_equity", "stake_pct": 62.0,
             "quote": "Net sales|3|2,326.2", "chunk_id": 0}
    found = {f.data_point: f for f in dp.from_facts(_facts(controlling_owner=owner), _origin())}
    assert found["controlling_owner"].value == "private_equity"
    assert found["ownership_type"].value == "pe_backed"
    assert found["pe_stake_5pct"].value == "yes"
    assert found["controlling_owner_name"].value == "EQT X"


def test_partial_holder_list_does_not_prove_absent_control_or_pe():
    q = {"quote": "Shareholders A 17%; B 8%", "chunk_id": 0}
    holders = [{"name": "A", "holder_type": "other_company", "stake_pct": 17, **q},
               {"name": "B", "holder_type": "other_company", "stake_pct": 8, **q}]
    found = {f.data_point: f for f in dp.from_facts(
        _facts(major_shareholders=holders), _origin())}
    assert "largest_holders" in found
    assert "pe_stake_5pct" not in found


def test_minority_corporate_stake_does_not_prove_subsidiary():
    owner = {"name": "Holding SA", "holder_type": "other_company", "stake_pct": 29.82,
             "quote": "Holding SA owns 29.82% of shares", "chunk_id": 0}
    found = {f.data_point: f for f in dp.from_facts(
        _facts(controlling_owner=owner), _origin())}
    assert found["controlling_owner_name"].value == "Holding SA"
    assert "ownership_type" not in found


def test_a_breakdown_with_another_scope_is_held():
    revenue = {"data_point": "revenue", "value": "836400000", "unit": "SEK"}
    segment = {"data_point": "revenue_by_segment", "value": "A: 1000; B: 1823.2",
               "unit": "SEK millions", "method": "PARSE", "confidence": "B",
               "retrieved_at": "2026-11-30", "note": "segment reporting"}
    dp.hold_unreconciled_breakdowns({"revenue": revenue, "revenue_by_segment": segment})
    assert segment["value"] == "" and "does not reconcile" in segment["note"]


def test_facts_without_a_quote_are_dropped():
    fact = {"value": "Stockholm", "quote": None, "chunk_id": None}
    assert dp.from_facts(_facts(head_office_city=fact), _origin()) == []


def test_money_from_the_report_is_in_full_units():
    rev = {"value": 2326.2, "unit": "millions", "currency": "SEK", "period_end": "2024-12-31",
           "quote": "Net sales|3|2,326.2", "chunk_id": 0}
    f = dp.from_facts(_facts(revenue=rev), _origin())[0]
    assert (f.value, f.unit, f.endpoint) == (2326200000.0, "SEK", "https://x.com/ar.pdf#page=7")
    assert dp.fmt_number(f.value) == "2326200000"


def test_identity_facts_come_from_documents():
    q = {"quote": "The CEO's pension is defined contribution", "chunk_id": 0}
    found = {f.data_point: f for f in dp.from_facts(_facts(
        business_id={"value": "556720-8851", **q}, country_code={"value": "se", **q},
        ultimate_parent={"value": "Parent Oy", **q}), _origin())}
    assert found["business_id"].value == "556720-8851"
    assert found["country_code"].value == "SE"
    assert found["ultimate_parent"].value == "Parent Oy"


def _doc(url, kind, text, label="remuneration", year=2025):
    from extractor.documents import DOC_TYPES, Document
    return Document(url, DOC_TYPES[label], kind, [Page(1, "Intro"), Page(4, text)], year,
                    "2026-10-20T00:00:00+00:00")


def test_bundle_places_each_value_in_its_own_document():
    rem = dp.doc_origin(_doc("https://x.com/rem-2025.pdf", "pdf",
                             "The CEO's pension is defined contribution, 30 percent of salary."), 0)
    share = dp.doc_origin(_doc("https://x.com/the-share", "web",
                               "The ISIN code of the share is SE0015657788.", "share", None),
                          len(rem.chunks))
    pension = {"value": "defined contribution, 30%",
               "quote": "pension is defined contribution, 30 percent", "chunk_id": 0}
    isin = {"value": "SE0015657788", "quote": "ISIN code of the share is SE0015657788",
            "chunk_id": 0}                                      # wrong chunk id
    found = {f.data_point: f for f in dp.from_facts(_facts(pension_type=pension, isin=isin),
                                                     dp.Bundle([rem, share]))}
    p, i = found["pension_type"], found["isin"]
    assert (p.endpoint, p.source, p.method, p.confidence) == (
        "https://x.com/rem-2025.pdf#page=4", "Remuneration report (PDF)", "PARSE", "B")
    assert "document dated 2025" in p.note
    assert i.endpoint.startswith("https://x.com/the-share#:~:text=")
    assert (i.source, i.method, i.confidence) == ("Share information (web page)", "SCRAPE", "B")


def test_gap_list_skips_listed_only_points_for_unlisted_companies():
    chosen = {"listing_status": Found("listing_status", "unlisted", method="PARSE", confidence="B")}
    gaps = dp.gap_list(chosen)
    assert "pension_type" not in gaps and "isin" not in gaps
    assert "fte" in gaps and "business_id" in gaps
    assert "lei" not in gaps and "market_cap_band" not in gaps
    assert dp.wanted_fields(["controlling_owner_name", "ownership_type", "listing_status"]) == [
        "controlling_owner", "is_listed"]


def test_golden_sample_reads_one_target_per_company():
    targets = dp.read_targets(ROOT / "data" / "golden_test_sample_5_per_segment_country_all.csv")
    ids = [t.company.company_id for t in targets]
    assert len(ids) == len(set(ids)) == 196
    none_country = [t for t in targets if t.company.segment == "other_unlisted_or_unknown"
                    and t.company.country is None]
    assert none_country                                   # "(none)" means unknown


def test_build_value_uses_the_golden_unit():
    golden = {"unit": "millions", "currency": "SEK"}
    assert dp.build_value(golden, {"value": "2326200000", "unit": "SEK"}) == "2326.2"
    assert dp.build_value({"unit": ""}, {"value": "listed", "unit": ""}) == "listed"


def test_golden_filled_skips_excel_input(tmp_path):
    src = tmp_path / "companies.xlsx"
    src.write_bytes(b"\xa5not csv")
    assert dp.write_golden_filled(src, [], tmp_path / "filled.csv") is None


def test_protocol_company_fields_from_the_report():
    q = {"quote": "Net sales|3|2,326.2", "chunk_id": 0}
    found = {f.data_point: f for f in dp.from_facts(_facts(
        ebitda={"value": 412.5, "unit": "millions", "currency": "SEK", "measure": "adjusted_ebitda",
                "company_defined": True, "label_in_report": "Adjusted EBITDA", **q},
        share_price={"value": 54.2, "currency": "SEK", "date": "2025-12-30", **q},
        website={"value": "https://www.Acme.se/investors", "quote": "see www.acme.se/investors",
                 "chunk_id": 0},
        major_shareholders=[{"name": "EQT X", "holder_type": "private_equity", "stake_pct": 30.0, **q},
                            {"name": "Fund Y", "holder_type": "institutional_investor",
                             "stake_pct": 4.0, **q}],
        revenue_by_segment={"items": [{"segment": "Cloud", "value": 100.0},
                                      {"segment": "Devices", "value": 50.0}],
                            "unit": "millions", "currency": "SEK", "basis": "external revenue", **q}),
        _origin())}
    assert found["ebitda"].value == 412_500_000 and "company-defined" in found["ebitda"].note
    assert (found["share_price"].value, found["share_price"].unit) == (54.2, "SEK")
    assert found["website"].value == "acme.se"
    assert found["largest_holders"].value == "EQT X 30%; Fund Y 4%"
    assert found["pe_stake_5pct"].value == "yes"
    assert found["revenue_by_segment"].value == "Cloud: 100; Devices: 50"


def test_market_cap_band_in_eur_at_the_ecb_rate(monkeypatch):
    shares = Found("shares_outstanding", 100_000_000, unit="shares", source="AR", confidence="B")
    eur = Found("share_price", 12.0, unit="EUR", source="AR", confidence="B")
    band, why = dp.market_cap_band({"shares_outstanding": shares, "share_price": eur})
    assert band.value == "large" and band.method == "DERIVED" and why == ""
    rates = {("SEK", "2025-12-31"): (11.0, "2025-12-30")}
    monkeypatch.setattr(dp.fx, "eur_rate", lambda cur, date: rates.get((cur, date)))
    sek = Found("share_price", 12.0, unit="SEK", period_end="2025-12-31", source="AR", confidence="B")
    band, why = dp.market_cap_band({"shares_outstanding": shares, "share_price": sek})
    assert band.value == "small"                     # SEK 1.2bn / 11 = EUR 109m, under 150m
    assert "11 SEK per EUR (ECB euro reference rates, 2025-12-30)" in band.note
    band, why = dp.market_cap_band({"shares_outstanding": shares,
                                    "share_price": Found("share_price", 12.0, unit="XXX")})
    assert band is None and "no ECB euro rate for XXX" in why
    assert dp.market_cap_band({})[1] == "not derived: no shares outstanding and share price"


def test_refresh_dates_standing_facts_and_derives_a_missing_band(monkeypatch):
    monkeypatch.setattr(dp.fx, "eur_rate", lambda cur, date: (10.0, date))
    row = lambda dp_, value="", **kw: {"grain": "company", "role_row": "", "data_point": dp_,  # noqa: E731
                                        "value": value, "unit": "", "period_end": "", "source": "",
                                        "endpoint": "", "method": "PARSE", "retrieved_at": "",
                                        "confidence": "B", "note": "", **kw}
    rows = [row("fiscal_year_end", "2025-12-31", period_end="2025-12-31"),
            row("shares_outstanding", "100000000", unit="shares", period_end="2025-12-31"),
            row("share_price", "120", unit="SEK", period_end="2025-12-31"),
            row("market_cap_band", note="not derived: market cap 12,000,000,000 SEK; the EUR band needs "
                                        "the year-end exchange rate (API step)"),
            row("pension_type", "defined contribution"),
            row("ultimate_parent", "Parent AB", source="Annual report (PDF)"),
            row("largest_holders", "Fund: 10", source="Share information (web page)",
                retrieved_at="2026-10-23T08:00:00+00:00"),
            row("lei", note="not applicable: x"),
            {**row("base_salary", "1000", period_end="2025-12-31"), "grain": "role", "role_row": "CEO"}]
    by = {r["data_point"]: r for r in dp.refresh(rows)}
    assert by["market_cap_band"]["value"] == "large" and by["market_cap_band"]["method"] == "DERIVED"
    assert by["pension_type"]["period_end"] == "2025-12-31" and "the pay year's" in by["pension_type"]["note"]
    assert by["ultimate_parent"]["period_end"] == "2025-12-31"
    assert by["largest_holders"]["period_end"] == "2026-10-23"
    assert by["lei"]["period_end"] == ""                                   # empty: untouched
    again = dp.refresh([dict(r) for r in rows])
    assert [r["note"] for r in again] == [r["note"] for r in rows]           # idempotent


def _amount(v=None, unit="thousands", cur="EUR", quote=None, includes=None):
    return {"value": v, "unit": unit if v is not None else None, "currency": cur if v is not None else None,
            "includes": includes, "quote": quote, "chunk_id": 0 if quote else None}


def _role(title, executive=True, aggregate=False, name=None, **pay):
    none_p = {"value": None, "quote": None, "chunk_id": None}
    d = {"role_title": title, "person_name": name, "executive": executive, "is_aggregate": aggregate,
         "quote": "Net sales|3|2,326.2", "chunk_id": 0,
         "aggregate_headcount": {"value": None, "excludes": None, "quote": None, "chunk_id": None},
         }
    d |= {k: _amount() for k in ("base_salary", "sti_paid", "sti_deferred", "benefits", "pension",
                                 "pension_allowance", "total")}
    d |= {k: _amount() | {"form": None} for k in ("lti_vested", "lti_granted")}
    d |= {k: none_p | {"form": None, "currency": None, "unit": None}
          for k in ("sti_target", "sti_max", "lti_target", "lti_max")}
    return d | pay


def _pay(roles):
    from extractor.schemas import RemunerationFacts
    none_t = {"value": None, "quote": None, "chunk_id": None}
    return RemunerationFacts.model_validate({"fiscal_year": "2025", "roles": roles,
                                             "pension_type": none_t, "benefits": none_t,
                                             "shareholding_requirement": none_t})


def test_role_rows_for_executives_and_one_row_for_the_board():
    from extractor import pay
    q = "Net sales|3|2,326.2"
    facts = _pay([
        _role("CEO", base_salary=_amount(1000, quote=q), sti_paid=_amount(400, quote=q),
              lti_vested=_amount(300, quote=q) | {"form": "shares"},
              lti_granted=_amount(450, quote=q) | {"form": "shares"},
              benefits=_amount(50, quote=q), pension=_amount(200, quote=q, includes="social security"),
              total=_amount(2000, quote=q),
              sti_target={"value": 50.0, "form": "pct_of_max", "currency": None, "unit": None,
                          "quote": q, "chunk_id": 0},
              sti_max={"value": 120.0, "form": "pct_of_base", "currency": None, "unit": None,
                       "quote": q, "chunk_id": 0}),
        _role("Board of directors (non-executive)", executive=False, aggregate=True)])
    rows = pay.role_found(facts, _origin(), period_end="2025-12-31")
    ceo = {f.data_point: f for f in rows if f.role_row == "CEO"}
    assert [f.data_point for f in rows if f.role_row == "CEO"] == pay.ROLE_POINTS
    assert ceo["base_salary"].value == 1_000_000 and ceo["base_salary"].unit == "EUR"
    assert ceo["base_salary"].endpoint == "https://x.com/ar.pdf#page=7"
    assert ceo["pay_currency"].value == "EUR" and "thousands" in ceo["pay_currency"].note
    assert ceo["lti_vested"].value == 300_000 and "form: shares" in ceo["lti_vested"].note
    assert ceo["lti_granted"].value == 450_000
    assert (ceo["sti_target"].value, ceo["sti_target"].unit, ceo["sti_target"].method) == (
        60.0, "% of base salary", "DERIVED")                  # 50% of a 120% maximum
    assert ceo["sti_max"].unit == "% of base salary"
    assert "includes social security" in ceo["pension_contribution"].note
    assert ceo["aggregate_headcount"].note == "not applicable: one person"
    assert ceo["lti_target"].value is None
    assert all(f.grain == "role" for f in rows)
    # 1000 + 400 + 300 + 50 + 200 = 1950 vs 2000 stated: -2.5%, over the 2% tolerance
    assert "-2.5% against the stated total" in ceo["total_remuneration"].note
    board = [f for f in rows if f.role_row.startswith("Board")]
    assert [(f.data_point, f.value) for f in board] == [("role_disclosure", "aggregate")]


def test_duplicate_titles_get_the_name_and_policy_fills_targets():
    from extractor import pay
    q = "Net sales|3|2,326.2"
    roles = _pay([_role("Member of the Management Board", name="A. Meier"),
                  _role("Member of the Management Board", name="B. Weber")])
    assert pay.role_names(roles.roles) == ["Member of the Management Board (A. Meier)",
                                           "Member of the Management Board (B. Weber)"]
    policy = _pay([_role("Management Board", sti_max={"value": 150.0, "form": "pct_of_base",
                                                      "currency": None, "unit": None,
                                                      "quote": q, "chunk_id": 0})])
    rows = pay.role_found(roles, _origin(), policy, _origin())
    got = [f for f in rows if f.data_point == "sti_max" and f.value == 150.0]
    assert len(got) == 2 and "from the remuneration policy" in got[0].note


def test_board_members_become_one_row_and_pages_without_figures_are_rejected():
    from extractor import pay
    facts = _pay([_role("Supervisory Board", executive=False, name="A"),
                  _role("Supervisory Board", executive=False, name="B"),
                  _role("CEO")])
    roles = pay.merge_board(facts.roles)
    assert [r.role_title for r in roles] == ["Board (non-executive)", "CEO"]
    assert roles[0].is_aggregate is False                     # disclosed one by one
    assert not pay.has_pay(facts)                             # the CEO has no figures
    q = "Net sales|3|2,326.2"
    assert pay.has_pay(_pay([_role("CEO", total=_amount(900, quote=q))]))


def test_a_report_pdf_beats_a_page_about_it():
    from extractor.documents import DOC_TYPES, Candidate, _rank
    rem = DOC_TYPES["remuneration"]
    page = Candidate("https://acme.com/governance/remuneration", rem, 2, None, False, 0)
    pdf = Candidate("https://acme.com/files/annual-report-2025-remuneration-report.pdf", rem, 2,
                    2025, True, 0)
    assert _rank(pdf, 2025) > _rank(page, 2025)


def test_old_or_undated_figures_from_fallback_documents_are_graded_c():
    f = Found("ebitda", 16e6, confidence="B", note='web page: "EBIT of CHF 16.0 million"')
    dp.year_check(f, 2025)
    assert f.confidence == "C" and "undated" in f.note
    g = Found("ebitda", 6.8e6, confidence="B", note="PDF page 3; document dated 2025")
    dp.year_check(g, 2025)
    assert g.confidence == "B"
    assert dp.same_company("Kendrion N.V.", "Kendrion NV") and not dp.same_company("Metall Zug AG", "Komax Holding AG")


def test_run_budget_reserves_the_worst_case_of_running_companies(tmp_path, monkeypatch):
    monkeypatch.setattr(Company, "result_path", property(lambda self: tmp_path / f"{self.company_id}.json"))
    monkeypatch.setattr(Company, "error_path", property(lambda self: tmp_path / f"{self.company_id}.err"))
    opts = {"docs": True, "doc_credits": 10, "pipeline_credits": 6, "retry_failed": False}
    new, cached = dp.Target(Company("n", "New AB", "SE")), dp.Target(Company("c", "Cached AB", "SE"))
    (tmp_path / "c.json").write_text("{}")
    assert dp.worst_case(new, opts) == 16 and dp.worst_case(cached, opts) == 10
    b = dp.Budget(30, spent=5)
    assert b.allows(new, opts, [])                       # 5 + 16 <= 30
    assert not b.allows(new, opts, [cached])             # 5 + 10 + 16 > 30
    assert b.allows(cached, opts, [cached])              # 5 + 10 + 10 <= 30
    assert dp.Budget(None).allows(new, opts, [new] * 9)


def test_a_report_from_another_country_is_graded_c():
    vals = [Found("country_code", "NL", source="Annual report (PDF)", confidence="B"),
            Found("revenue", 1.2e9, source="Annual report (PDF)", method="PARSE", confidence="B"),
            Found("revenue", 7.9e10, source="ESEF filing", method="XBRL", confidence="A")]
    dp.identity_check(vals, "DE", ["Siemens AG"], "Annual report (PDF)")
    assert [v.confidence for v in vals] == ["C", "C", "A"]
    assert "possibly another company's report" in vals[1].note
    ok = [Found("country_code", "DE", source="Annual report (PDF)", confidence="B")]
    dp.identity_check(ok, "DE", ["Siemens AG"], "Annual report (PDF)")
    assert ok[0].confidence == "B"


def test_a_report_by_another_legal_entity_is_graded_c():
    sub = [Found("legal_name", "Siemens Financieringsmaatschappij N.V.", source="AR", confidence="B")]
    dp.identity_check(sub, None, ["Siemens AG", "Siemens Aktiengesellschaft"], "AR")
    assert sub[0].confidence == "C" and "Financieringsmaatschappij" in sub[0].note
    for report, ours in [("Yubico AB (publ)", "Yubico AB"), ("Leonardo S.p.a.", "Leonardo SpA"),
                         ("CTT – Correios de Portugal, S.A.", "CTT - Correios de Portugal SA"),
                         ("Siemens Aktiengesellschaft", "Siemens AG"),
                         ("H & M Hennes & Mauritz AB", "Hennes & Mauritz AB"),
                         ("Komax Holding AG", "Komax Holding AG")]:
        f = [Found("legal_name", report, source="AR", confidence="B")]
        dp.identity_check(f, None, [ours], "AR")
        assert f[0].confidence == "B", report
    trade = [Found("legal_name", "Nokian Renkaat Oyj", source="AR", confidence="B")]
    dp.identity_check(trade, None, ["Nokian Tyres plc", "Nokian Renkaat Oyj"], "AR")   # LEI name
    assert trade[0].confidence == "B"


def test_ifrs_revenue_with_the_broader_line_noted():
    result = {"revenue": {"value": 1128843214, "value_full": 1128843214, "unit": "units",
                          "currency": "EUR", "method": "xbrl_tag",
                          "xbrl_concept": "ifrs-full:RevenueFromContractsWithCustomers"},
              "filing": {"type": "esef", "report_url": "https://f/x.xhtml",
                         "revenue_and_operating_income": 1292435282.0},
              "period_end_date": "2025-12-31", "fiscal_year": "2025"}
    rev = next(f for f in dp.from_result(result, None) if f.data_point == "revenue")
    assert rev.value == 1128843214 and "revenue and operating income 1292435282" in rev.note


def test_api_values_come_first_and_documents_fill_the_rest(monkeypatch):
    from extractor import apis
    gleif = [Found("lei", "529900UID9PCQXLG9479", source="GLEIF", method="API", confidence="A"),
             Found("head_office_city", "Dierikon", source="GLEIF", method="API", confidence="A"),
             Found("_gleif_isins", "CH0010702154", source="GLEIF ISIN map", method="API")]
    monkeypatch.setattr(apis, "gleif_values", lambda lei: gleif)
    monkeypatch.setattr(apis, "registry_values", lambda country, number, name=None: [])
    monkeypatch.setattr(dp.listing, "listing_values", lambda lei, country, isins: [])
    t = dp.Target(Company("komax", "Komax Holding AG", "CH"))
    values, answered, isins = dp.from_apis(t, None, {"lei": "529900UID9PCQXLG9479", "country": "CH"})
    assert answered == ["GLEIF"] and isins == ["CH0010702154"]
    doc = Found("head_office_city", "Luzern", source="Annual report (PDF)", method="PARSE", confidence="B")
    isin = Found("isin", "CH0010702154", source="Annual report (PDF)", method="PARSE", confidence="B")
    chosen = dp.best(values + [doc, isin])
    assert chosen["head_office_city"].value == "Dierikon"
    assert "other source says Luzern" in chosen["head_office_city"].note
    rows = {r.data_point: r for r in dp.finish(t, chosen, answered, None, isins)}
    assert rows["lei"].value == "529900UID9PCQXLG9479"
    assert rows["isin"].confidence == "A" and "GLEIF ISIN map" in rows["isin"].note


def test_aggregate_rows_from_the_annual_report_complete_a_ceo_only_report(monkeypatch):
    from extractor import pay
    q = "Net sales|3|2,326.2"
    report_pay = _pay([_role("CEO", base_salary=_amount(1000, quote=q))])
    ar_pay = _pay([_role("VD och koncernchef", base_salary=_amount(1000, quote=q)),
                   _role("Other members of group management", aggregate=True,
                         base_salary=_amount(9000, quote=q))])
    monkeypatch.setattr(pay, "ask_pay", lambda *a, **k: ar_pay)
    ar = _origin()
    rem = dp.Origin("pdf", "https://x.com/rem.pdf", "Remuneration report (PDF)", "PARSE", "", ar.pages,
                    ar.chunks)
    read = []
    rows = dp._aggregates_from_report("X", report_pay, rem, ar, "k", "2025-12-31", read)
    assert {r.role_row for r in rows} == {"Other members of group management"}   # not the CEO again
    assert read == ["Annual report (PDF)"]


def test_targets_keep_their_stated_form():
    from extractor import pay
    q = "Net sales|3|2,326.2"
    facts = _pay([_role("CEO", base_salary=_amount(1000, quote=q),
                        sti_max={"value": 6.0, "form": "months_of_salary", "currency": None,
                                 "unit": None, "quote": q, "chunk_id": 0},
                        lti_max={"value": 2.0, "form": "amount", "currency": "EUR",
                                 "unit": "millions", "quote": q, "chunk_id": 0})])
    rows = {f.data_point: f for f in pay.role_found(facts, _origin()) if f.role_row == "CEO"}
    assert (rows["sti_max"].value, rows["sti_max"].unit, rows["sti_max"].method) == (
        50.0, "% of base salary", "DERIVED")                     # 6 months = half a year
    assert "stated as 6 months of salary" in rows["sti_max"].note
    assert (rows["lti_max"].value, rows["lti_max"].unit) == (2_000_000, "EUR")


def test_pay_from_an_older_year_is_skipped_and_uk_reads_the_annual_report_first(monkeypatch):
    from extractor import pay
    q = "Net sales|3|2,326.2"
    old = _pay([_role("CEO", total=_amount(8.6, unit="millions", quote=q))])
    old = old.model_copy(update={"fiscal_year": "2024"})
    new = _pay([_role("CEO", base_salary=_amount(1600, quote=q))])
    asked = []

    def fake_ask(name, url, chunks, what, key, pdf=None, page_text=None):
        asked.append(url)
        return old if "roadshow" in url else new
    monkeypatch.setattr(pay, "ask_pay", fake_ask)
    ar = _origin()

    class Lib:
        def __init__(self):
            self.n = 0

        def find(self, key, search=False):
            from extractor.documents import DOC_TYPES, Document
            self.n += 1
            if key == "remuneration" and self.n == 1:
                return Document("https://shell.com/remuneration-roadshow-q1-2025.pdf",
                                DOC_TYPES["remuneration"], "pdf", ar.pages, 2025, "")
            return None
    roles, _, read = dp.from_pay("Shell", "shell", Lib(), ar, "k", "2025-12-31", "SE", 2025)
    assert asked[0].endswith("roadshow-q1-2025.pdf") and asked[-1] == ar.url   # skipped, then AR
    assert any(r.data_point == "base_salary" and r.value == 1_000_000 * 1.6 for r in roles)
    asked.clear()
    dp.from_pay("Shell", "shell", Lib(), ar, "k", "2025-12-31", "GB", 2025)
    assert asked[0] == ar.url                                    # UK: the annual report first


def test_fiscal_years_are_read_by_their_end():
    assert dp.fiscal_end_year("2025") == 2025
    assert dp.fiscal_end_year("2025/26") == 2026
    assert dp.fiscal_end_year("FY 2025-2026") == 2026
    assert dp.fiscal_end_year(None) is None


def test_supplied_report_urls_are_read_from_the_input(tmp_path):
    p = tmp_path / "in.csv"
    p.write_text("company_id,company_name,country,annual_report_url,remuneration_report_url\n"
                 "eq,Equinor ASA,NO,https://cdn.example.com/files/9b3e.pdf?2025-annual-report.pdf,\n",
                 encoding="utf-8")
    t = dp.read_targets(p)[0]
    assert t.annual_report_url.startswith("https://cdn.example.com/") and t.remuneration_report_url is None


def test_an_empty_country_falls_back_to_country_code(tmp_path):
    # data/fy2025_v2_trial.csv had Tallink Grupp with country empty and country_code FI; the run
    # wrote no country, and the splice blanked FI in the combined file.
    p = tmp_path / "in.csv"
    p.write_text("company_id,company_name,country,segment,country_code\n"
                 "tallink,Tallink Grupp,,nordic_listed,FI\n"
                 "equinor,Equinor ASA,NO,nordic_listed,\n"
                 "both,Both Oy,SE,nordic_listed,FI\n"
                 "none,Unknown AB,(none),nordic_listed,\n",
                 encoding="utf-8")
    got = {t.company.company_id: t.company.country for t in dp.read_targets(p)}
    assert got == {"tallink": "FI", "equinor": "NO", "both": "SE", "none": None}


def test_a_supplied_document_is_read_first_and_skips_the_year_check(monkeypatch):
    from extractor import pay
    q = "Net sales|3|2,326.2"
    old_year = _pay([_role("CEO", base_salary=_amount(1142, quote=q))]).model_copy(
        update={"fiscal_year": "2024"})
    asked = []
    monkeypatch.setattr(pay, "ask_pay", lambda name, url, *a: asked.append(url) or old_year)
    ar = _origin()
    from extractor.documents import DOC_TYPES, Document
    monkeypatch.setattr(dp, "supplied_doc", lambda slug, url, label, lib: Document(
        url, DOC_TYPES["remuneration"], "pdf", ar.pages, 2025, ""))
    roles, _, _ = dp.from_pay("Equinor", "eq", None, ar, "k", "", "NO", 2025,
                              (("https://cdn.example.com/x.pdf", "Annual report"),))
    assert asked[0] == "https://cdn.example.com/x.pdf"          # first, and accepted as given
    assert any(r.data_point == "base_salary" and r.value == 1_142_000 for r in roles)


def test_company_data_comes_from_the_pay_documents_when_no_annual_report_was_read(monkeypatch):
    """Brøndby IF: no website found, so no annual report; its remuneration report, given in
    the input, prints the legal name, the financial year and the net revenue."""
    q = "Net sales|3|2,326.2|1,827.3"
    text = {"value": None, "quote": q, "chunk_id": 0}
    year_end = {"value": "2026-06-30", "quote": "the financial year 1 July 2025 - 30 June 2026",
                "chunk_id": 0}
    asked, keys = [], []

    def fake_ask(name, url, chunks, what, key, wanted=None):
        asked.append(wanted)
        keys.append(key)
        return _facts(legal_name=text | {"value": "X A/S"}, fiscal_year_end=year_end,
                      sub_sector=text | {"value": "The season was marked by"},
                      revenue={"value": 2326.2, "unit": "millions", "currency": "DKK",
                               "period_end": None, "quote": q, "chunk_id": 0})
    monkeypatch.setattr(dp, "ask", fake_ask)
    rem = _origin()
    rem.source = "Remuneration report (PDF)"
    gaps = ["legal_name", "sub_sector", "revenue", "fiscal_year_end", "fiscal_year"]
    by = {f.data_point: f for f in dp.from_read_documents("X", "x", [rem, rem], gaps, "DK", ("X",),
                                                          "2025/26", rem)}
    assert len(asked) == 1 and "sub_sector" not in asked[0]     # one call per document
    assert "country_code" in asked[0]                           # asked for the identity check
    assert keys[0].startswith("x_readdocs_")                    # not the fallback's cache
    assert by["legal_name"].value == "X A/S" and by["legal_name"].source == rem.source
    assert by["revenue"].value == 2_326_200_000 and by["revenue"].period_end == "2026-06-30"
    assert by["fiscal_year"].value == "2025/26" and by["fiscal_year"].period_end == "2026-06-30"
    assert "sub_sector" not in by            # no business description in a remuneration report

    # Aurskog Sparebank: "2025" pay; a year end of another year is not used, and the
    # fiscal year is the pay year
    by = {f.data_point: f for f in dp.from_read_documents("X", "x", [rem], gaps, "NO", (), "2025", rem)}
    assert "fiscal_year_end" not in by and by["revenue"].period_end == ""
    assert by["revenue"].confidence == "C"                      # undated against FY2025
    assert by["fiscal_year"].value == "2025" and by["fiscal_year"].confidence == "C"


def test_a_pay_documents_year_end_must_be_the_financial_years():
    def end(date, quote):
        return Found("fiscal_year_end", date, note=f'PDF page 3: "{quote}"')
    assert dp.year_end_fits(end("2025-12-31", "31 December 2025"), "2025")
    assert dp.year_end_fits(end("2026-03-31", "for the financial year ended 31 March 2026"), "2025/26")
    # Siemens: a real 30 September year end, quoted as the fiscal year's
    assert dp.year_end_fits(end("2025-09-30", "fiscal year 2025 (October 1, 2024 to September 30, 2025)"),
                            "2025")
    # Aurskog Sparebank: a bonus measuring period's end, in the pay year
    assert not dp.year_end_fits(end("2025-09-30", "opptjeningsperioden 1.10.2024-30.09.2025"), "2025")
    assert not dp.year_end_fits(end("2025-06-30", "financial year ended 30 June 2025"), "2025/26")
    # Brøndby IF: no "financial year" in the quote, but the pay is for 2025/26
    assert dp.year_end_fits(end("2026-06-30", "perioden 1. juli 2025 til 30. juni 2026"), "2025/26")
    assert not dp.year_end_fits(end("2026-06-30", "perioden 1. juli 2025 til 30. juni 2026"), "2026")
    assert dp.fiscal_year_of("2025-09-30") == "2025" and dp.fiscal_year_of("2026-03-31") == "2025/26"


def test_a_failed_ai_answer_about_a_document_skips_it(monkeypatch):
    import httpx
    import openai

    def too_long(*a, **k):
        raise openai.LengthFinishReasonError(completion=type("C", (), {"usage": None})())
    monkeypatch.setattr(dp, "ask", too_long)
    rem = _origin()
    assert dp.ask_documents("X", "x", [rem], ["revenue"], for_pay=True) == []


def test_another_companys_pay_document_is_flagged(monkeypatch):
    q = "Net sales|3|2,326.2|1,827.3"
    monkeypatch.setattr(dp, "ask", lambda *a, **k: _facts(
        legal_name={"value": "Jinhui Holdings Company Limited", "quote": q, "chunk_id": 0},
        revenue={"value": 2326.2, "unit": "millions", "currency": "USD", "period_end": "2025-12-31",
                 "quote": q, "chunk_id": 0}))
    rem = _origin()
    got = dp.ask_documents("Jinhui Shipping", "x", [rem], ["legal_name", "revenue"], "BM",
                           names=("Jinhui Shipping and Transportation Limited",), for_pay=True,
                           pay_year="2025")
    assert got and all(f.confidence == "C" and dp.OTHER_COMPANY in f.note for f in got)


def test_the_cause_leads_a_gap_note_once():
    t = dp.Target(Company("x-1", "X", "DK"))
    rows = {f.data_point: f for f in dp.finish(t, {}, ["Remuneration report (PDF)"],
                                               "WebsiteNotFoundError: no website")}
    note = rows["revenue"].note
    assert note.startswith("not found: the annual report was not read (WebsiteNotFoundError")
    assert note.count("annual report was not read") == 1 and "not in: Remuneration report" in note


def test_collect_reads_the_pay_documents_only_without_an_annual_report(monkeypatch, tmp_path):
    from extractor import pay
    q = "Net sales|3|2,326.2"
    rem = _origin()
    facts = _pay([_role("CEO", base_salary=_amount(1218, quote=q))])
    monkeypatch.setattr(pay, "ask_pay", lambda *a, **k: facts)
    monkeypatch.setattr(dp, "supplied_doc", lambda *a: type("Doc", (), {"url": rem.url})())
    monkeypatch.setattr(dp, "doc_origin", lambda doc, first: rem)
    monkeypatch.setattr(dp, "identify_lei", lambda *a, **k: {"record": None})
    calls = []
    monkeypatch.setattr(dp, "from_read_documents", lambda name, slug, origins, gaps, *a: calls.append(
        (origins, gaps)) or [Found("legal_name", "X A/S", source=rem.source, method="PARSE",
                                   confidence="B")])
    from extractor import batch
    monkeypatch.setattr(batch, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(dp.sector, "from_description", lambda chosen, name: None)
    c = Company("x-1", "X", "DK")
    t = dp.Target(c, remuneration_report_url="https://x.com/rem.pdf")
    why = "WebsiteNotFoundError: no website"
    by = {f.data_point: f for f in dp.collect(t, docs=False, error=why, use_apis=False)
          if f.grain == "company"}
    assert calls and calls[0][0] == [rem] and {"legal_name", "revenue", "fiscal_year"} <= set(calls[0][1])
    assert by["legal_name"].value == "X A/S"
    # the note of a field still empty leads with the real reason
    assert by["revenue"].note == ("not found: the annual report was not read (WebsiteNotFoundError: "
                                  "no website); not in: Annual report (PDF)")


def _role_rows(*roles):
    """CSV role rows: (role_row, aggregate?, {data point: value})."""
    return [{"grain": "role", "role_row": name, "data_point": k, "value": str(v),
             "unit": "" if k == "role_disclosure" else "EUR"}
            for name, aggregate, pay_ in roles
            for k, v in {"role_disclosure": "aggregate" if aggregate else "individual", **pay_}.items()]


def test_a_total_line_of_listed_roles_is_not_a_role(monkeypatch):
    from extractor import pay
    # Stora Enso: the CEO, the other members (the only record of them), and their sum
    stora = _role_rows(
        ("CEO", False, {"base_salary": 1013000, "pension_contribution": 129000,
                        "total_remuneration": 2388000}),
        ("Other members of the GLT", True, {"base_salary": 4348000, "total_remuneration": 8975000}),
        ("Group Leadership Team", True, {"base_salary": 5361000, "pension_contribution": 1574000,
                                         "total_remuneration": 11363000}))
    assert pay.total_roles(stora) == ["Group Leadership Team"]
    # the total printed first (Nokia), and parts rounded to thousands (within 1%)
    first = _role_rows(("CEOs (combined)", True, {"total_remuneration": 7287}),
                       ("CEO", False, {"total_remuneration": 6346}),
                       ("Former CEO", False, {"total_remuneration": 940}))
    assert pay.total_roles(first) == ["CEOs (combined)"]
    # two fields add up, a third was misread (Aurskog Sparebank's benefits)
    misread = _role_rows(("CEO", False, {"base_salary": 2569, "pension_contribution": 652, "benefits_value": 237}),
                         ("CFO", False, {"base_salary": 1676, "pension_contribution": 265, "benefits_value": 89}),
                         ("Total", True, {"base_salary": 4245, "pension_contribution": 917, "benefits_value": 1277}))
    assert pay.total_roles(misread) == ["Total"]
    # an aggregate that is no sum of its neighbours, one that repeats a single role, and
    # one where only the base salaries add up: all kept
    kept = _role_rows(("CEO", False, {"base_salary": 500, "total_remuneration": 900}),
                      ("CFO", False, {"base_salary": 300, "total_remuneration": 500}),
                      ("Other executives", True, {"base_salary": 800, "total_remuneration": 2100}))
    assert pay.total_roles(kept) == []
    assert pay.total_roles(_role_rows(("CEO", False, {"total_remuneration": 900}),
                                      ("Management", True, {"total_remuneration": 900}))) == []
    # saved rows lose the line on the next write; a second pass changes nothing
    rows = [{**r, "period_end": "", "source": "", "endpoint": "", "method": "PARSE",
             "retrieved_at": "", "confidence": "B", "note": ""} for r in stora]
    left = dp.refresh(rows)
    assert {r["role_row"] for r in left} == {"CEO", "Other members of the GLT"}
    assert dp.refresh([dict(r) for r in left]) == left

    # a new run leaves it out too (Brøndby IF: "Total" = CEO + CFO)
    q = "Net sales|3|2,326.2"
    facts = _pay([_role("CEO", base_salary=_amount(1218, quote=q), total=_amount(1970, quote=q)),
                  _role("CFO", base_salary=_amount(1472, quote=q), total=_amount(2022, quote=q)),
                  _role("Direktionen (Total)", is_aggregate=True, base_salary=_amount(2690, quote=q),
                        total=_amount(3992, quote=q))])
    monkeypatch.setattr(pay, "ask_pay", lambda *a, **k: facts)
    roles, _, _ = dp.from_pay("Brøndby", "bif", None, _origin(), "k", "2026-06-30")
    assert {r.role_row for r in roles} == {"CEO", "CFO"}


def test_pay_rows_are_dated_by_the_pay_document_when_the_report_gives_no_date(monkeypatch):
    from extractor import pay
    q = "Net sales|3|2,326.2"
    facts = _pay([_role("CEO", base_salary=_amount(1218, quote=q))])

    def dated(year, end):
        return facts.model_copy(update={"fiscal_year": year, "period_end": end})
    # no report date (the report route failed, or one PDF read on its own): the pay's own
    assert dp.pay_period_end(dated("2025/26", "2026-06-30"), "") == "2026-06-30"
    assert dp.pay_period_end(dated("2025", "2025-12-31"), "") == "2025-12-31"
    # the report's date when it is for the pay's year; the pay's own when it is not
    assert dp.pay_period_end(dated("2025/26", "2026-06-30"), "2026-03-31") == "2026-03-31"
    assert dp.pay_period_end(dated("2024", "2024-12-31"), "2025-12-31") == "2024-12-31"
    assert dp.pay_period_end(dated(None, None), "2025-12-31") == "2025-12-31"
    # not a date, or a date outside the pay's year: no date rather than a wrong one
    assert dp.pay_period_end(dated("2025", "31 December 2025"), "") == ""
    assert dp.pay_period_end(dated("2025", "2024-12-31"), "") == ""
    assert dp.pay_period_end(dated("2025", None), "") == ""

    monkeypatch.setattr(pay, "ask_pay", lambda *a, **k: dated("2025/26", "2026-06-30"))
    roles, _, _ = dp.from_pay("Brøndby", "bif", None, _origin(), "k", "")
    assert roles and {r.period_end for r in roles if r.value is not None} == {"2026-06-30"}


def test_a_bonus_split_into_cash_and_deferred_is_one_bonus():
    """Big Yellow: "Annual bonus – cash" 29,689 and "Annual bonus – deferred" 300,494."""
    from extractor import pay
    q = "Net sales|3|2,326.2"
    role = _role("Executive Chairman", base_salary=_amount(443125, "units", "GBP", q),
                 sti_paid=_amount(29689, "units", "GBP", q),
                 sti_deferred=_amount(300494, "units", "GBP", q, includes="deferred into shares"),
                 total=_amount(773308, "units", "GBP", q))
    by = {f.data_point: f for f in pay.role_found(_pay([role]), _origin())}
    sti = by["sti_paid"]
    assert sti.value == 330183 and sti.method == "DERIVED" and sti.unit == "GBP"
    assert sti.note.startswith("derived: annual bonus in cash 29,689 + deferred bonus 300,494 "
                               "(deferred into shares); printed 29689 units")
    assert "add up" not in by["total_remuneration"].note        # 443,125 + 330,183
    assert "the deferred part: printed 300494 units" in sti.note     # its own source is kept
    # only a deferred column: it is the bonus
    only = _role("CEO", sti_deferred=_amount(500, "thousands", "GBP", q))
    sti = {f.data_point: f for f in pay.role_found(_pay([only]), _origin())}["sti_paid"]
    assert sti.value == 500_000 and "no cash part given" in sti.note


def _sti(**pay_fields):
    from extractor import pay
    return {f.data_point: f for f in pay.role_found(_pay([_role("CEO", **pay_fields)]), _origin())}


def test_a_deferred_part_already_in_the_bonus_figure_is_not_added_again():
    """"Annual bonus 330,183", "of which deferred 300,494": the total fits without it."""
    q = "Net sales|3|2,326.2"
    by = _sti(base_salary=_amount(443125, "units", "GBP", q),
              sti_paid=_amount(330183, "units", "GBP", q),
              sti_deferred=_amount(300494, "units", "GBP", q),
              total=_amount(773308, "units", "GBP", q))
    sti = by["sti_paid"]
    assert sti.value == 330183 and sti.method != "DERIVED"
    assert "includes the deferred part of 300,494" in sti.note
    assert "add up" not in by["total_remuneration"].note
    # no total to go by, or a total that fits neither reading: added, as the prompt asks
    assert _sti(sti_paid=_amount(330183, "units", "GBP", q),
                sti_deferred=_amount(300494, "units", "GBP", q))["sti_paid"].value == 630677
    by = _sti(base_salary=_amount(443125, "units", "GBP", q),
              sti_paid=_amount(330183, "units", "GBP", q),
              sti_deferred=_amount(300494, "units", "GBP", q),
              total=_amount(2_000_000, "units", "GBP", q))
    assert by["sti_paid"].value == 630677
    assert "the parts found add up to 1,073,802" in by["total_remuneration"].note


def test_the_better_fit_of_the_total_decides_a_small_deferred_part():
    """Base 4,600,000, bonus 300,000 "of which deferred 90,000", total 4,900,000: adding
    the 90,000 is within the 2% tolerance too, but the total fits better without it."""
    q = "Net sales|3|2,326.2"
    by = _sti(base_salary=_amount(4_600_000, "units", "GBP", q),
              sti_paid=_amount(300_000, "units", "GBP", q),
              sti_deferred=_amount(90_000, "units", "GBP", q),
              total=_amount(4_900_000, "units", "GBP", q))
    assert by["sti_paid"].value == 300_000
    # two columns, cash 300,000 and deferred 90,000, in a total of 4,990,000: added
    by = _sti(base_salary=_amount(4_600_000, "units", "GBP", q),
              sti_paid=_amount(300_000, "units", "GBP", q),
              sti_deferred=_amount(90_000, "units", "GBP", q),
              total=_amount(4_990_000, "units", "GBP", q))
    assert by["sti_paid"].value == 390_000


def test_the_summed_bonus_note_holds_one_repairable_source():
    """datapoints.repair_quotes reads one "quote not found" source per note: the cash
    part's. The deferred part's is worded differently."""
    from extractor import datapoints as dp, pay
    sti = _sti(sti_paid=_amount(400, "thousands", "GBP", "Net sales|3|2,326.2"),
               sti_deferred=_amount(100, "thousands", "GBP", "nowhere in the text"))["sti_paid"]
    assert sti.value == 500_000 and "the deferred part: printed 100 thousands" in sti.note
    assert "this quote was not found verbatim" in sti.note
    assert not dp._NOT_FOUND.search(sti.note) and pay.SECOND_SOURCE_UNSURE.search(sti.note)


def test_a_deferred_part_that_is_no_amount_in_the_bonus_currency_is_not_added():
    q = "Net sales|3|2,326.2"
    # "50% of the bonus is deferred": a share of the bonus, not money
    pct = {"value": 50, "unit": None, "currency": None, "includes": None,
           "quote": "50% of the bonus is deferred into shares", "chunk_id": 0}
    sti = _sti(sti_paid=_amount(400, "thousands", "GBP", q), sti_deferred=pct)["sti_paid"]
    assert sti.value == 400_000 and sti.method != "DERIVED"
    # another currency than the cash part
    sti = _sti(sti_paid=_amount(400, "thousands", "GBP", q),
               sti_deferred=_amount(100, "thousands", "USD", q))["sti_paid"]
    assert sti.value == 400_000 and "another currency" in sti.note
    # the same currency written two ways is one currency
    sti = _sti(sti_paid=_amount(400, "thousands", "USD", q),
               sti_deferred=_amount(100, "thousands", "US$", q))["sti_paid"]
    assert sti.value == 500_000
    # a spelling that is no known currency is not "another currency"
    sti = _sti(sti_paid=_amount(400, "thousands", "NOK", q),
               sti_deferred=_amount(100, "thousands", "kr", q))["sti_paid"]
    assert sti.value == 500_000
    # a percentage with a currency is still a percentage
    sti = _sti(sti_paid=_amount(400, "thousands", "GBP", q), sti_deferred=pct | {
        "currency": "GBP", "unit": "units"})["sti_paid"]
    assert sti.value == 400_000
    # no deferred part: 0. And the one bonus figure given in both fields is one bonus
    for same in (_amount(0, "thousands", "GBP", q), _amount(400, "thousands", "GBP", q)):
        sti = _sti(sti_paid=_amount(400, "thousands", "GBP", q), sti_deferred=same)["sti_paid"]
        assert sti.value == 400_000 and sti.method != "DERIVED"
    # a bonus split in two equal columns: the row prints the figure twice
    row = "CEO | 500,000 | 150,000 | 150,000 | 800,000"
    sti = _sti(sti_paid=_amount(150_000, "units", "GBP", row),
               sti_deferred=_amount(150_000, "units", "GBP", row))["sti_paid"]
    assert sti.value == 300_000
    # a deferred share award read as the LTI and as the deferred bonus: it is the LTI
    sti = _sti(sti_paid=_amount(400, "thousands", "GBP", q),
               sti_deferred=_amount(306, "thousands", "GBP", q),
               lti_granted=_amount(306, "thousands", "GBP", q) | {"form": "shares"})["sti_paid"]
    assert sti.value == 400_000
    # amounts in millions with decimals: the note keeps them for DER-03
    sti = _sti(sti_paid=_amount(0.4, "units", "EUR", q),
               sti_deferred=_amount(0.3, "units", "EUR", q))["sti_paid"]
    assert "annual bonus in cash 0.4 + deferred bonus 0.3" in sti.note
    # a number of shares: no currency and no unit
    shares = {"value": 12500, "unit": None, "currency": None, "includes": None,
              "quote": "Deferred bonus shares | 12,500", "chunk_id": 0}
    sti = _sti(sti_paid=_amount(400, "thousands", "GBP", q), sti_deferred=shares)["sti_paid"]
    assert sti.value == 400_000
    # the bonus only as a percentage, the deferred part as an amount: the total's parts
    # are the rows written out (600,000 + 200,000), not the 60
    pct_paid = {"value": 60, "unit": "thousands", "currency": None, "includes": None,
                "quote": "Bonus achieved 60%", "chunk_id": 0}
    by = _sti(base_salary=_amount(600, "thousands", "GBP", q), sti_paid=pct_paid,
              sti_deferred=_amount(200, "thousands", "GBP", q),
              total=_amount(800, "thousands", "GBP", q))
    assert by["sti_paid"].value is None and "stated only as 60%" in by["sti_paid"].note
    # a deferred figure with no quote is in neither the bonus nor the total's parts
    by = _sti(base_salary=_amount(600, "thousands", "GBP", q),
              sti_paid=_amount(400, "thousands", "GBP", q),
              sti_deferred=_amount(100, "thousands", "GBP"),
              total=_amount(1000, "thousands", "GBP", q))
    assert by["sti_paid"].value == 400_000 and "add up" not in by["total_remuneration"].note


def test_the_total_note_counts_the_deferred_bonus_as_part_of_the_sti():
    q = "Net sales|3|2,326.2"
    full = dict(base_salary=_amount(500, quote=q), benefits=_amount(10, quote=q),
                pension=_amount(50, quote=q), pension_allowance=_amount(20, quote=q),
                total=_amount(5000, quote=q))
    # all five parts stated, the bonus in two columns: nothing is missing
    note = _sti(**full, sti_paid=_amount(100, quote=q),
                sti_deferred=_amount(200, quote=q))["total_remuneration"].note
    assert "add up to 880,000" in note and "some parts missing" not in note
    # the bonus only as a deferred column: still all five parts
    note = _sti(**full, sti_deferred=_amount(200, quote=q))["total_remuneration"].note
    assert "add up to 780,000" in note and "some parts missing" not in note
    # the pension missing: said so
    note = _sti(**{**full, "pension": _amount()}, sti_paid=_amount(100, quote=q),
                sti_deferred=_amount(200, quote=q))["total_remuneration"].note
    assert "some parts missing" in note


def test_another_companys_report_is_set_aside_and_the_inputs_report_read(monkeypatch, tmp_path):
    """AXAC-402: Canal+ got the Panama Canal Authority's annual report from a web search.
    Another country and another name: the report is not used, its "unlisted" does not
    switch off the pay step, and the input's annual_report_url is read instead."""
    import json
    from extractor import batch
    monkeypatch.setattr(batch, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(dp, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(dp.sector, "from_description", lambda chosen, name: None)
    monkeypatch.setattr(dp, "load_settings", lambda: None)
    monkeypatch.setattr(dp, "FirecrawlClient", lambda *a, **k: type(
        "FC", (), {"credits": type("C", (), {"total": 0})()})())
    c = Company("canal-s-a", "Canal+ S.A", "FR")
    panama = {"fiscal_year": "2025", "report_url": "https://pancanal.com/Informe-2025Eng.pdf",
              "website": "https://www.pancanal.com", "report_source": "map",
              "website_source": "the report's site (was https://canalplus.com)"}
    c.result_path.write_text(json.dumps(panama), encoding="utf-8")
    (tmp_path / "canal-s-a_discovery.json").write_text("{}", encoding="utf-8")
    own = {"fiscal_year": "2025", "report_url": "https://www.canalplusgroup.com/ar.pdf",
           "report_source": "annual_report_url in the input",
           "debug": {"markdown_file": "canal-s-a_own.md"}}
    why = ("check: the report says the company is in PA, the company list says FR and the "
           "report is by 'Autoridad del Canal de Panamá', not Canal+ S.A: " + dp.OTHER_COMPANY)
    rem = _origin()

    def fake_read(t, result, lei, values, sel=None):
        if result["report_url"] == panama["report_url"]:
            return rem, [Found("listing_status", "unlisted", source=rem.source, note=why),
                         Found("legal_name", "Autoridad del Canal de Panamá", source=rem.source, note=why)]
        return rem, [Found("legal_name", "CANAL+ SA", source=rem.source, method="PARSE", confidence="B")]
    monkeypatch.setattr(dp, "read_report", fake_read)
    used = []
    monkeypatch.setattr(dp, "use_as_report", lambda t, url, site, fc, how: used.append((url, site)) or own)
    monkeypatch.setattr(dp, "identify_lei", lambda *a, **k: {"record": None})
    pay_asked = []
    monkeypatch.setattr(dp, "from_pay", lambda *a, **k: pay_asked.append(1) or ([], [], []))
    t = dp.Target(c, annual_report_url="https://www.canalplusgroup.com/ar.pdf")
    by = {f.data_point: f for f in dp.collect(t, docs=False, use_apis=False) if f.grain == "company"}
    assert used == [("https://www.canalplusgroup.com/ar.pdf", "https://canalplus.com")]
    assert by["legal_name"].value == "CANAL+ SA" and pay_asked          # pay step not switched off
    assert by["listing_status"].value is None
    assert (tmp_path / "canal-s-a.rejected.json").exists()
    assert not (tmp_path / "canal-s-a_discovery.json").exists()        # the next run searches again
    # a name alone (Brøndby IF's own report, a word longer) is no reason to set it aside
    assert dp.other_companys_report([Found("legal_name", "x", source="s", note=
        "check: the report is by 'BRØNDBYERNES I.F. FODBOLD A/S', not Brondbyernes IF: " + dp.OTHER_COMPANY)], "s") is None


def test_company_values_of_the_report_year_get_its_year_end():
    """AXAC-380: a bare year, or a document dated the report's year, takes the year end;
    an undated web page and a register's count stay undated."""
    def row(point, value, period="", note=""):
        return {"grain": "company", "data_point": point, "value": value, "period_end": period, "note": note}
    rows = [row("fiscal_year_end", "2026-03-31"),
            row("headcount", "1816", "2026"),
            row("fte", "35", "2024"),                                     # another year: left
            row("staff_by_segment", "Stores: 396", note="PDF page 3; document dated 2025"),
            row("ebitda", "528", note="PDF page 3; document dated 2023"),   # older: left
            row("headcount", "3500", note="web page; this document is undated"),
            row("legal_name", "X plc", note="document dated 2025")]          # not dated data
    dp.dates_of_the_report_year(rows, "2026-03-31")
    assert [r["period_end"] for r in rows] == ["2026-03-31", "2026-03-31", "2024", "2026-03-31", "", "", ""]
    assert "stated as the year 2026" in rows[1]["note"] and "document dated 2025" in rows[3]["note"]
    again = [dict(r) for r in rows]
    dp.dates_of_the_report_year(again, "2026-03-31")
    assert again == rows                                                  # a second pass changes nothing


def test_other_documents_give_no_operating_profit_for_ebitda_nor_an_approximate_count():
    """AXAC-404: Stora Enso's sustainability report gave "adjusted EBIT of EUR 528 million"
    and "approximately 19,000 employees"."""
    sus = "Sustainability report (PDF)"
    got = [Found("ebitda", 528e6, source=sus, note='operating profit; printed 528 millions (adjusted EBIT)'),
           Found("headcount", 19000, source=sus, confidence="B",
                 note='PDF page 3: "approximately 19,000 employees at the end of 2025"'),
           Found("headcount", 8664, source="Annual report (PDF)", confidence="B",
                 note='PDF page 140: "about 8,664 people"'),
           Found("ebitda", 1144e6, source=sus, note="adjusted ebitda; printed 1144 millions")]
    dp.fallback_guards(got)
    assert [f.value for f in got] == [19000, 8664, 1144e6]
    assert got[0].confidence == "C" and got[0].note.endswith("an approximate figure")
    assert got[1].confidence == "B"                       # the annual report's own: left


def test_a_salary_addition_in_lieu_of_pension_counts_as_pension():
    from extractor import pay
    q = "Net sales|3|2,326.2"
    facts = _pay([_role("EVP Exploration", pension=_amount(30, quote=q),
                        pension_allowance=_amount(93, quote=q))])
    rows = {f.data_point: f for f in pay.role_found(facts, _origin())}
    p = rows["pension_contribution"]
    assert (p.value, p.method) == (123_000, "DERIVED") and "salary addition in lieu" in p.note



def test_report_pass_asks_only_for_what_the_apis_left_open():
    api = [Found("legal_name", "EQUINOR ASA", source="GLEIF", method="API", confidence="A"),
           Found("isin", "NO0010096985", source="ESMA FIRDS", method="API", confidence="A"),
           Found("listing_status", "listed", source="ESMA FIRDS", method="API", confidence="A"),
           Found("listing_date", "2017-10-12", source="ESMA FIRDS", method="API", confidence="C"),
           Found("revenue", 1.0, source="ESEF filing", method="XBRL", confidence="A")]
    gaps = dp.report_gaps(dp.best(api))
    assert "isin" not in gaps and "revenue" not in gaps and "legal_name" not in gaps
    assert "listing_date" in gaps                       # only a C value: the report may beat it
    assert "fte" in gaps and "controlling_owner" in gaps
    assert "lei" not in gaps and "market_cap_band" not in gaps   # API-only / derived
    wanted = dp.wanted_fields(gaps + list(dp.IDENTITY_FIELDS))
    assert "legal_name" in wanted and "country_code" in wanted   # for the identity check
    assert "is_listed" not in wanted and "isin" not in wanted
    assert "major_shareholders" in wanted                # largest_holders -> its fact field


def test_report_chunks_cover_only_the_needed_topics(monkeypatch):
    asked = []
    monkeypatch.setattr(dp, "select_chunks", lambda chunks, topic, words: asked.append(topic) or [])
    monkeypatch.setattr(dp, "REPORT_WORDS", 5)             # a report too long to read whole
    origin = dp.Origin("pdf", "u", "Annual report (PDF)", "PARSE", "", [],
                       {0: dp.Chunk(0, "one two three four five six seven", [1])})
    dp.report_chunks(origin, ["fte", "revenue_by_country"])
    assert sorted(asked) == ["employees", "geography", "profile"]
    asked.clear()
    dp.report_chunks(origin)
    assert len(asked) == len(dp.DATAPOINT_TOPICS)


def test_a_report_within_the_budget_is_read_whole(monkeypatch):
    def no_pick(*a):
        raise AssertionError("no keyword pick for a report read whole")
    monkeypatch.setattr(dp, "select_chunks", no_pick)
    chunks = {i: dp.Chunk(i, "Number of employees 64,938 " * 50, [i + 1]) for i in range(4)}
    origin = dp.Origin("pdf", "u", "Annual report (PDF)", "PARSE", "", [], chunks)
    assert [c.id for c in dp.report_chunks(origin, ["fte"])] == [0, 1, 2, 3]
    assert [c.id for c in dp.doc_chunks([origin], ["fte"])] == [0, 1, 2, 3]


def test_a_long_report_shares_the_budget_between_its_topics(monkeypatch):
    budgets = []
    monkeypatch.setattr(dp, "select_chunks", lambda chunks, topic, words: budgets.append(words) or [])
    monkeypatch.setattr(dp, "REPORT_WORDS", 70_000)
    chunks = {i: dp.Chunk(i, "word " * 1_500, [i + 1]) for i in range(60)}       # 90,000 words
    dp.report_chunks(dp.Origin("pdf", "u", "Annual report (PDF)", "PARSE", "", [], chunks))
    assert budgets == [10_000] * 7


def test_a_stock_index_is_not_an_exchange_segment():
    assert dp.STOCK_INDEX.search("FTSE 250") and dp.STOCK_INDEX.search("OMXS30")
    assert not dp.STOCK_INDEX.search("Large Cap") and not dp.STOCK_INDEX.search("Prime Standard")
    assert not dp.STOCK_INDEX.search("First North Growth Market (MTF)")


def test_qualitative_call_can_be_skipped(monkeypatch):
    from extractor import extract as ex_mod
    calls = []
    monkeypatch.setattr(ex_mod.llm, "call_llm", lambda system, user, schema: calls.append(schema.__name__))
    monkeypatch.setattr(ex_mod.llm, "load_prompt", lambda name: name)
    tags = {k: type("T", (), {"value": 1.0, "currency": "EUR", "concept": "ifrs-full:X",
                              "period": "2025", "scope": "consolidated"})()
            for k in ("revenue", "total_assets", "total_equity_and_liabilities")}
    out = ex_mod.extract("X", "u", [], [], tags=tags, period_end="2025-12-31", qualitative=False)
    assert calls == [] and out.qualitative is None


def test_employee_counts_printed_in_thousands_are_scaled():
    fte = {"value": 88, "unit": "thousands", "currency": None, "period_end": None,
           "quote": "Average FTE Thousand 2025 Total 88", "chunk_id": 0}
    head = {"value": 470, "unit": "units", "currency": None, "period_end": None,
            "quote": "around 470 employees", "chunk_id": 0}
    found = {f.data_point: f for f in dp.from_facts(_facts(fte=fte, headcount=head), _origin())}
    assert found["fte"].value == 88000 and "printed 88 thousands" in found["fte"].note
    assert found["headcount"].value == 470 and "printed" not in found["headcount"].note


def test_related_financial_and_staff_measures_are_not_substituted():
    q = {"chunk_id": 0, "period_end": "2025-12-31", "currency": "EUR"}
    assets = {**q, "value": 694170, "unit": "thousands",
              "quote": "TOTALE CAPITALE INVESTITO NETTO 694.170"}
    fte = {**q, "value": 335, "unit": "units", "currency": None,
           "quote": "Henkilöstö keskimäärin 335"}
    found = {f.data_point: f for f in dp.from_facts(
        _facts(total_assets=assets, fte=fte), _origin())}
    assert "total_assets" not in found and "fte" not in found


def test_a_column_subtotal_is_not_company_fte_and_unprinted_revenue_is_held():
    q = {"chunk_id": 0, "period_end": "2025-12-31", "currency": "EUR"}
    fte = {**q, "value": 758, "unit": "units", "currency": None,
           "quote": "Nº asalariados (Nº personas/ECJ) Hombres 758 Mujeres 1.227 Total 1.985"}
    revenue = {**q, "value": 195672, "unit": "thousands",
               "quote": "Netto renteinntekter 132 964 Netto andre driftsinntekter 62 708"}
    found = {f.data_point: f for f in dp.from_facts(
        _facts(revenue=revenue, fte=fte), _origin())}
    assert "fte" not in found and "revenue" not in found


def test_report_values_take_the_reports_period_end():
    owner = dp.Found("largest_holders", "State 67%", note="report text: \"...\"")
    dated = dp.Found("shares_outstanding", 10, period_end="2026-01-31")
    name = dp.Found("legal_name", "Acme")
    dp.with_report_period([owner, dated, name], "2025-12-31")
    assert owner.period_end == "2025-12-31" and "period end: the report's" in owner.note
    assert dated.period_end == "2026-01-31"                     # its own date stays
    assert name.period_end == ""                                # holds without a date


def test_pay_notes_keep_every_digit():
    from extractor.pay import _num
    assert _num(1057875.0) == "1057875" and _num(12.5) == "12.5"


def _n(value, quote, unit="units"):
    return {"value": value, "unit": unit, "currency": None, "period_end": None, "quote": quote,
            "chunk_id": 0}


def test_shares_issued_minus_treasury_is_derived_in_code():
    found = {f.data_point: f for f in dp.from_facts(_facts(
        shares_outstanding=_n(147326503, "the share capital consisted of 147,326,503 shares"),
        treasury_shares=_n(4719497, "Treasury shares 31 May 4,719,497")), _origin())}
    s = found["shares_outstanding"]
    assert (s.value, s.method) == (142607006, "DERIVED") and "4719497 treasury" in s.note
    # a count already net of treasury shares stays as printed
    found = {f.data_point: f for f in dp.from_facts(_facts(
        shares_outstanding=_n(5582534, "shares outstanding (000s) 5 582 534", "thousands"),
        treasury_shares=_n(10, "treasury 10")), _origin())}
    assert found["shares_outstanding"].value == 5_582_534_000


def test_a_figure_missing_from_its_quote_is_graded_c():
    found = {f.data_point: f for f in dp.from_facts(_facts(
        headcount=_n(8400, "Target EUR 2.8 m Target EUR 5.6 m")), _origin())}
    assert found["headcount"].confidence == "C" and "is not in the quote" in found["headcount"].note


def test_website_must_be_in_its_quote_and_percent_breakdowns_are_dropped():
    found = {f.data_point: f for f in dp.from_facts(_facts(
        website={"value": "company.marimekko.com", "quote": "available at Marimekko's website",
                 "chunk_id": 0},
        staff_by_segment={"items": [{"segment": "R&D", "value": 69.0}], "unit": None,
                          "currency": None, "basis": None, "chunk_id": 0,
                          "quote": "Of the 131 employees, 69 percent work in R&D"}), _origin())}
    assert "website" not in found and "staff_by_segment" not in found


def _t(value, form, quote):
    return {"value": value, "form": form, "currency": None, "unit": None, "quote": quote, "chunk_id": 0}


def test_a_maximum_stated_as_percent_of_target_becomes_percent_of_base():
    from extractor import pay
    facts = _pay([_role("CEO", sti_target=_t(125.0, "pct_of_base", "Target bonus: 125% of base salary."),
                        sti_max=_t(200.0, "pct_of_target", "Maximum bonus: 200% of target."))])
    rows = {f.data_point: f for f in pay.role_found(facts, _origin()) if f.role_row == "CEO"}
    assert (rows["sti_max"].value, rows["sti_max"].unit, rows["sti_max"].method) == \
        (250.0, "% of base salary", "DERIVED")


def test_a_target_or_maximum_not_stated_stays_empty():
    from extractor import pay
    facts = _pay([_role("CEO", sti_max=_t(80.0, "pct_of_base", "maximum 80% of base salary"),
                        lti_target=_t(100.0, "pct_of_base", "LTI grant: 100% of base salary."))])
    rows = {f.data_point: f for f in pay.role_found(facts, _origin()) if f.role_row == "CEO"}
    assert rows["sti_target"].value is None and rows["lti_max"].value is None


def test_one_figure_read_as_both_target_and_maximum_is_the_maximum():
    from extractor import pay
    q = "The target bonus may for the CEO amount to a maximum of 50 percent of the annual fixed salary"
    facts = _pay([_role("CEO", sti_target=_t(50.0, "pct_of_base", q), sti_max=_t(50.0, "pct_of_base", q)),
                  _role("CFO", sti_target=_t(50.0, "pct_of_base", "target 50% of base salary"),
                        sti_max=_t(43.75, "pct_of_base", "maximum 43.75% of base salary"))])
    rows = {(f.role_row, f.data_point): f for f in pay.role_found(facts, _origin())}
    assert (rows["CEO", "sti_max"].value, rows["CEO", "sti_target"].value) == (50.0, None)
    assert rows["CFO", "sti_target"].value is None                # above the maximum: a misreading
    # "a maximum opportunity of 87.5%" taken as % of the target: it is % of base salary
    facts = _pay([_role("EVP", sti_target=_t(50.0, "pct_of_base", "target opportunity 50% of base salary"),
                        sti_max=_t(87.5, "pct_of_target", "with a maximum opportunity of 87.5%."))])
    rows = {f.data_point: f for f in pay.role_found(facts, _origin()) if f.role_row == "EVP"}
    assert (rows["sti_max"].value, rows["sti_max"].method, rows["sti_target"].value) == (87.5, "PARSE", 50.0)


def test_a_pension_column_is_not_an_allowance_in_lieu():
    from extractor import pay
    facts = _pay([_role("CEO", pension_allowance=_amount(307, quote="Pension [C] | 307 | 291"))])
    rows = {f.data_point: f for f in pay.role_found(facts, _origin()) if f.role_row == "CEO"}
    p = rows["pension_contribution"]
    assert p.value == 307_000 and p.method == "PARSE" and "lieu" not in p.note
    # a real salary addition in lieu of pension, with no pension: still derived and labelled
    facts = _pay([_role("CEO", pension_allowance=_amount(224, quote="Fixed salary addition | 224"))])
    rows = {f.data_point: f for f in pay.role_found(facts, _origin()) if f.role_row == "CEO"}
    assert rows["pension_contribution"].method == "DERIVED"


def test_a_target_missing_from_its_quote_is_graded_c():
    from extractor import pay
    facts = _pay([_role("CEO", sti_max=_t(100.0, "pct_of_base", "CEO – 300% of salary"))])
    rows = {f.data_point: f for f in pay.role_found(facts, _origin()) if f.role_row == "CEO"}
    assert rows["sti_max"].confidence == "C" and "not in the quote" in rows["sti_max"].note


def test_values_from_a_parents_accounts_keep_figures_not_identity():
    src = "Companies House filing: " + dp.PARENT_ACCOUNTS
    values = [Found("legal_name", "BP INV3 TOPCO LTD", source=src, method="PARSE", confidence="B"),
              Found("business_id", "10705391", source=src, method="PARSE", confidence="B"),
              Found("revenue", 67_419_000, unit="USD", source=src, method="PARSE", confidence="B",
                    note='PDF page 25: "Revenue | 6 | 67,419"')]
    kept = dp.parent_group(values)
    assert [f.data_point for f in kept] == ["revenue"]
    assert kept[0].note.endswith("group figures from the parent company's consolidated "
                                 "accounts (BP INV3 TOPCO LTD)")


def test_currencies_become_iso_codes():
    from extractor.datapoints import iso_codes
    row = lambda dp, value, unit, country="GB", note="": dict(
        grain="company", data_point=dp, value=value, unit=unit, country=country, note=note)
    rows = [row("pay_currency", "US$", ""), row("base_salary", "900000", "US$"),
            row("revenue_by_segment", "A: 1", "US$ millions"), row("pay_currency", "kroner", "", "NO"),
            row("share_price", "1234.5", "GBp", note='web page: "1,234.5p"'), row("revenue", "5", "EUR")]
    iso_codes(rows)
    assert [r["value"] for r in rows[:4:3]] == ["USD", "NOK"]
    assert rows[1]["unit"] == "USD" and rows[2]["unit"] == "USD millions" and rows[5]["unit"] == "EUR"
    assert rows[4]["value"] == "12.345" and rows[4]["unit"] == "GBP"
    assert rows[4]["note"].endswith("; printed 1234.5 pence")


TEKNA = ("|Name|Year|Salary|Bonus|Total|\n"
         "|Luc Dionne, CEO|9 2025|156|18|174|\n"
         "|(2014 - April 27, 2025)|2024|333|20|366|\n"
         "|Etienne Villeneuve, VP Operations|9 2025|44|1|46|\n")


def test_a_pieced_together_quote_becomes_its_source_row():
    from extractor.validate import source_row
    q = "Luc Dionne, CEO (2014 - April 27, 2025)|9 2025|156||18|174"
    assert source_row(q, 156, TEKNA) == "|Luc Dionne, CEO|9 2025|156|18|174|"
    assert source_row(q, 999, TEKNA) is None                       # the figure must be printed
    assert source_row("Bonus 44", 44, TEKNA) is None               # too few of the quote's words
    two = TEKNA + "|Luc Dionne, CEO (restated)|9 2025|156|18|174|\n"
    assert source_row("Luc Dionne|156|18|174", 156, two) is None     # two rows tie: no guess
    assert source_row("Bonus|156", 156, "Luc Dionne's bonus was 156 in 2025, 40 in 2024") is None
    assert source_row("Total £1 (one)", 1, "| Life expectancy up by 1 year | one year | 190.7 |") is None
    # last year's row is not this year's: the figure must be exact
    assert source_row("Luc Dionne|2024|333|20|366", 333.5, TEKNA) is None


def test_saved_values_get_the_source_row_as_their_quote():
    note = ('printed 156 thousands; PDF page 6: "Luc Dionne, CEO (2014 - April 27, 2025)|9 2025|156'
            '||18|174" (quote not found verbatim); the figure 156 is not in the quote')
    row = dict(value="156000", note=note, endpoint="https://x.com/r.pdf#page=6", confidence="C")
    dp.repair_quotes([row], lambda url: {5: "Contents", 6: TEKNA})
    assert row["confidence"] == "B" and row["endpoint"] == "https://x.com/r.pdf#page=6"
    assert row["note"] == ('printed 156 thousands; PDF page 6: "|Luc Dionne, CEO|9 2025|156|18|174|"'
                           + dp.REPLACED)
    kept = dict(value="9", note='PDF page 6: "Total 9 people" (quote not found verbatim)',
                endpoint="https://x.com/r.pdf#page=6", confidence="C")
    dp.repair_quotes([kept], lambda url: {6: TEKNA})
    assert kept["confidence"] == "C"


def test_the_fiscal_year_follows_the_reports_own_year_end():
    import datetime as dt
    from extractor.datapoints import _fy_label_fits, fiscal_year_from_its_end
    d = lambda s: dt.date.fromisoformat(s)
    assert _fy_label_fits("2025", d("2025-12-31")) and _fy_label_fits("2023/24", d("2024-08-31"))
    assert _fy_label_fits("2023/2024", d("2024-09-30")) and _fy_label_fits("2025", d("2026-03-31"))
    assert not _fy_label_fits("2023", d("2025-12-31")) and not _fy_label_fits("2023", d("2024-12-31"))
    ar = "https://bank.ch/gb-2025.pdf"
    row = lambda grain, dp, value, pe="", note="", ep=ar, role="": dict(
        grain=grain, data_point=dp, value=value, period_end=pe, note=note, endpoint=ep, role_row=role)
    rows = [row("company", "fiscal_year", "2023", "2023-12-31", "the year the figures are for"),
            row("company", "fiscal_year_end", "2025-12-31", ep=ar + "#page=6"),
            row("company", "largest_holders", "Canton 51%", "2023-12-31",
                'PDF page 156: "Canton 51,5"; period end: the report\'s (no other date stated)'),
            row("company", "revenue", "460000000", "2023-12-31", 'PDF page 3: "Ertrag 460 000"', ar + "#page=3"),
            row("role", "base_salary", "500000", "2023-12-31", 'PDF page 7: "CEO|2025|500,000"',
                "https://bank.ch/pay.pdf", "CEO"),
            row("role", "sti_max", "50", "2023-12-31", 'PDF page 91: "maximal 50 Prozent"', ar + "#page=91", "CEO"),
            row("role", "base_salary", "480000", "2023-12-31", 'PDF page 7: "CFO|2023|480,000"',
                ar + "#page=7", "CFO")]
    fiscal_year_from_its_end(rows)
    assert (rows[0]["value"], rows[0]["period_end"]) == ("2025", "2025-12-31")
    assert rows[0]["note"].endswith("the AI said 2023, the report's fiscal year ends 2025-12-31")
    assert [r["period_end"] for r in rows[2:]] == ["2025-12-31", "2023-12-31", "2025-12-31", "2025-12-31",
                                                   "2023-12-31"]   # a figure keeps its date; so does a 2023 quote
    good = [row("company", "fiscal_year", "2025", "2026-03-31"), row("company", "fiscal_year_end", "2026-03-31")]
    fiscal_year_from_its_end(good)
    assert good[0]["value"] == "2025" and "the AI said" not in good[0]["note"]


def test_values_carry_the_scraper_version_and_outdated_companies_are_redone(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(dp, "DP_DIR", tmp_path)
    monkeypatch.setattr(dp, "SCRAPER_VERSION", 3)
    c = Company(company_id="acme", name="Acme AB", country="SE")
    rows = dp.rows_for(dp.Target(c), [Found("legal_name", "Acme AB", source="GLEIF", method="API")])
    assert rows[0]["scraper_version"] == "3" and "scraper_version" in dp.COLUMNS
    legacy = [{k: v for k, v in rows[0].items() if k != "scraper_version"}]
    assert dp.refresh(legacy)[0]["scraper_version"] == "0"       # saved before versioning
    dp.dp_path(c).write_text(json.dumps(legacy), encoding="utf-8")
    assert dp.saved_version(c) == 0
    dp.dp_path(c).write_text(json.dumps(rows), encoding="utf-8")
    assert dp.saved_version(c) == 3
    monkeypatch.setattr(dp, "SCRAPER_VERSION", 4)
    assert dp.saved_version(c) < dp.SCRAPER_VERSION


def test_a_total_line_found_whatever_its_rounding_and_place():
    """From the code review of PR #2: a table in millions with one decimal, a Total printed
    between its parts, a part without the field and no unit, a run limited to some fields."""
    from extractor import pay

    def with_notes(rows, notes):
        return [r | ({"note": notes[r["role_row"]][r["data_point"]]}
                     if r["data_point"] in notes.get(r["role_row"], {}) else {"note": ""}) for r in rows]
    # EUR m, one decimal: 1.4 + 0.9 = 2.3 against 2.4, 2.4 + 1.5 = 3.9 against 3.8 (rounding)
    rows = _role_rows(("CEO", False, {"base_salary": 1400000, "total_remuneration": 2400000}),
                      ("CFO", False, {"base_salary": 900000, "total_remuneration": 1500000}),
                      ("Total", True, {"base_salary": 2400000, "total_remuneration": 3800000}))
    notes = {n: {"base_salary": f"printed {v} millions", "total_remuneration": f"printed {t} millions"}
             for n, v, t in (("CEO", 1.4, 2.4), ("CFO", 0.9, 1.5), ("Total", 2.4, 3.8))}
    assert pay.total_roles(rows) == []                        # 4% off, no rounding known
    assert pay.total_roles(with_notes(rows, notes)) == ["Total"]
    # the Total between its parts
    rows = _role_rows(("CEO", False, {"base_salary": 1000000, "total_remuneration": 2000000}),
                      ("Total", True, {"base_salary": 3000000, "total_remuneration": 7000000}),
                      ("Other members", True, {"base_salary": 2000000, "total_remuneration": 5000000}))
    assert pay.total_roles(rows) == ["Total"]
    # a part without the field, and no unit on the total's: no error, the field skipped
    rows = _role_rows(("CEO", False, {"total_remuneration": 2000000}),
                      ("CFO", False, {"base_salary": 500000, "total_remuneration": 1000000}),
                      ("Total", True, {"base_salary": 1500000, "total_remuneration": 3000000}))
    for r in rows:
        if r["role_row"] == "Total" and r["data_point"] == "base_salary":
            r["unit"] = None
    assert pay.total_roles(rows) == ["Total"]


def test_a_run_of_some_pay_fields_leaves_no_part_of_a_total_role(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    monkeypatch.setattr(dp, "DP_DIR", tmp_path)
    t = SimpleNamespace(company=SimpleNamespace(slug="acme"), fields=frozenset({"total_remuneration"}))
    base = {"company_id": "acme", "company_name": "", "segment": "", "country": "", "lei": "",
            "period_end": "", "source": "", "endpoint": "", "method": "PARSE", "retrieved_at": "",
            "confidence": "B", "note": "", "scraper_version": "1"}
    roles = (("CEO", False, {"base_salary": 1000000, "sti_paid": 300000, "total_remuneration": 2000000}),
             ("CFO", False, {"base_salary": 600000, "sti_paid": 200000, "total_remuneration": 1000000}),
             ("Total", True, {"base_salary": 1600000, "sti_paid": 500000, "total_remuneration": 3000000}))
    old = [base | r for r in _role_rows(*roles)]
    dp.dp_path(t.company).write_text(json.dumps(old), encoding="utf-8")
    # the new run asked only for total_remuneration; its own Total row went in refresh
    new = [base | r for r in _role_rows(*[(n, a, {"total_remuneration": p["total_remuneration"]})
                                         for n, a, p in roles[:2]])]
    saved = dp.save_rows(t, new)
    assert "Total" not in {r["role_row"] for r in saved}
    assert {r["role_row"] for r in saved} == {"CEO", "CFO"}


def test_pay_document_dates_from_the_second_review():
    def end(date, quote):
        return Found("fiscal_year_end", date, note=f'PDF page 3: "{quote}"')
    # the usual UK wording is a year end; an impossible date is no date
    assert dp.year_end_fits(end("2026-03-31", "for the year ended 31 March 2026"), "2025/26")
    assert dp.stated_year_end([Found("fiscal_year_end", "2025-06-31")]) is None
    assert not dp.iso_date("2025-02-29") and dp.iso_date("2024-02-29")
    assert (dp.normal_year("FY2025"), dp.normal_year("2025-26"), dp.normal_year("2025/2026"),
            dp.normal_year("no year")) == ("2025", "2025/26", "2025/26", None)


def test_an_earlier_years_title_gives_no_fiscal_year(monkeypatch):
    """An FY2024 annual report given in the input, read for FY2025 pay: its title says 2024."""
    q = "Net sales|3|2,326.2|1,827.3"
    monkeypatch.setattr(dp, "ask", lambda *a, **k: _facts(
        revenue={"value": 2326.2, "unit": "millions", "currency": "DKK", "period_end": None,
                 "quote": q, "chunk_id": 0}))
    monkeypatch.setattr(dp, "title_year", lambda pages: 2024)
    rem = _origin()
    by = {f.data_point: f for f in dp.from_read_documents("X", "x", [rem], ["revenue", "fiscal_year"],
                                                          "DK", (), "2025", rem)}
    assert by["fiscal_year"].value == "2025" and by["fiscal_year"].confidence == "C"


def test_a_gap_note_when_the_report_was_read_after_all():
    t = dp.Target(Company("x-1", "X", "DK"))
    note = {f.data_point: f for f in dp.finish(t, {}, ["Annual report (PDF)"], "PaymentRequired: no credits",
                                               report_read=True)}["revenue"].note
    assert note.startswith("not found in: Annual report (PDF)")
    assert note.endswith("(annual-report route failed: PaymentRequired: no credits)")


def _no_report_collect(monkeypatch, tmp_path, from_pay, read_docs, from_documents=None):
    """collect() for a company whose annual-report route failed, with fakes for the steps."""
    from extractor import batch
    monkeypatch.setattr(dp, "identify_lei", lambda *a, **k: {"record": None})
    monkeypatch.setattr(dp, "from_pay", from_pay)
    monkeypatch.setattr(dp, "from_read_documents", read_docs)
    monkeypatch.setattr(batch, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(dp.sector, "from_description", lambda chosen, name: None)
    docs = from_documents is not None
    if docs:
        monkeypatch.setattr(dp, "FirecrawlClient", lambda *a, **k: type("FC", (), {"credits": type(
            "M", (), {"total": 0})()})())
        monkeypatch.setattr(dp, "load_settings", lambda: None)
        monkeypatch.setattr(dp, "website_for", lambda *a: "https://x.com")
        monkeypatch.setattr(dp, "Library", lambda *a, **k: type("Lib", (), {"report_year": None})())
        monkeypatch.setattr(dp, "lacks_report", lambda result: False)
        monkeypatch.setattr(dp, "from_documents", from_documents)
    t = dp.Target(Company("x-1", "X", "DK"), remuneration_report_url="https://x.com/rem.pdf")
    return {f.data_point: f for f in dp.collect(t, docs=docs, error="WebsiteNotFoundError: no website",
                                                use_apis=False) if f.grain == "company"}


def test_the_pay_documents_are_read_also_when_firecrawl_ran_out(monkeypatch, tmp_path):
    from firecrawl import PaymentRequiredError
    rem = _origin()

    def pay_then_no_credits(*a):
        a[-1].origins.append(rem)            # the supplied report was read...
        raise PaymentRequiredError("Payment required", 402)   # ...then the site search failed
    calls = []
    by = _no_report_collect(monkeypatch, tmp_path, pay_then_no_credits,
                            lambda *a: calls.append(a) or [Found("legal_name", "X A/S", source=rem.source,
                                                                  method="PARSE", confidence="B")])
    assert len(calls) == 1 and by["legal_name"].value == "X A/S"


def test_a_c_graded_value_from_the_pay_documents_is_looked_for_again(monkeypatch, tmp_path):
    rem = _origin()

    def pay(*a):
        a[-1].origins.append(rem)
        return [], [], [rem.source]
    undated = Found("revenue", 5e8, unit="DKK", source=rem.source, method="PARSE", confidence="C")
    asked = []

    def fallback(name, slug, site, gaps, lib, fc, country):
        asked.append(gaps)
        return [Found("revenue", 6e8, unit="DKK", period_end="2025-12-31", source="Year-end report",
                      method="PARSE", confidence="B")], ["Year-end report"]
    by = _no_report_collect(monkeypatch, tmp_path, pay, lambda *a: [undated], fallback)
    assert "revenue" in asked[0] and by["revenue"].value == 6e8


def test_a_plan_the_company_says_it_has_not_is_not_applicable():
    from extractor import pay
    from extractor.schemas import PlanFact
    q = "Net sales|3|2,326.2"
    facts = _pay([_role("CEO", base_salary=_amount(400, quote=q), sti_paid=_amount(50, quote=q))])
    facts.lti_plan = PlanFact(exists=False, quote="The Company does not operate a long-term incentive plan.",
                              chunk_id=0)
    rows = {r.data_point: r for r in pay.role_found(facts, _origin())}
    for k in pay.LTI_POINTS:
        assert rows[k].note.startswith("not applicable: no long-term incentive plan")
        assert "does not operate" in rows[k].note
    assert rows["sti_paid"].value == 50_000                       # the bonus stays
    assert rows["sti_target"].note.startswith("not found")        # an STI plan exists: not found
    # a policy that describes a plan outweighs a report that says there is none
    policy = facts.model_copy(update={"lti_plan": PlanFact(exists=True, quote="LTIP awards", chunk_id=0)})
    assert pay.plans_absent(facts, policy) == {}
    assert pay.plans_absent(facts) == {"lti": "The Company does not operate a long-term incentive plan."}
    # no word either way, or "false" with no quote: nothing is concluded
    assert pay.plans_absent(_pay([])) == {}
    facts.lti_plan = PlanFact(exists=False, quote=None, chunk_id=None)
    assert pay.plans_absent(facts) == {}
