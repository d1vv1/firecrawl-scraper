"""The issuer check and the year cutoff, on the hard-red companies of the FY2025 run
(CDP_hard_red_211.xlsx, 27 Nov 2026): report names as the run read them."""

import datetime as dt

import pytest

from extractor import datapoints as dp
from extractor.apis import Found
from extractor.scraper import Page
from extractor.issuer import OTHER, SAME, VARIANT, match

# (the report's legal name, the company's names: input, GLEIF legal name, GLEIF other names)
ANOTHER_ISSUER = [
    ("Great Southern Development Commission", ["GREAT SOUTHERN COPPER PLC", "GREAT SOUTHERN COPPER LIMITED"]),
    ("ATHENS EXCHANGE CLEARING HOUSE S.A.", ["Euronext Athens Holding S.A.", "Hellenic Exchanges S.A. Holding, Clearing Settlement & Registry"]),
    ("ABB Finance B.V.", ["ABB Ltd", "ABB Ltd", "ABB AG", "ABB SA"]),
    ("Telefónica Emisiones, S.A.", ["Telefónica, S.A.", "TELEFONICA SA"]),
    ("Lufthansa Technik Aktiengesellschaft", ["LUFTHANSA AG VNA O.N.", "Deutsche Lufthansa Aktiengesellschaft"]),
    ("Caltagirone Editore SpA", ["Caltagirone", "CALTAGIRONE SOCIETA' PER AZIONI"]),
    ("dsm-firmenich Progress Foundation", ["DSM-Firmenich AG", "DSM-Firmenich AG", "DSM-Firmenich Ltd"]),
    ("JULIUS BAER FOUNDATION", ["Julius Bär Gruppe AG", "Julius Bär Gruppe AG", "Julius Baer Group Ltd."]),
    ("DESIO OBG S.R.L.", ["Banco di Desio e della Brianza", "BANCO DI DESIO E DELLA BRIANZA SOCIETA' PER AZIONI"]),
    ("ALUMIL ROM INDUSTRY S.A.", ["Alumil Aluminium Industry S.A.", "ΑΛΟΥΜΥΛ ΒΙΟΜΗΧΑΝΙΑ ΑΛΟΥΜΙΝΙΟΥ ΑΕ"]),
    ("PERFORMANCE TECHNOLOGIES BG JSC", ["Performance Technologies S.A.", "PERFORMANCE TECHNOLOGIES ΑΝΩΝΥΜΗ ΕΤΑΙΡΙΑ"]),
    ("Slovenská sporiteľňa, a.s.", ["Erste Group Bank AG", "ERSTE GROUP BANK AG"]),
    ("SpareBank 1 Sør-Norge ASA", ["Sparebank 1 Helgeland", "SPAREBANK 1 HELGELAND"]),
    ("EFG Bank AG", ["EFG International AG"]),
    ("SEB Asset Management Holding AB", ["SEB C"]),
    ("Raiffeisenlandesbank Burgenland und Revisionsverband eGen", ["Burgenland Holding AG", "Burgenland Holding Aktiengesellschaft"]),
    ("Nemak, S.A.B. de C.V.", ["Emak", '"EMAK S.P.A."']),
    ("Centrica plc", ["Centric Holdings S.A.", "CENTRIC ΣΥΜΜΕΤΟΧΩΝ ΑΝΩΝΥΜΗ ΕΤΑΙΡΕΙΑ"]),
    ("Bestway Group Limited", ["IT Way", "ITWAY S.P.A."]),
    ("SolGold plc", ["Sol", "SOL S.P.A."]),
    ("Galapagos NV", ["LAKEFRONT BIOTHER.", "Lakefront Biotherapeutics NV"]),
    ("Center for Individual Rights", ["CIR", "CIR S.P.A."]),
    ("Southern Council of Optometrists, Inc.", ["Seco", "SECO S.P.A."]),
    ("FOURLIS HOLDINGS S.A.", ["Euronext Athens Holding S.A.", "EURONEXT ATHENS HOLDING Α.Ε."]),
    ("San Miguel Corporation", ["MIG Holdings S.A.", "MIG ΑΝΩΝΥΜΟΣ ΕΤΑΙΡΕΙΑ ΣΥΜΜΕΤΟΧΩΝ"]),
    ("Kojamo plc", ["Lumo Kodit Oyj", "Lumo Kodit Oyj"]),
    ("TeamViewer SE", ["CHERRY SE", "Cherry SE"]),
]

