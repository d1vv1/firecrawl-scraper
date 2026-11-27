"""Values that can't be right are left empty (plausible.screen), and revenue tagged only
by kind is their sum (esef). Cases from the hard-red review of 27 Nov 2026."""

from extractor import esef
from extractor.apis import Found
from extractor.plausible import home_countries, screen


def _chosen(**values):
    out = {}
    for point, (value, unit) in values.items():
        out[point] = Found(point, value, unit=unit, source="Annual report (PDF)", confidence="B")
    return out


def _screen(chosen, countries=("DE",)):
    not_used = {}
    screen(chosen, set(countries), not_used)
    return not_used


def test_a_headcount_is_a_whole_number_above_zero():
    for staff in (1888.7, 0):                               # BTV: an average; a holding's 0
        chosen = _chosen(headcount=(staff, ""))
        assert "headcount" in _screen(chosen) and "headcount" not in chosen
    assert not _screen(_chosen(headcount=(3199, "")))


def test_negative_revenue_is_not_revenue_and_zero_stays():
    chosen = _chosen(revenue=(-325000, "EUR"))                 # BEVER
    assert "negative revenue" in _screen(chosen)["revenue"]
    assert not _screen(_chosen(revenue=(0, "GBP"), headcount=(5, "")), ("GB",))   # explorer


def test_thousands_read_as_units():
    chosen = _chosen(revenue=(144000, "EUR"), headcount=(3199, ""))     # Eisen- und Hüttenwerke
    assert "per employee" in _screen(chosen)["revenue"]
    small = _chosen(revenue=(1716000, "USD"), headcount=(186, ""))      # Kavango: a small miner
    assert not _screen(small, ("GB",))
    ren = _chosen(revenue=(493000, "EUR"), total_assets=(5383799000, "EUR"))
    assert "total assets" in _screen(ren, ("PT",))["revenue"]
    csp = _chosen(revenue=(86665000, "EUR"), total_assets=(93185, "EUR"))
    assert "total_assets" in _screen(csp, ("IT",)) and "revenue" in csp


def test_a_parents_own_staff_against_group_revenue():
    acs = _chosen(revenue=(49847681000, "EUR"), headcount=(73, ""))
    assert "parent company's own staff" in _screen(acs, ("ES",))["headcount"]
    assert "revenue" in acs


def test_a_currency_not_the_companys():
    erg = _chosen(revenue=(29895000000, "MUR"), reporting_currency=("MUR", ""))
    erg["revenue"].note = "check: the report is by 'ER Group': possibly another company's report"
    dropped = _screen(erg, ("IT",))
    assert {"revenue", "reporting_currency"} <= set(dropped)
    georgia = _chosen(revenue=(2241314000, "GEL"))                   # its own currency
    assert not _screen(georgia, ("GB",)) and georgia["revenue"].confidence == "C"
    hidong = _chosen(revenue=(417731, "RM"))                         # head office in Malaysia
    office = Found("head_office_city", "Kuala Lumpur", note="headquarters address (MY)")
    assert not _screen(hidong, home_countries("GB", "GB", {"head_office_city": office}))
    assert hidong["revenue"].confidence == "B"


def test_the_reporting_currency_follows_the_revenue():
    sgs = _chosen(revenue=(6800000000, "CHF"), reporting_currency=("GBP", ""))
    assert "differs from the revenue's CHF" in _screen(sgs, ("CH",))["reporting_currency"]
    assert not _screen(_chosen(revenue=(1e9, "US DOLLAR"), reporting_currency=("USD", "")), ("NL",))


def _fact(concept, value, period="2025-01-01T00:00:00/2026-01-01T00:00:00", unit="iso4217:EUR"):
    return {"dimensions": {"concept": concept, "period": period, "unit": unit,
                           "entity": "scheme:X"}, "value": value}


def test_revenue_tagged_by_kind_is_their_sum():
    nos = {"a": _fact("ifrs-full:RevenueFromSaleOfGoods", 170416000.0),
           "b": _fact("ifrs-full:RevenueFromRenderingOfServices", 1609226000.0),
           "c": _fact("ifrs-full:RevenueAndOperatingIncome", 1823162000.0)}
    rev = esef.annual_figures(nos, "2025-12-31")["revenue"]
    assert rev.value == 1779642000.0 and "+" in rev.concept
    total = dict(nos, d=_fact("ifrs-full:Revenue", 1779642000.0))
    assert esef.annual_figures(total, "2025-12-31")["revenue"].concept == "ifrs-full:Revenue"
    colonial = {"a": _fact("ifrs-full:RevenueFromSaleOfGoods", 0.0),
                "b": _fact("ifrs-full:Assets", 1e10, period="2026-01-01T00:00:00")}
    assert "revenue" not in esef.annual_figures(colonial, "2025-12-31")
