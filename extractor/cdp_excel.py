"""The last step of the FY2025 extraction: the runs' results as CDP's Excel template
(cdp_push/CDP_data.xlsx), ready for cdp_push/push_to_cdp.py. No AI, nothing is pushed.

    python -m extractor.cdp_excel --pay-run combined_fy2025
        [--pay-run <run_id> ...] [--datapoints output/fy2025_runs_datapoints.csv]
        [--companies ../fy2025_pipeline_required.csv] [--names-from <earlier CDP_data.xlsx> ...]
        [--fx fx_rates_yearly.csv] [--year 2025] [--out output/cdp/CDP_data_<date>.xlsx]

Sheets filled (the template's columns and rules, cdp_push/FILLING_GUIDE.md):

  Pay         from the pay_roles runs (companies/<id>.json; a later --pay-run wins for a
              company). The CDP team's decisions of 28 Nov 2026:
              - executive lines with a CDP role id (mapped in code, not the AI's suggestion);
              - executive / key-management totals as is_aggregated TRUE with a headcount
                (none: held) and aggregate_excludes (stated, or inferred from "other members");
              - board seats and board totals held until the board template exists; auditors
                left out;
              - a base salary above 0 in a 3-letter currency.
              Amounts in full units (units = "units"); targets and maximums as a percent of
              base salary. A cell is used only when its quote was found, the table check did
              not disagree (table_differs, multi_column), it is not negative, and
              extractor.pay_values gave it no value check, no outlier flag and (with
              --reference) no extreme band against its role's range in the pay already
              in CDP; a flagged base salary holds the line.
              role_title_generic = the CDP taxonomy name of our role's cdp_role_id.
  Companies   every company with a Pay, Financials or Ownership row: identifiers from the
              datapoints run, else the company list. company_name is CDP's name when an
              earlier CDP_data workbook (--names-from) has the same LEI: pay rows find their
              company in CDP by name.
  Financials  revenue and total assets (in millions), headcount, for the --year.
  Ownership   the controlling owner (20% of the votes; none -> widely_held), its name and
              voting share, has_pe_stake TRUE when a PE firm holds 5% or more (empty when not:
              a smaller stake is not known).
  A company value whose check is "Fail (hard)" (<datapoints>_checks.csv) is left out.

With --fx (currency_code, year, rate_to_usd), CDP's anomaly and business rules
(cdp_push/cdp_rules.py) are applied as push_to_cdp applies them: an optional field that trips
one is emptied, a row whose base salary or year trips one is held.

Also written: pay_values_<date>.xlsx (extractor.pay_values: every pay value with its checks,
for review) and <out>_held.xlsx (every line left out and why, fields emptied, inferred excludes).

Then (see cdp_push/README.md): push_to_cdp.py companies (dry run, review, --apply), then pay.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from . import pay_values
from . import report_library as rl
from .config import OUTPUT_DIR, PROJECT_ROOT
from .datapoints import fiscal_end_year
from .pay_roles_output import currency_code, fiscal_year_int

PUSH_DIR = PROJECT_ROOT / "cdp_push"
TEMPLATE = PUSH_DIR / "CDP_data.xlsx"
TAXONOMY = PUSH_DIR / "cdp_role_taxonomy.json"
DEFAULT_COMPANIES = PROJECT_ROOT.parent / "fy2025_pipeline_required.csv"

SCALE = {"thousands": Decimal(1000), "millions": Decimal(1_000_000)}
BOARD = {"board_chair", "board_vice_chair", "board_member", "board_aggregate", "employee_representative",
         "statutory_auditor", "deputy_board_member", "non_executive_director", "supervisory_board_member"}
EXECUTIVE_CODES = {"ceo", "deputy_ceo", "cfo", "other_executive"}
PART_YEAR = {"joined_in_year", "left_in_year", "joined_and_left"}
MONEY = {"base_salary": "comp_base_salary", "sti_paid": "comp_sti_actual", "lti_vested": "comp_lti_actual",
         "lti_granted": "lti_grant_value", "benefits": "benefits_value_total", "pension": "pension_contribution"}
BAD_TABLE = {"table_differs", "multi_column"}
KR = {"SE": "SEK", "NO": "NOK", "DK": "DKK", "IS": "ISK"}
OTHER_WORDS = (r"\b(other|others|remaining|rest|übrige|ubrige|andere|weitere|overige|altri|autres|restantes|resto|"
               r"otros|övriga|ovriga|øvrige|ovrige|muut)\b")
# controlling_owner as the datapoints run gives it -> the template's list
OWNER = {"corporate": "corporate", "none": "widely_held", "widely_held": "widely_held", "family": "family_founder",
         "family_founder": "family_founder", "individual": "family_founder", "founder": "family_founder",
         "state": "state", "private_equity": "private_equity", "venture_capital": "venture_capital",
         "institutional": "institutional", "foundation": "foundation", "members": "members",
         "cooperative": "members", "other": "unknown", "unknown": "unknown"}
# exchange names as the runs print them -> the template's MIC codes (Reference values sheet)
EXCHANGE = [(r"london", "XLON"), (r"milan|borsa italiana", "XMIL"), (r"\bbme\b|bolsas? y mercados|madrid", "XMAD"),
            (r"athens", "XATH"), (r"xetra", "XETR"), (r"frankfurt", "XFRA"), (r"\bsix\b|swiss", "XSWX"),
            (r"brussels", "XBRU"), (r"amsterdam", "XAMS"), (r"paris", "XPAR"), (r"lisbon", "XLIS"),
            (r"dublin|irish", "XMSM"), (r"wien|vienna", "XWBO"), (r"stockholm", "XSTO"), (r"helsinki", "XHEL"),
            (r"copenhagen", "XCSE"), (r"iceland", "XICE"), (r"oslo", "XOSL"), (r"warsaw", "XWAR"),
            (r"prague", "XPRA"), (r"budapest", "XBUD"), (r"new york|nyse", "XNYS"), (r"nasdaq.*(us|global)|^nasdaq$", "XNAS")]


def dec(v) -> Decimal | None:
    try:
        return None if v is None or v == "" else Decimal(str(v))
    except InvalidOperation:
        return None


def num(v, nd: int = 4):
    if v is None:
        return None
    f = float(v)
    return int(f) if f.is_integer() else round(f, nd)


def scale_of(text: str | None) -> Decimal | None:
    t = (text or "").casefold()
    if re.search(r"million|mio|\bmn\b|\bm\b|millones|miljoen", t):
        return Decimal(1_000_000)
    if re.search(r"thousand|000|\bk\b|tkr|tdkk|tnok|teur|tsek|miles|mille|duizend|tausend|tsd", t):
        return Decimal(1000)
    return None


def target_pct(value, basis, *, base, scale, target=None):
    """A target or maximum as a percent of base salary (push_to_cdp's conversion, plus
    months of salary)."""
    if value is None:
        return None
    if basis == "pct_of_base":
        return value
    if basis == "amount" and base and base > 0:
        return value * scale / base * 100
    if basis == "months_of_salary":
        return value / 12 * 100
    if basis == "pct_of_target" and target is not None:
        return (value * 100 if value < 10 else value) * target / 100
    return None


def exchange_mic(name: str | None) -> str | None:
    n = (name or "").strip().casefold()
    return next((mic for pat, mic in EXCHANGE if re.search(pat, n)), None) if n else None


def website(v: str | None) -> str | None:
    v = re.sub(r"^https?://", "", (v or "").strip(), flags=re.I)
    v = re.sub(r"^www\.", "", v, flags=re.I).split("/")[0]
    return v or None


def load_rules():
    sys.path.insert(0, str(PUSH_DIR))
    try:
        import cdp_rules  # noqa: PLC0415
    finally:
        sys.path.remove(str(PUSH_DIR))
    return cdp_rules


def load_fx(path: Path | None, year: int) -> dict[str, float] | None:
    if not path:
        return None
    with open(path, encoding="utf-8-sig") as f:
        return {r["currency_code"]: float(r["rate_to_usd"]) for r in csv.DictReader(f) if str(r["year"]) == str(year)}


def cdp_names(paths: list[Path]) -> dict[str, str]:
    """LEI -> company_name from earlier CDP_data workbooks (the names CDP holds)."""
    out: dict[str, str] = {}
    for p in paths:
        rows = list(load_workbook(p, read_only=True)["Companies"].iter_rows(values_only=True))
        head = [str(h) for h in rows[0]]
        for r in rows[1:]:
            d = dict(zip(head, r))
            name = str(d.get("company_name") or "")
            if name and not name.upper().startswith("EXAMPLE") and d.get("lei"):
                out[str(d["lei"]).strip().upper()] = name
    return out


def report_links(root: str | None) -> dict[str, str]:
    """Report file name -> a link a reviewer can open: the URL it came from (00_ADDITIONS.json),
    else its Drive link."""
    if not root:
        return {}
    try:
        lib = rl.ReportRetriever(root)
    except (OSError, ValueError):
        return {}
    out = {r.file_name: r.drive_link for r in lib.reports if r.drive_link}
    for d in rl.additions(root):
        if d.get("came_from", "").startswith("http"):
            out[d["file_name"]] = d["came_from"]
    return out


# ------------------------------------------------------------------ company data
def company_values(path: Path | None) -> tuple[dict[str, dict[str, dict]], dict[str, str]]:
    """company_id -> {data_point: row} from a datapoints CSV (company grain), values whose
    check is "Fail (hard)" left out; and company_id -> company_name."""
    if not path or not path.exists():
        return {}, {}
    failed = set()
    checks = path.with_name(path.stem + "_checks.csv")
    if checks.exists():
        with open(checks, encoding="utf-8-sig") as f:
            failed = {(r["company_id"], r["data_point"]) for r in csv.DictReader(f)
                      if r.get("status", "").startswith("Fail (hard)") and not r.get("role_row")}
    vals: dict[str, dict[str, dict]] = collections.defaultdict(dict)
    names = {}
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            names.setdefault(r["company_id"], r["company_name"])
            if r.get("grain") == "company" and r.get("value") and (r["company_id"], r["data_point"]) not in failed:
                vals[r["company_id"]][r["data_point"]] = r
    return vals, names


def voting_pct(owner: str | None, holders: str | None) -> float | None:
    if not owner or not holders:
        return None
    for part in holders.split(";"):
        if owner.casefold()[:12] in part.casefold():
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", part)
            if m:
                return float(m.group(1).replace(",", "."))
    return None


# ------------------------------------------------------------------ pay
class Pay:
    def __init__(self, year: int, taxonomy: dict[str, str], fx: dict[str, float] | None, links: dict[str, str],
                 blocked: dict[tuple[str, str], str] | None = None):
        self.year, self.taxonomy, self.fx, self.links = year, taxonomy, fx, links
        self.blocked = blocked or {}            # (pay_line_id, field) -> value check / outlier (pay_values)
        self.rules = load_rules() if fx is not None else None
        self.rows: list[dict] = []
        self.held: list[tuple] = []
        self.dropped: list[tuple] = []
        self.inferred: list[tuple] = []
        self.no_excludes: list[tuple] = []
        self.count = collections.Counter()
        self._dup: set = set()

    def company(self, d: dict, name: str) -> None:
        cid, cname, cc = d["company_id"], d.get("company_name", ""), d.get("country", "")
        year = fiscal_year_int(str(d.get("fiscal_year") or ""), str(d.get("period_end") or ""))
        lines = [it for it in d.get("lines", []) if not it["mapping"].get("excluded")]
        ceo_kind = next((("the CEO" if x["mapping"].get("role_detail") == "ceo" else "the Executive Chair")
                         for x in lines if x["mapping"].get("role_detail") in ("ceo", "executive_chair")
                         and x["line"].get("role_disclosure") == "individual"), None)
        for it in lines:
            self.line(it, cid, name, cc, year, ceo_kind, d)

    def line(self, it: dict, cid: str, name: str, cc: str, year, ceo_kind, d: dict) -> None:
        m, line, pid = it["mapping"], it["line"], it["pay_line_id"]
        rc, rd = m.get("role_code"), m.get("role_detail") or ""
        who = (name, rd, line.get("person_name") or line.get("printed_title") or "", pid)

        def hold(reason):
            self.held.append((reason, *who))

        if rc == "statutory_auditor":
            self.count["auditor (left out)"] += 1
            return
        if rc in BOARD or rd in BOARD:
            self.count["board (held until the board template)"] += 1
            return
        if year != self.year:
            return hold(f"fiscal year {year}, not {self.year}")
        agg = bool(line.get("is_aggregate"))
        excl = None
        if agg:
            hc = line.get("aggregate_headcount")
            if not hc or int(hc) < 2:
                return hold("aggregate without a headcount")
            if rc == "executive_team_aggregate":
                excl = self.excludes(line, ceo_kind, name, pid)
                if not excl:
                    return hold("executive aggregate without exclusions")
        else:
            if line.get("role_disclosure") != "individual":
                return hold("not an individual line (role without a name, or not disclosed)")
            if not m.get("cdp_role_id"):
                return hold("no CDP role id")
            if m.get("mapping_source") != "auto":
                return hold("role proposed by the AI, to be approved")
            if (rc in EXECUTIVE_CODES and (m.get("title_part_year")
                    or line.get("period_coverage") in PART_YEAR or rd.startswith("former_"))
                    and line.get("months_in_role") in (None, "")):
                return hold("part-year/former executive missing months in position")
        qc, tc = it.get("quote_check") or {}, it.get("table_check") or {}
        if (pid, "base_salary") in self.blocked:
            return hold(f"base salary: {self.blocked[(pid, 'base_salary')]}")
        emptied: set[str] = set()

        def cell(f):
            c = line.get(f)
            if not isinstance(c, dict) or c.get("value") is None:
                return None
            if qc.get(f) == "missing" or tc.get(f) in BAD_TABLE or (dec(c["value"]) or 0) < 0:
                return None
            if (pid, f) in self.blocked:
                if f not in emptied:
                    emptied.add(f)
                    self.dropped.append((who[0], who[2], f, c.get("value"), self.blocked[(pid, f)]))
                return None
            return c

        bc = cell("base_salary")
        if not bc:
            return hold("no clean base salary")
        cur = bc.get("currency_printed") or line.get("pay_currency") or ""
        cur = currency_code(cur) if cur else ""
        cur = KR.get(cc, cur) if cur == "KR" else cur
        if not re.fullmatch(r"[A-Z]{3}", cur) or (self.fx is not None and cur not in self.fx and cur != "USD"):
            return hold(f"currency '{cur}' not usable / no FX rate")
        full = {f: dec(c["value"]) * SCALE.get(c.get("unit"), Decimal(1)) for f in MONEY if (c := cell(f))}
        base = full.get("base_salary") or Decimal(0)
        if base <= 0:
            return hold("base salary is zero (CDP needs above 0)")
        bscale = SCALE.get(bc.get("unit"), Decimal(1))

        def tgt(f, t=None):
            c = cell(f)
            if not c:
                return None
            v = target_pct(dec(c["value"]), c.get("form") or "pct_of_base", base=base,
                           scale=scale_of(c.get("unit_printed")) or bscale, target=t)
            return v if v is not None and 0 <= v <= 1000 else None

        st = tgt("sti_target")
        sm = tgt("sti_max", st)
        lt = tgt("lti_target")
        lm = tgt("lti_max", lt)
        if agg and excl is None:
            excl = self.excludes(line, ceo_kind, name, pid)
        pages = d.get("chunk_pages") or {}
        pg = (pages.get(str(bc.get("chunk_id"))) or [""])[0]
        fname = Path(it.get("source_path") or d.get("source_file") or "").name
        link = self.links.get(fname) or fname
        row = {"reporting_year": year, "company_name": name, "location_country": cc,
               "role_title_internal": "MGMT" if agg else (line.get("printed_title") or ""),
               "role_title_generic": None if agg else self.taxonomy.get(m.get("cdp_role_id") or ""),
               "currency_code": cur, "units": "units", "comp_base_salary": num(base),
               **{MONEY[f]: num(full.get(f)) for f in MONEY if f != "base_salary"},
               "comp_sti_target": num(st, 2), "comp_sti_max": num(sm, 2),
               "comp_lti_target": num(lt, 2), "comp_lti_max": num(lm, 2),
               "is_aggregated": agg, "aggregate_headcount": int(line["aggregate_headcount"]) if agg else None,
               "aggregate_excludes": excl, "months_in_position": line.get("months_in_role") or None,
               "data_provenance": "Public", "source": f"{link}#page={pg} (p. {pg})" if pg else link}
        for k in ("comp_sti_target", "comp_sti_max", "comp_lti_target", "comp_lti_max"):
            row[k + "_basis"] = "pct_of_base" if row[k] is not None else None
        if self.rules is not None and not self.cdp_rules(row, who):
            return
        row["_person_name"] = line.get("person_name") or ""
        k = (name, row["role_title_internal"], row["comp_base_salary"], row["_person_name"])
        if k in self._dup:
            self.count["exact duplicate"] += 1
            return
        self._dup.add(k)
        self.rows.append(row)

    def excludes(self, line, ceo_kind, name, pid) -> str | None:
        excl = line.get("aggregate_excludes") or None
        if excl:
            return excl
        t = f"{line.get('printed_title') or ''} {line.get('row_label') or ''}".strip()
        if re.search(r"\b(excl\w*|except|ex)\.?\s+(the\s+)?(ceo|chief executive|chair\w*|president)", t, re.I):
            self.inferred.append((name, t[:80], "the CEO", "stated in the title"))
            return "the CEO"
        if re.search(OTHER_WORDS, t, re.I):
            excl = ceo_kind or "members reported individually"
            self.inferred.append((name, t[:80], excl, "title says 'other members'"))
            return excl
        self.no_excludes.append((name, t[:80], pid))
        return None

    def cdp_rules(self, row: dict, who: tuple) -> bool:
        """CDP's rules as push_to_cdp applies them: empty an optional field that trips one,
        hold the row when its base salary, year, currency or grouping does."""
        chk = {**row, "fx_rate_to_usd": 1.0 if row["currency_code"] == "USD" else self.fx[row["currency_code"]]}
        for _ in range(3):
            found = self.rules.anomalies(chk) + self.rules.business_rules(chk)[0]
            bad = {a.split(":")[0].split(" ")[0] for a in found}
            if not bad or bad & {"comp_base_salary", "reporting_year", "currency_code", "aggregate"}:
                break
            for o in bad:
                if row.get(o) is not None:
                    self.dropped.append((who[0], who[2], o, row[o], "; ".join(found)[:200]))
                    row[o] = chk[o] = None
                    if o + "_basis" in row:
                        row[o + "_basis"] = chk[o + "_basis"] = None
        found = self.rules.anomalies(chk) + self.rules.business_rules(chk)[0]
        if found:
            self.held.append(("CDP rule: " + "; ".join(found)[:150], *who))
            return False
        return True


# ------------------------------------------------------------------ build
def build(pay_runs: list[Path], datapoints: Path | None, companies_csv: Path | None, names_from: list[Path],
          fx_csv: Path | None, year: int, out: Path, references: list[Path] | None = None) -> dict:
    listed = {}
    if companies_csv and companies_csv.exists():
        if companies_csv.suffix.lower() in (".xlsx", ".xlsm"):
            ws = load_workbook(companies_csv, read_only=True, data_only=True)["Companies"]
            rows = ws.iter_rows(values_only=True)
            head = list(next(rows))
            listed = {r["company_id"]: r for values in rows
                      if (r := dict(zip(head, values))).get("company_id")}
        else:
            with open(companies_csv, encoding="utf-8-sig") as f:
                listed = {r["company_id"]: r for r in csv.DictReader(f)}
    vals, dp_names = company_values(datapoints)
    names = cdp_names(names_from)
    with open(TAXONOMY, encoding="utf-8") as f:
        taxonomy = {e["id"]: e["name"] for e in json.load(f)["entries"]}
    fx = load_fx(fx_csv, year)
    # every pay value, checked (pay_values): the review workbook, and what stays out of CDP
    docs = pay_values.load_docs(pay_runs)
    reference = None
    if references:
        from .pay_ranges import Reference
        reference = Reference(references, fx_csv)
    checked, stats, zeros = pay_values.check(docs, year, reference)
    values_file = out.with_name(out.name.replace("CDP_data", "pay_values", 1) if "CDP_data" in out.name
                                else out.stem + "_pay_values.xlsx")
    pay_values.write(values_file, checked, stats, zeros)
    pay = Pay(year, taxonomy, fx, report_links(rl.default_root()), pay_values.blocking(checked))

    def lei_of(cid):
        return ((vals.get(cid, {}).get("lei") or {}).get("value") or (listed.get(cid) or {}).get("lei") or "").strip().upper()

    def name_of(cid, fallback):
        return names.get(lei_of(cid)) or (vals.get(cid, {}).get("legal_name") or {}).get("value") or fallback

    used: dict[str, str] = {}
    pay_country = {cid: d.get("country") for cid, d in docs.items()}
    for cid, d in docs.items():
        name = name_of(cid, d.get("company_name") or cid)
        before = len(pay.rows)
        pay.company(d, name)
        if len(pay.rows) > before:
            used[cid] = name

    fin, own = [], []
    for cid, v in vals.items():
        g = lambda k: (v.get(k) or {}).get("value")  # noqa: E731
        fy = fiscal_end_year(g("fiscal_year") or "") or fiscal_year_int(None, g("fiscal_year_end") or "")
        if fy != year:
            continue
        name = name_of(cid, dp_names.get(cid, cid))
        rev, ta, hc = dec(g("revenue")), dec(g("total_assets")), dec(g("headcount"))
        cur = (v.get("revenue") or v.get("total_assets") or {}).get("unit") or g("reporting_currency")
        if (rev or ta or hc) and cur and re.fullmatch(r"[A-Z]{3}", cur):
            fin.append({"company_name": name, "fiscal_year": fy, "currency": cur,
                        "revenue_m": num(rev / 1_000_000, 3) if rev else None,
                        "total_assets_m": num(ta / 1_000_000, 3) if ta else None,
                        "employees": int(hc) if hc else None,
                        "source": (v.get("revenue") or v.get("total_assets") or v.get("headcount"))["endpoint"]})
            used.setdefault(cid, name)
        owner = OWNER.get((g("controlling_owner") or "").strip().lower())
        if owner:
            own.append({"company_name": name, "year": fy, "controlling_owner": owner,
                        "owner_name": g("controlling_owner_name") if owner not in ("widely_held", "unknown") else None,
                        "voting_pct": voting_pct(g("controlling_owner_name"), g("largest_holders")),
                        "has_pe_stake": True if (g("pe_stake_5pct") or "").lower() == "yes" else None,
                        "source": v["controlling_owner"]["endpoint"]})
            used.setdefault(cid, name)

    for cid in vals:
        used.setdefault(cid, name_of(cid, dp_names.get(cid, cid)))
    comp, seen, alias = [], {}, {}
    for cid, name in sorted(used.items(), key=lambda x: x[1]):
        v, lst = vals.get(cid, {}), listed.get(cid, {})
        g = lambda k: (v.get(k) or {}).get("value")  # noqa: E731
        isin = g("isin") or lst.get("isin")
        row = {"company_name": name,
               "country_code": (g("country_code") or lst.get("country") or pay_country.get(cid) or "").upper() or None,
                     "lei": lei_of(cid) or None, "isin": isin.replace(",", ";").replace(" ", "") if isin else None,
                     "business_id": g("business_id") or lst.get("business_id") or None, "website": website(g("website")),
                     "hq_city": g("head_office_city"), "exchange_primary": exchange_mic(g("exchange")),
                     "ticker": g("ticker"), "company_type": {"listed": "listed", "unlisted": "private"}.get(g("listing_status") or "", "listed"),
                     "source": (v.get("lei") or v.get("isin") or {}).get("endpoint") or "fy2025_pipeline_required list"}
        keys = [k for k in (row["lei"] and ("lei", row["lei"]), ("name", rl.norm_name(name))) if k]
        old = next((seen[k] for k in keys if k in seen), None)
        if old is None:
            comp.append(row)
            old = row
        else:       # the same company under another id: fill the blanks of the first row
            for k, val in row.items():
                if old.get(k) in (None, "") and val not in (None, ""):
                    old[k] = val
        for k in keys:
            seen.setdefault(k, old)
        alias[name] = old["company_name"]
    # every sheet names a company as its Companies row does
    for r in (*pay.rows, *fin, *own):
        r["company_name"] = alias.get(r["company_name"], r["company_name"])
    # one row per company and year (Financials, Ownership); a pay line read under two ids once
    fin = list({(r["company_name"], r["fiscal_year"]): r for r in reversed(fin)}.values())[::-1]
    own = list({(r["company_name"], r["year"]): r for r in reversed(own)}.values())[::-1]
    n = len(pay.rows)
    pay.rows = list({(r["company_name"], r["role_title_internal"], r["comp_base_salary"],
                      r["_person_name"]): r
                     for r in reversed(pay.rows)}.values())[::-1]
    pay.count["same line under two company ids"] += n - len(pay.rows)

    wb = load_workbook(TEMPLATE)
    for sh, rows in (("Companies", comp), ("Financials", fin), ("Ownership", own), ("Pay", pay.rows)):
        ws = wb[sh]
        if ws.max_row > 1:
            ws.delete_rows(2, ws.max_row)
        head = [str(c.value) for c in ws[1]]
        for r in rows:
            ws.append([r.get(h) for h in head])
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)

    held = out.with_name(out.stem + "_held.xlsx")
    hw = Workbook()
    sheets = [("Held pay lines", ["reason", "company", "role", "person / title", "pay_line_id"], sorted(pay.held)),
              ("Summary", ["what", "lines"], collections.Counter(h[0].split(":")[0] for h in pay.held).most_common()
               + list(pay.count.items())),
              ("Fields emptied", ["company", "person / title", "field", "value", "why"], pay.dropped),
              ("Excludes inferred", ["company", "printed title", "aggregate_excludes", "why"], pay.inferred),
              ("Totals without excludes", ["company", "printed title", "pay_line_id"], pay.no_excludes)]
    hw.remove(hw.active)
    for title, head, rows in sheets:
        ws = hw.create_sheet(title)
        ws.append(head)
        for r in rows:
            ws.append(list(r))
        for c in ws[1]:
            c.font = Font(bold=True)
        ws.column_dimensions["A"].width = 55
        ws.column_dimensions["B"].width = 36
    hw.save(held)
    return {"out": out, "held_file": held, "values_file": values_file, "values": len(checked),
            "value_checks": int((checked["Value check"] != "").sum()) if len(checked) else 0,
            "outliers": int((checked["Outlier"] != "").sum()) if len(checked) else 0,
            "pay_rows": len(pay.rows),
            "aggregated": sum(bool(r["is_aggregated"]) for r in pay.rows), "companies": len(comp),
            "financials": len(fin), "ownership": len(own), "held": len(pay.held), "fields_emptied": len(pay.dropped),
            "cdp_rules": fx is not None, "counts": dict(pay.count)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="The runs' results as CDP's Excel template (cdp_push/CDP_data.xlsx).")
    p.add_argument("--pay-run", action="append", default=[], metavar="RUN_ID",
                   help="a pay_roles run id or folder (repeatable; a later run wins for a company)")
    p.add_argument("--datapoints", type=Path, default=OUTPUT_DIR / "fy2025_runs_datapoints.csv",
                   help="the combined datapoints CSV (company data, financials, ownership)")
    p.add_argument("--companies", type=Path, default=DEFAULT_COMPANIES, help="the company list (LEI, ISIN fallback)")
    p.add_argument("--names-from", type=Path, action="append", default=[],
                   help="an earlier CDP_data.xlsx whose Companies sheet has CDP's names (repeatable)")
    p.add_argument("--fx", type=Path, help="CSV currency_code,year,rate_to_usd: apply CDP's rules here")
    p.add_argument("--reference", type=Path, action="append", default=[],
                   help="a CDP_data workbook already pushed: values far outside their role's range there are kept "
                        "out (extractor.pay_ranges; needs --fx; repeatable)")
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--out", type=Path, default=OUTPUT_DIR / "cdp" / f"CDP_data_{dt.date.today():%Y%m%d}.xlsx")
    a = p.parse_args(argv)
    if not a.pay_run and not a.datapoints.is_file():
        p.error("give at least one --pay-run or an existing --datapoints CSV")
    runs = [Path(r) if Path(r).is_dir() else OUTPUT_DIR / "pay_roles" / r for r in a.pay_run]
    missing = [str(r) for r in runs if not (r / "companies").is_dir()]
    if missing:
        p.error(f"not a pay_roles run: {', '.join(missing)}")
    if a.reference and not a.fx:
        p.error("--reference needs --fx")
    s = build(runs, a.datapoints, a.companies, a.names_from, a.fx, a.year, a.out, a.reference)
    print(f"Pay: {s['pay_rows']} rows ({s['aggregated']} group lines); held {s['held']}; "
          f"fields emptied {s['fields_emptied']}" + ("" if s["cdp_rules"] else " (no --fx: CDP rules not applied here)"))
    print(f"Companies {s['companies']}, Financials {s['financials']}, Ownership {s['ownership']}")
    print(f"{s['counts']}")
    print(f"Pay values: {s['values']}, value checks {s['value_checks']}, outliers {s['outliers']} (kept out)")
    print(f"wrote {s['out']}\n      {s['held_file']}\n      {s['values_file']}")
    print("next: python cdp_push/push_to_cdp.py companies --file <that file> --project ... --dataset ...  (dry run)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