# the company's own name, spelled otherwise, or a previous name GLEIF keeps
OWN_NAME = [
    ("Bayerische Motoren Werke Aktiengesellschaft (BMW AG)",
     ["BAY.MOTOREN WERKE AG ST", "Bayerische Motoren Werke Aktiengesellschaft"]),
    ("AbitareIn S.p.A.", ["Abitare In", "ABITARE IN S.P.A."]),
    ("Petros Petropoulos AEBE", ["Petros Petropoulos AEVE", "ΠΕΤΡΟΣ ΠΕΤΡΟΠΟΥΛΟΣ Α.Ε.Β.Ε."]),
    ("IATRIKO ATHINON S.A.", ["Athens Medical C.S.A.", "ΙΑΤΡΙΚΟ ΑΘΗΝΩΝ ΕΜΠΟΡΙΚΗ ΑΝΩΝΥΜΟΣ ΕΤΑΙΡΕΙΑ"]),
    ("SOLARIA ENERGIA Y MEDIOAMBIENTE, S.A.", ["Solaria Energía y Medio Ambiente, S.A."]),
    ("Merlin Properties SOCIMI, S.A. and Subsidiaries", ["MERLIN Properties SOCIMI, S.A."]),
    ("Royal BAM Group N.V.", ["BAM GROEP KON", "Koninklijke BAM Groep N.V."]),
    ("Naamloze vennootschap CUMULEX", ["CUMULEX", "Cumulex"]),
    ("Graubündner Kantonalbank (GKB)", ["Graubündner Kantonalbank"]),
    ("MelhusBanken", ["Melhus Sparebank", "MELHUS SPAREBANK"]),
    ("EEMS Italia S.p.A.", ["OPS Italia", "OPS ITALIA S.P.A.", "EEMS ITALIA SPA"]),
    ("PageGroup plc", ["Michael Page plc", "MICHAEL PAGE PLC", "PAGEGROUP PLC"]),
    ("Crescent NV", ["OPTION", "OPTION", "CRESCENT"]),
    ("Epigenomics AG, Heidelberg", ["EPIGENOMICS AG NA O.N."]),
    ("F.I.L.A. - FABBRICA ITALIANA LAPIS ED AFFINI S.P.A.",
     ["Fila", "F.I.L.A - FABBRICA ITALIANA LAPIS ED AFFINI - SOCIETA' PER AZIONI"]),
    ("TIM S.p.A.", ["Telecom Italia", "TELECOM ITALIA SPA O TIM S.P.A."]),
]

# the company's name and more, its initials, or a Greek name in a Latin translation: the
# company's own unless the report's country says otherwise
LONGER_FORM = [
    ("HELLENIC EXCHANGES-ATHENS STOCK EXCHANGE S.A.",          # renamed in 2025
     ["Euronext Athens Holding S.A.", "Hellenic Exchanges S.A. Holding, Clearing Settlement & Registry"]),
    ("BRØNDBYERNES I.F. FODBOLD A/S", ["Brondbyernes IF"]),
    ("Samhällsbyggnadsbolaget i Norden AB (publ)", ["Samhällsbyggnadsbolag B"]),
    ("EVS Broadcast Equipment SA", ["EVS", "EVS"]),
    ("Skandinaviska Enskilda Banken AB (publ)", ["SEB A"]),
    ("MEVACO METALLURGICAL SOCIETE ANONYME INDUSTRIAL AND TRADING",
     ["Mevaco S.A.", "MEVACO ΜΕΤΑΛΛΟΥΡΓΙΚΗ ΑΝΩΝΥΜΗ ΒΙΟΜΗΧΑΝΙΚΗ"]),
    ("Amadeus Fire AG", ["Amadeus IT Group, S.A.", "AMADEUS IT GROUP SOCIEDAD ANONIMA"]),
]


@pytest.mark.parametrize("report,names", ANOTHER_ISSUER)
def test_another_issuer(report, names):
    assert match(report, names) == OTHER


@pytest.mark.parametrize("report,names", OWN_NAME)
def test_the_companys_own_name(report, names):
    assert match(report, names) == SAME


@pytest.mark.parametrize("report,names", LONGER_FORM)
def test_a_longer_form_of_the_name(report, names):
    assert match(report, names) == VARIANT


def test_nothing_to_compare_is_no_mismatch():
    assert match(None, ["ABB Ltd"]) == SAME
    assert match("ABB Finance B.V.", []) == SAME


def _report(legal, country=None, src="Annual report (PDF)"):
    vals = [Found("legal_name", legal, source=src, method="PARSE", confidence="B"),
            Found("revenue", 1e9, source=src, method="PARSE", confidence="B")]
    if country:
        vals.append(Found("country_code", country, source=src, method="PARSE", confidence="B"))
    return vals


def test_another_issuers_report_is_not_used():
    vals = _report("ABB Finance B.V.", "NL")
    dp.identity_check(vals, "CH", ["ABB Ltd", "ABB Ltd"], "Annual report (PDF)")
    assert dp.other_companys_report(vals, "Annual report (PDF)")
    # also in the company's own country: Nemak for Emak, both "another company"
    emak = _report("Nemak, S.A.B. de C.V.")
    dp.identity_check(emak, "IT", ["Emak"], "Annual report (PDF)")
    assert dp.other_companys_report(emak, "Annual report (PDF)")


def test_a_longer_name_is_rejected_only_from_another_country():
    fire = _report("Amadeus Fire AG", "DE")
    dp.identity_check(fire, "ES", ["Amadeus IT Group, S.A."], "Annual report (PDF)")
    assert dp.other_companys_report(fire, "Annual report (PDF)")
    brondby = _report("BRØNDBYERNES I.F. FODBOLD A/S", "DK")
    dp.identity_check(brondby, "DK", ["Brondbyernes IF"], "Annual report (PDF)")
    assert dp.other_companys_report(brondby, "Annual report (PDF)") is None
    assert brondby[1].confidence == "C"                 # still graded C, for review


def test_a_previous_name_from_gleif_is_the_companys():
    vals = _report("EEMS Italia S.p.A.") + [
        Found("other_names", "EEMS ITALIA SPA", source="GLEIF", method="API", confidence="A")]
    dp.identity_check(vals, "IT", ["OPS Italia", "OPS ITALIA S.P.A."], "Annual report (PDF)")
    assert vals[1].confidence == "B" and not dp.other_companys_report(vals, "Annual report (PDF)")


def test_a_filing_found_by_the_lei_is_never_rejected():
    vals = _report("ABB Finance B.V.", "NL", src="ESEF filing")
    dp.identity_check(vals, "CH", ["ABB Ltd"], "ESEF filing", by_lei=True)
    assert not dp.other_companys_report(vals, "ESEF filing")
    assert dp.filed_under_lei({"report_url": "u", "filing": {"type": "esef", "report_url": "u"}})
    assert not dp.filed_under_lei({"report_url": "pdf", "filing": {"type": "esef", "report_url": "u"}})
    assert not dp.filed_under_lei({"report_url": "u", "filing": {"type": "registry", "report_url": "u"}})


TODAY = dt.date(2026, 11, 27)


def test_values_of_an_earlier_year_are_dropped():
    vals = [Found("revenue", 2e8, period_end="2024-12-31", source="AR"),         # BayWa: FY2024
            Found("headcount", 3238, period_end="2016-12-31", source="AR"),      # Belysse: 2016
            Found("fiscal_year", "2024", source="AR"),
            Found("fiscal_year_end", "2024-12-31", source="AR"),
            Found("total_assets", 5e8, source="AR", note="document dated 2023"),
            Found("revenue", 3e8, period_end="2025-06-30", source="AR"),         # Juventus: FY2025
            Found("fiscal_year", "2025/26", period_end="2026-03-31", source="AR"),
            Found("headcount", 12, source="Web page"),                           # undated: kept
            Found("reporting_currency", "SEK", period_end="2024-12-31", source="AR"),
            Found("legal_name", "X", period_end="2019-12-31", source="AR")]      # not yearly
    dropped = {}
    kept = dp.drop_old_years(vals, dropped, TODAY)
    assert [(f.data_point, f.value) for f in kept] == [
        ("revenue", 3e8), ("fiscal_year", "2025/26"), ("headcount", 12), ("legal_name", "X")]
    assert set(dropped) == {"revenue", "headcount", "fiscal_year", "fiscal_year_end", "total_assets",
                            "reporting_currency"}
    assert "is for 2024, before FY2025" in dropped["revenue"]


def test_a_dropped_value_says_why_in_its_gap():
    t = dp.Target(dp.Company("x", "X AG", "DE"))
    rows = dp.finish(t, {}, ["Annual report (PDF)"], None, report_read=True,
                     not_used={"revenue": "not used: the value found (1, AR) is for 2024, before FY2025"})
    rev = next(f for f in rows if f.data_point == "revenue")
    assert rev.value is None and rev.note.startswith("not used: the value found")


def test_former_names_from_edgar_count():
    """EDGAR's values are sourced "SEC EDGAR submissions" (Euronext Athens's former name)."""
    from extractor.apis import Found
    from extractor.datapoints import known_names
    edgar = Found("other_names", "Hellenic Exchanges S.A. Holding; HELEX", source="SEC EDGAR submissions")
    other = Found("other_names", "Not A Registry Name", source="Annual report (PDF)")
    assert known_names([edgar, other]) == ["Hellenic Exchanges S.A. Holding", "HELEX"]


def test_a_reports_undated_values_take_its_year():
    """Wild Bunch: the FY2024 report's revenue has no period of its own."""
    vals = [Found("fiscal_year_end", "2024-12-31", source="Annual report (PDF)"),
            Found("revenue", 68857000, unit="EUR", source="Annual report (PDF)"),
            Found("headcount", 350, source="Company profile (web page)"),       # undated
            Found("total_assets", 9e7, unit="EUR", source="ESEF filing", period_end="2025-12-31")]
    dropped = {}
    kept = dp.drop_old_years(vals, dropped, TODAY)
    assert [f.data_point for f in kept] == ["headcount", "total_assets"]
    assert "is for 2024" in dropped["revenue"]


def test_a_june_year_end_dates_its_reports_values():
    vals = [Found("fiscal_year_end", "2025-06-30", source="AR"), Found("fiscal_year", "2024/25", source="AR"),
            Found("revenue", 1e8, unit="EUR", source="AR")]                  # Juventus: FY2025
    assert [f.data_point for f in dp.drop_old_years(vals, {}, TODAY)] == ["fiscal_year_end", "fiscal_year", "revenue"]
    old = [Found("fiscal_year_end", "2024-06-30", source="AR"), Found("revenue", 1e8, source="AR")]
    assert dp.drop_old_years(old, {}, TODAY) == []


def test_a_pay_document_names_the_company():
    from extractor.issuer import named_in
    assert named_in("Vergütungsbericht 2025 der Erste Group Bank AG", ["Erste Group Bank AG"])
    assert not named_in("Capital Power 2025 Integrated Annual Report", ["C Capital Holdings AG"])
    assert not named_in("Raiffeisenlandesbank Burgenland Vergütungsbericht 2024",
                        ["Burgenland Holding AG"])
    assert named_in("BRØNDBYERNES I.F. FODBOLD A/S", ["Brondbyernes IF"])
    assert named_in("", ["X AG"]) and named_in("anything", [])


def test_pay_of_an_earlier_year_is_not_used():
    rows = [Found("base_salary", 500000, period_end="2024-12-31", source="Remuneration report (PDF)",
                  grain="role", role_row="CEO")]
    kept, why = dp.drop_old_pay(rows, TODAY)
    assert kept == [] and "is for 2024, before FY2025" in why
    now = [Found("base_salary", 500000, period_end="2025-12-31", grain="role", role_row="CEO")]
    assert dp.drop_old_pay(now, TODAY) == (now, "")


def test_a_pay_document_on_the_companys_site_is_its_own():
    o = dp.Origin("pdf", "https://www.profilesw.com/wp-content/uploads/2026/05/report.pdf",
                  "Remuneration report (PDF)", "PARSE", "", [], {})
    assert dp.pay_doc_is_companys(o, ("Profile Systems & Software SA",), "https://www.profilesw.com")
    assert not dp.pay_doc_is_companys(dp.Origin("pdf", "https://capitalpower.com/r.pdf",
                                                "Annual report (PDF)", "PARSE", "", [Page(1, "Capital Power annual report")], {}),
                                      ("C Capital Holdings AG",), "https://c-capital.ch")


def test_a_report_qa_matched_to_the_company_is_its_own():
    """An excerpt whose first pages don't name the company, in QA's file naming."""
    excerpt = [Page(1, "evaluation of the system of governance and the N&ESGC")]
    def doc(url):
        return dp.Origin("pdf", url, "Remuneration report (PDF)", "PARSE", "", excerpt, {})
    qa = "file:///C:/r/qa_provided_reports/NL_ASR-Nederland-NV_FY2025_Remuneration.pdf"
    assert dp.pay_doc_is_companys(doc(qa), ("ASR NEDERLAND",))
    assert dp.pay_doc_is_companys(doc(qa.replace("ASR-Nederland-NV", "Addtech-AB")), ("Addtech Nordic AB",))
    # another company's file in QA's naming, or a bucket file with a generic name: checked by its text
    assert not dp.pay_doc_is_companys(doc(qa.replace("ASR-Nederland-NV", "Wartsila")), ("Mantle Resilience Plc",))
    assert not dp.pay_doc_is_companys(doc("gs://b/uploads/hidong-estate/fy2025/directors-remuneration-report-2025.pdf"),
                                      ("HIDONG ESTATE PLC",))
