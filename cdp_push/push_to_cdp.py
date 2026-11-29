"""Push the Excel company and pay sheets into CDP, the way CDP's own loaders write them.

    python push_to_cdp.py companies --file CDP_companies.xlsx --project P --dataset D
    python push_to_cdp.py pay       --file CDP_pay.xlsx       --project P --dataset D --uploaded-by EMAIL

Every run is a DRY RUN unless `--apply` is given: it reads CDP, checks every row, and writes
a plan file (one JSON line per row, then a summary with `run_id` and `plan_hash`). Nothing is
written to CDP. After reviewing the plan, the same command with
`--apply --run-id <run_id> --plan-hash <plan_hash>` makes the plan again and writes it only
if it is exactly the plan reviewed (else nothing is written).

COMPANIES (sheets `Companies` and `Financials`), in CDP's company tables:
- which CDP company: the `company_id` given (must be live; a merge is followed), else the
  one live company the LEI / ISINs name in `ref_company_identifiers`, else the one live
  company whose `normalized_name` or alias is the name; else a NEW company with CDP's id
  rule (slug of the normalized name + sha256[:8]). A name close to an existing company's
  (accents, punctuation, legal suffixes ignored) is held for review, not created, unless
  its Excel row is given with `--create-anyway`.
- `dim_companies`: a new company gets a row; an existing one is only FILLED (a column CDP
  already holds is never changed).
- `ref_company_identifiers`: LEI and ISINs CDP does not hold yet, inserted only; a pair
  held by two live companies is marked `held_reason` (CDP's hold rule).
- `ref_company_financials`: revenue / total assets in millions, fte, per company-year;
  inserted only, and only for years CDP holds no row for.
- `ref_company_ownership` (sheet `Ownership`): per company-year, the controlling owner (type
  of the holder with >= 20% of the votes, else widely_held), CDP's legacy ownership_type,
  listing status, `method = extracted`; only years CDP names no controlling owner for.

PAY (sheet `Pay`), into CDP's `uploads_staging` and `upload_metadata` as one upload with
status `staged`, exactly where an upload through CDP's API lands. It reaches production
only when an approver who is NOT the uploader promotes it in CDP. A row is staged only if:
its company is live in CDP under exactly that name (load companies first); it has base
salary > 0, currency and year; CDP has an FX rate for the currency and year; and CDP's
anomaly and row rules (cdp_rules.py, ported from CDP) pass. A row an earlier upload of this
script already holds (any status but failed) is not staged again.

Needs: Python 3.10+, `pip install -r requirements.txt`, and Application Default Credentials
(`gcloud auth application-default login`) of an account that can read the CDP dataset and,
for --apply, write those tables.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import secrets
import sys
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping

import cdp_roles
import cdp_rules

SOURCE = "allshares_excel"
SCHEMA_VERSION = "3.3.0"                    # CDP shared/schema_contract.json
UPLOAD_NAMESPACE = uuid.UUID("8b1d6c2e-4f5a-4e0b-9c7d-3a2f1e6b5d40")
MONEY = Decimal("0.01")
EXAMPLE = "EXAMPLE"                         # the templates' example rows start with it


class Refused(RuntimeError):
    """Nothing was written."""


# =========================================================================== CDP's rules

def normalized_name(name: str | None) -> str:
    """CDP's normalize_company_name: lower case, trimmed, whitespace runs as one space."""
    return re.sub(r"\s+", " ", (name or "").lower().strip())


def company_id_for(name: str) -> str:
    """CDP's id for a new company (CompanyMappingService.generate_company_id)."""
    norm = normalized_name(name)
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    if len(slug) > 30:
        slug = slug[:30].rstrip("-")
    return f"{slug}-{hashlib.sha256(norm.encode('utf-8')).hexdigest()[:8]}"


_LEGAL = frozenset({
    "ab", "aktiebolag", "hb", "kb", "kommanditbolag", "as", "asa", "ans", "da", "nuf",
    "aps", "oy", "oyj", "abp", "osk", "hf", "ehf", "sf", "ohf", "ltd", "limited", "plc",
    "inc", "incorporated", "corp", "corporation", "gmbh", "ag", "sa", "nv", "bv", "se",
    "sas", "sarl", "spa", "sl", "kgaa", "kg", "co", "socimi", "sab", "ae", "sgps", "srl",
    "aktiengesellschaft", "kommanditgesellschaft", "gesellschaft", "naamloze", "vennootschap",
    "societe", "anonyme", "sociedad", "anonima", "sociedade", "company", "public", "holdings"})
_SHARE_NOISE = frozenset({
    "na", "nam", "namen", "inh", "inhaber", "vz", "vzo", "st", "stamm", "on", "reg",
    "registered", "shares", "share", "bearer", "br", "cl", "class", "ord", "ordinary",
    "pref", "adr", "units", "eo", "dl", "sf"})


def loose_name(name: str | None) -> str:
    """A name with accents, punctuation, share-class noise and legal suffixes removed, to
    find a near-duplicate before creating a company."""
    if not name:
        return ""
    text = name.lower()
    for a, b in (("ø", "o"), ("æ", "ae"), ("œ", "oe"), ("ß", "ss"), ("ł", "l"), ("đ", "d"),
                 ("þ", "th"), ("ð", "d")):
        text = text.replace(a, b)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    while len(words) > 1 and (words[-1] in _LEGAL or words[-1] in _SHARE_NOISE
                              or len(words[-1]) == 1):
        words.pop()
    return " ".join(words)


def near_names(loose: Mapping[str, list[tuple[str, str]]], key: str) -> list[tuple[str, str]]:
    if not key:
        return []
    hits = list(loose.get(key, []))
    words = key.split()
    if len(words) >= 2:
        hits += [h for k, hs in loose.items() if k != key and k.startswith(key + " ") for h in hs]
        if len(words[-1]) >= 4:
            for k, hs in loose.items():
                kw = k.split()
                if (k != key and len(kw) == len(words) and kw[:-1] == words[:-1]
                        and kw[-1].startswith(words[-1])):
                    hits += hs
    return hits


_SPANISH_CIF = re.compile(r"[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]")


def business_id(value: str | None, country: str | None) -> str | None:
    """The register number in the form Allshares keeps: CH CHE-123.456.789; BE 10 digits;
    DE HRB/HRA left out; ES the CIF only; others as given."""
    if not value:
        return None
    text = value.strip()
    digits = re.sub(r"\D", "", text)
    if (country == "CH" or text.upper().startswith("CHE")) and len(digits) == 9:
        return f"CHE-{digits[:3]}.{digits[3:6]}.{digits[6:]}"
    if country == "BE":
        return digits.zfill(10) if 9 <= len(digits) <= 10 else None
    if country == "DE" and re.match(r"\s*(HRB|HRA|GNR|PR|VR)\s*\d", text.upper()):
        return None
    if country == "ES":
        cif = re.sub(r"[\s.\-]", "", text.upper())
        return cif if _SPANISH_CIF.fullmatch(cif) else None
    return text


# Currencies as reports print them: ISO 4217, or None when unsure ("$", "kr").
_CURRENCY_WORDS = {
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "us$": "USD", "usd": "USD",
    "us dollar": "USD", "us dollars": "USD", "£": "GBP", "gbp": "GBP", "pound sterling": "GBP",
    "chf": "CHF", "sfr": "CHF", "sfr.": "CHF", "fr.": "CHF", "swiss franc": "CHF",
    "swiss francs": "CHF", "sek": "SEK", "nok": "NOK", "dkk": "DKK", "$": None, "kr": None,
    "kr.": None}


def iso_currency(printed: str | None) -> str | None:
    if not printed:
        return None
    s = " ".join(printed.strip().lower().split())
    if s in _CURRENCY_WORDS:
        return _CURRENCY_WORDS[s]
    return s.upper() if re.fullmatch(r"[a-z]{3}", s) else None


_SHARE_LINE = re.compile(r"\bO\.\s?N\.|\b(?:VNA|NA|INH|VZO|NAM|NAMENS-?AKTIEN)\b(?:\s|$)")


def share_line(name: str) -> bool:
    """A security's line rather than the company's name: "BIJOU BRIGITTE O.N."."""
    return bool(_SHARE_LINE.search(name.upper()))


def bare_label(name: str) -> bool:
    """An upper-case label with no legal form: "QEV", "HIDONG ESTATE"."""
    words = re.sub(r"[^a-z0-9]+", " ", name.lower()).split()
    return name.isupper() and not any(w in _LEGAL for w in words)


def _alnum_digits(s: str) -> str:
    return "".join(str(int(c, 36)) for c in s)


def lei_ok(lei: str) -> bool:
    """ISO 17442: 20 characters, mod 97 of the digits = 1."""
    return bool(re.fullmatch(r"[A-Z0-9]{18}[0-9]{2}", lei)) and int(_alnum_digits(lei)) % 97 == 1


def isin_ok(isin: str) -> bool:
    """ISO 6166: 2 letters, 9 characters, a Luhn check digit."""
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin):
        return False
    digits = _alnum_digits(isin[:-1])
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 == 0 else 1)
        total += d // 10 + d % 10
    return (10 - total % 10) % 10 == int(isin[-1])


# =========================================================================== Excel

def text(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


def number(v: Any) -> Decimal | None:
    """A number as typed: 1234567, 1234567.5, "1,234,567" or "1 234 567"."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise ValueError("not a number")
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    s = re.sub(r"[\s,'’]", "", str(v))
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(f"not a number: {v!r}") from None


def boolean(v: Any) -> bool | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "yes", "y", "1", "1.0"):
        return True
    if s in ("false", "no", "n", "0", "0.0"):
        return False
    raise ValueError(f"not TRUE/FALSE: {v!r}")


def read_sheet(path: str, sheet: str, required: bool = True) -> list[dict[str, Any]]:
    """The sheet's rows as dicts by header, each with `_row` (its Excel row number); empty
    rows and the templates' EXAMPLE rows left out."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if sheet not in wb.sheetnames:
        if required:
            raise Refused(f"{path}: no sheet {sheet!r} (has {wb.sheetnames})")
        return []
    rows = wb[sheet].iter_rows(values_only=True)
    header = [text(h) for h in next(rows, [])]
    out = []
    for n, values in enumerate(rows, start=2):
        if all(text(v) is None for v in values):
            continue
        row = {h: v for h, v in zip(header, values) if h}
        if any(str(text(v) or "").upper().startswith(EXAMPLE) for v in row.values()):
            continue
        out.append({"_row": n, **row})
    return out


def file_sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# =========================================================================== CDP access

class Cdp:
    """CDP's dataset: the reads this script needs, and its writes (guarded to the tables
    it may write)."""

    WRITES = ("dim_companies", "ref_company_identifiers", "ref_company_financials",
              "ref_company_ownership", "uploads_staging", "upload_metadata")

    def __init__(self, project: str, dataset: str, location: str):
        from google.cloud import bigquery
        self.bq = bigquery
        self.client = bigquery.Client(project=project, location=location)
        self.project, self.dataset, self.location = project, dataset, location

    def ref(self, table: str) -> str:
        return f"`{self.project}.{self.dataset}.{table}`"

    def _param(self, name: str, value: Any):
        if isinstance(value, (list, tuple, set)):
            return self.bq.ArrayQueryParameter(name, "STRING", sorted(value))
        kind = "INT64" if isinstance(value, int) else "STRING"
        return self.bq.ScalarQueryParameter(name, kind, value)

    def query(self, sql: str, params: Mapping[str, Any] | None = None) -> list[dict]:
        if re.search(r"\b(INSERT|UPDATE|DELETE|MERGE|CREATE|DROP|TRUNCATE|ALTER)\b", sql, re.I):
            raise Refused("a read query may not write")
        cfg = self.bq.QueryJobConfig(
            query_parameters=[self._param(n, v) for n, v in (params or {}).items()])
        return [dict(r.items()) for r in
                self.client.query(sql, job_config=cfg, location=self.location).result()]

    # ---- reads
    def companies(self, ids: Iterable[str]) -> dict[str, dict]:
        """These companies' rows (live or merged), and the companies they were merged into."""
        out: dict[str, dict] = {}
        want = set(i for i in ids if i)
        for _ in range(3):
            want -= set(out)
            if not want:
                break
            for r in self.query(f"SELECT * FROM {self.ref('dim_companies')} "
                                "WHERE company_id IN UNNEST(@ids)", {"ids": want}):
                out[r["company_id"]] = r
            want = {r["merged_into"] for r in out.values() if r.get("merged_into")}
        return out

    def by_identifiers(self, values: Iterable[str]) -> dict[tuple[str, str], set[str]]:
        vals = {v.upper() for v in values if v}
        out: dict[tuple[str, str], set[str]] = {}
        if vals:
            for r in self.query(
                    f"SELECT company_id, id_type, UPPER(id_value) AS v "
                    f"FROM {self.ref('ref_company_identifiers')} WHERE id_type IN ('lei','isin') "
                    "AND held_reason IS NULL AND UPPER(id_value) IN UNNEST(@v)", {"v": vals}):
                out.setdefault((r["id_type"], r["v"]), set()).add(r["company_id"])
        return out

    def live_names(self) -> list[dict]:
        """Every live company: id, name, normalized name and aliases (JSON text)."""
        return self.query(f"SELECT company_id, company_name, normalized_name, sector_primary, "
                          f"country_code, TO_JSON_STRING(aliases) AS aliases "
                          f"FROM {self.ref('dim_companies')} WHERE merged_into IS NULL")

    def held_identifiers(self, ids: Iterable[str]) -> set[tuple[str, str, str]]:
        ids = set(ids)
        return {(r["company_id"], r["id_type"], str(r["id_value"]).upper()) for r in (self.query(
            f"SELECT company_id, id_type, id_value FROM {self.ref('ref_company_identifiers')} "
            "WHERE company_id IN UNNEST(@ids)", {"ids": ids}) if ids else [])}

    def held_years(self, ids: Iterable[str]) -> set[tuple[str, int]]:
        ids, out = set(ids), set()
        for r in (self.query(f"SELECT company_id, year, fiscal_year "
                             f"FROM {self.ref('ref_company_financials')} "
                             "WHERE company_id IN UNNEST(@ids)", {"ids": ids}) if ids else []):
            out |= {(r["company_id"], int(y)) for y in (r.get("year"), r.get("fiscal_year"))
                    if y is not None}
        return out

    def held_owners(self, ids: Iterable[str]) -> set[tuple[str, int]]:
        """(company, year) rows of ref_company_ownership that already name a controlling owner."""
        ids = set(ids)
        return {(r["company_id"], int(r["year"])) for r in (self.query(
            f"SELECT company_id, year FROM {self.ref('ref_company_ownership')} "
            "WHERE company_id IN UNNEST(@ids) AND controlling_owner IS NOT NULL",
            {"ids": ids}) if ids else []) if r.get("year") is not None}

    def fx(self, codes: Iterable[str]) -> dict[tuple[str, int], Decimal]:
        codes = set(codes) - {"USD"}
        return {(r["currency_code"], int(r["year"])): Decimal(str(r["rate_to_usd"]))
                for r in (self.query(f"SELECT currency_code, year, rate_to_usd "
                                     f"FROM {self.ref('fx_rates_yearly')} "
                                     "WHERE currency_code IN UNNEST(@c)", {"c": codes})
                          if codes else [])}

    def staged_hashes(self, hashes: Iterable[str]) -> dict[str, str]:
        """row hash -> upload id, of rows an earlier upload of this script holds."""
        hashes = set(hashes)
        return {r["k"]: r["upload_id"] for r in (self.query(
            f"SELECT k, m.upload_id FROM {self.ref('upload_metadata')} m, "
            "UNNEST(JSON_VALUE_ARRAY(m.extra_metadata, '$.line_hashes')) AS k "
            "WHERE JSON_VALUE(m.extra_metadata, '$.source') = @source "
            "AND m.status != 'failed' AND k IN UNNEST(@h)",
            {"source": SOURCE, "h": hashes}) if hashes else [])}

    def upload_exists(self, upload_id: str) -> bool:
        return bool(self.query(f"SELECT upload_id FROM {self.ref('upload_metadata')} "
                               "WHERE upload_id = @u", {"u": upload_id}))

    # ---- writes
    _TARGET = re.compile(r"\b(?:MERGE|INSERT\s+INTO|DELETE\s+FROM|UPDATE)\s+`([^`]+)`", re.I)

    def write(self, table: str, sql: str, params: Mapping[str, Any]) -> int | None:
        targets = set(self._TARGET.findall(sql))
        if table not in self.WRITES or targets != {f"{self.project}.{self.dataset}.{table}"}:
            raise Refused(f"a {table} write may write only {table}: {sorted(targets)}")
        cfg = self.bq.QueryJobConfig(
            query_parameters=[self._param(n, v) for n, v in params.items()])
        job = self.client.query(sql, job_config=cfg, location=self.location)
        job.result()
        return getattr(job, "num_dml_affected_rows", None)

    def append(self, table: str, rows: list[dict]) -> None:
        if table not in ("uploads_staging", "upload_metadata"):
            raise Refused(f"{table}: only staging and metadata take appends")
        cfg = self.bq.LoadJobConfig(
            source_format=self.bq.SourceFormat.NEWLINE_DELIMITED_JSON,
            write_disposition=self.bq.WriteDisposition.WRITE_APPEND,
            create_disposition=self.bq.CreateDisposition.CREATE_NEVER)
        body = [{k: _json_value(v) for k, v in r.items()} for r in rows]
        self.client.load_table_from_json(body, f"{self.project}.{self.dataset}.{table}",
                                         job_config=cfg, location=self.location).result()


def _json_value(v: Any) -> Any:
    if isinstance(v, Decimal):
        return format(v, "f")
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return v


# =========================================================================== plans

def plan_line(obj: Mapping[str, Any]) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=_json_value) + "\n"


@dataclass
class Plan:
    kind: str                                   # companies | pay
    run_id: str
    lines: list[dict[str, Any]] = field(default_factory=list)
    counts: dict[str, Any] = field(default_factory=dict)

    def body(self) -> str:
        return "".join(plan_line(x) for x in self.lines)

    @property
    def plan_hash(self) -> str:
        """sha256 of the plan file's lines before the summary: `head -n -1 plan | sha256sum`."""
        return hashlib.sha256(self.body().encode("utf-8")).hexdigest()

    def summary(self, applied: bool) -> dict[str, Any]:
        return {"kind": "summary", "plan": self.kind, "run_id": self.run_id,
                "plan_hash": self.plan_hash, "applied": applied, **self.counts}

    def save(self, path: str, applied: bool) -> None:
        Path(path).write_text(self.body() + plan_line(self.summary(applied)), encoding="utf-8")


def new_run_id(kind: str) -> str:
    return f"xl{kind[:2]}-{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"


def tally(lines: Iterable[Mapping[str, Any]], key: str = "action") -> dict[str, int]:
    out: dict[str, int] = {}
    for x in lines:
        out[x[key]] = out.get(x[key], 0) + 1
    return dict(sorted(out.items()))


# =========================================================================== companies

DIM_FILL = ("country_code", "lei", "business_id", "sector_primary", "listing_status",
            "ticker_primary", "exchange_primary", "hq_city", "headcount")
LISTING = {"listed": "public", "private": "private", "other": None, None: None}


@dataclass
class CompanyLine:
    row: int
    name: str | None
    action: str                                 # create | fill | skip
    reason: str = ""
    cdp_company_id: str | None = None
    fills: dict[str, Any] = field(default_factory=dict)
    company: dict[str, Any] = field(default_factory=dict)
    identifiers: list[dict[str, Any]] = field(default_factory=list)
    financials: list[dict[str, Any]] = field(default_factory=list)
    ownership: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# ref_company_ownership, as the pipeline writes it (cdp_companies.ownership_rows):
# controlling_owner = the type of the holder with >= 20% of the votes, else widely_held;
# ownership_type = CDP's legacy label for it; method = extracted.
OWNERS = ("private_equity", "venture_capital", "family_founder", "foundation", "state",
          "corporate", "institutional", "members", "widely_held", "unknown")
_OWNER_WORDS = (("private equity", "private_equity"), ("venture", "venture_capital"),
                ("famil", "family_founder"), ("founder", "family_founder"),
                ("individual", "family_founder"), ("foundation", "foundation"),
                ("state", "state"), ("government", "state"), ("sovereign", "state"),
                ("cooperative", "members"), ("mutual", "members"), ("member", "members"),
                ("institution", "institutional"), ("pension", "institutional"),
                ("fund", "institutional"), ("asset manag", "institutional"),
                ("corporat", "corporate"), ("company", "corporate"), ("industrial", "corporate"),
                ("widely", "widely_held"), ("dispersed", "widely_held"), ("free float", "widely_held"))
_LEGACY = {"private_equity": "pe_backed", "venture_capital": "vc_backed",
           "family_founder": "family_owned", "foundation": "family_owned",
           "state": "state_owned", "corporate": "holding_company",
           "institutional": "institutional_owned", "members": "mutual_owned"}


def controlling_owner(value: str | None) -> str | None:
    """CDP's controlling_owner for what was typed: one of OWNERS, or the pipeline's words."""
    s = (value or "").strip().lower().replace("-", " ")
    if not s:
        return None
    if s.replace(" ", "_") in OWNERS:
        return s.replace(" ", "_")
    return next((owner for word, owner in _OWNER_WORDS if word in s), None)


def ownership_type(owner: str, listed: str | None) -> str | None:
    """CDP's legacy ownership_type (OWNERSHIP_TYPE_ENUM)."""
    if owner in _LEGACY:
        return _LEGACY[owner]
    if owner == "widely_held":
        return "listed" if listed == "listed" else "other"
    return "unknown" if owner == "unknown" else None


def _company_fields(r: Mapping[str, Any]) -> tuple[dict[str, Any], list[str], list[str], list[str]]:
    """(fields, ISINs, errors, warnings) of one Companies row."""
    errors, warnings = [], []
    name = text(r.get("company_name"))
    country = (text(r.get("country_code")) or "").upper()
    country = "GB" if country == "UK" else country
    if not name:
        errors.append("company_name is empty")
    if not re.fullmatch(r"[A-Z]{2}", country):
        errors.append(f"country_code {country or 'empty'} is not ISO alpha-2")
    lei = (text(r.get("lei")) or "").upper() or None
    if lei and not lei_ok(lei):
        errors.append(f"lei {lei} fails its check digits")
    isins = [i.strip().upper() for i in re.split(r"[;,\s]+", text(r.get("isin")) or "") if i.strip()]
    for i in isins:
        if not isin_ok(i):
            errors.append(f"isin {i} fails its check digit")
    ctype = (text(r.get("company_type")) or "").lower() or None
    if ctype not in LISTING:
        errors.append(f"company_type {ctype} is not listed / private / other")
        ctype = None
    bid_in = text(r.get("business_id"))
    bid = business_id(bid_in, country)
    if bid_in and not bid:
        warnings.append(f"business_id {bid_in} left out (not kept for {country})")
    sector_in = text(r.get("sector"))
    sector = cdp_rules.normalize_sector(sector_in)          # CDP's sector names, as the pipeline
    if sector_in and sector == "other" and sector_in.strip().lower() != "other":
        warnings.append(f"sector {sector_in!r} is not a CDP sector: sent as 'other'")
    fields = {"company_name": name, "normalized_name": normalized_name(name),
              "country_code": country or None, "lei": lei, "business_id": bid,
              "sector_primary": sector,
              "listing_status": LISTING.get(ctype),
              "ticker_primary": text(r.get("ticker")),
              "exchange_primary": (text(r.get("exchange_primary")) or "").upper() or None,
              "hq_city": text(r.get("hq_city")), "headcount": None,
              "source": SOURCE}
    return fields, isins, errors, warnings


def _financials(rows: list[dict], names: Mapping[str, int]) -> tuple[dict[int, list[dict]], list[dict]]:
    """Financials rows by the Companies row they belong to (matched by company_name), and
    problems."""
    by_company: dict[int, list[dict]] = {}
    problems = []
    for r in rows:
        n = r["_row"]
        name = normalized_name(text(r.get("company_name")))
        owner = names.get(name)
        try:
            year = int(number(r.get("fiscal_year")) or 0)
            revenue, assets = number(r.get("revenue_m")), number(r.get("total_assets_m"))
            fte = number(r.get("employees"))
        except ValueError as e:
            problems.append({"sheet": "Financials", "row": n, "reason": str(e)})
            continue
        currency = iso_currency(text(r.get("currency")))
        why = ("company_name is not on the Companies sheet" if owner is None else
               "fiscal_year is not a year" if not 2000 <= year <= dt.date.today().year else
               "currency is not ISO 4217" if (revenue is not None or assets is not None)
               and not re.fullmatch(r"[A-Z]{3}", currency or "") else
               "no figure" if revenue is None and assets is None and fte is None else None)
        if why:
            problems.append({"sheet": "Financials", "row": n, "reason": why})
            continue
        by_company.setdefault(owner, []).append({
            "year": year, "fiscal_year": year,
            "revenue": float(revenue) if revenue is not None else None,
            "total_assets": float(assets) if assets is not None else None,
            "fte": int(fte) if fte is not None else None,
            "currency": currency if (revenue is not None or assets is not None) else None,
            "_row": n})
    return by_company, problems


OWN_LISTING = {"public": "listed", "private": "unlisted"}     # dim listing -> ownership listing


def _ownership(rows: list[dict], names: Mapping[str, int], listing: Mapping[int, str | None]
               ) -> tuple[dict[int, list[dict]], list[dict]]:
    """Ownership rows by the Companies row they belong to, and problems."""
    by_company: dict[int, list[dict]] = {}
    problems = []
    seen: set[tuple[int, int]] = set()
    for r in rows:
        n = r["_row"]
        owner_row = names.get(normalized_name(text(r.get("company_name"))))
        try:
            year = int(number(r.get("year")) or 0)
            pe = boolean(r.get("has_pe_stake"))
        except ValueError as e:
            problems.append({"sheet": "Ownership", "row": n, "reason": str(e)})
            continue
        owner = controlling_owner(text(r.get("controlling_owner")))
        why = ("company_name is not on the Companies sheet" if owner_row is None else
               "year is not a year" if not 2000 <= year <= dt.date.today().year else
               f"controlling_owner {text(r.get('controlling_owner'))!r} is not one of "
               f"{', '.join(OWNERS)}" if owner is None else
               "the same company and year twice" if (owner_row, year) in seen else None)
        if why:
            problems.append({"sheet": "Ownership", "row": n, "reason": why})
            continue
        seen.add((owner_row, year))
        listed = listing.get(owner_row)
        by_company.setdefault(owner_row, []).append({
            "year": year, "ownership_type": ownership_type(owner, listed),
            "ownership_detail": text(r.get("owner_name")), "controlling_owner": owner,
            "has_pe_stake": pe, "listing_status": listed, "method": "extracted", "_row": n})
    return by_company, problems


def plan_companies(cdp: Cdp, path: str, run_id: str, create_anyway: set[int]) -> Plan:
    rows = read_sheet(path, "Companies")
    if not rows:
        raise Refused("the Companies sheet has no rows")
    parsed = [(r, *_company_fields(r)) for r in rows]
    names = {f["normalized_name"]: r["_row"] for r, f, *_ in parsed if f["normalized_name"]}
    fins, problems = _financials(read_sheet(path, "Financials", required=False), names)
    company_listing = {r["_row"]: OWN_LISTING.get(f["listing_status"]) for r, f, *_ in parsed}
    owns, own_problems = _ownership(read_sheet(path, "Ownership", required=False), names,
                                    company_listing)
    problems += own_problems

    # what CDP holds
    given_ids = {text(r.get("company_id")) for r, *_ in parsed} - {None}
    all_idents = [f["lei"] for _, f, *_ in parsed if f["lei"]] + [i for _, _, isins, *_ in parsed
                                                                  for i in isins]
    by_ident = cdp.by_identifiers(all_idents)
    live = cdp.live_names()
    holders: dict[str, set[str]] = {}
    loose: dict[str, list[tuple[str, str]]] = {}
    for c in live:
        try:
            al = json.loads(c.get("aliases") or "null")
            al = al if isinstance(al, list) else [al] if isinstance(al, str) else []
        except ValueError:
            al = []
        al = [a for a in al if isinstance(a, str)]
        for n in {c.get("normalized_name"), *(normalized_name(a) for a in al)} - {None, ""}:
            holders.setdefault(n, set()).add(c["company_id"])
        for k in {loose_name(n) for n in (c.get("company_name"), c.get("normalized_name"), *al)
                  if n} - {""}:
            loose.setdefault(k, []).append((c["company_id"], c.get("company_name") or ""))
    new_ids = {company_id_for(f["company_name"]) for _, f, *_ in parsed if f["company_name"]}
    known = cdp.companies(given_ids | {c for cs in by_ident.values() for c in cs} | new_ids)

    def follow(cid: str) -> str | None:
        seen = set()
        while cid in known and known[cid].get("merged_into") and cid not in seen:
            seen.add(cid)
            cid = known[cid]["merged_into"]
        return cid if cid in known and not known[cid].get("merged_into") else None

    lines: list[CompanyLine] = []
    taken: dict[str, int] = {}
    for r, f, isins, errors, warnings in parsed:
        n = r["_row"]
        line = CompanyLine(n, f["company_name"], "skip", warnings=list(warnings))
        lines.append(line)
        if errors:
            line.reason = "; ".join(errors)
            continue
        found = set()
        for kind, vals in (("lei", [f["lei"]] if f["lei"] else []), ("isin", isins)):
            for v in vals:
                found |= {follow(c) for c in by_ident.get((kind, v), set())}
        found.discard(None)
        given = text(r.get("company_id"))
        if given:
            cid = follow(given)
            if cid is None:
                line.reason = f"company_id {given} is not a live CDP company"
                continue
            if found and found != {cid}:
                line.reason = f"company_id {cid} but LEI/ISIN name {sorted(found)}"
                continue
            line.action, line.reason, line.cdp_company_id = "fill", "matched by company_id", cid
        elif len(found) > 1:
            line.reason = f"LEI/ISIN name {len(found)} CDP companies: {sorted(found)}"
            continue
        elif found:
            line.action, line.reason, line.cdp_company_id = "fill", "matched by LEI/ISIN", found.pop()
        else:
            held = holders.get(f["normalized_name"], set())
            if len(held) > 1:
                line.reason = f"name held by {len(held)} CDP companies: {sorted(held)}"
                continue
            if held:
                line.action, line.reason, line.cdp_company_id = "fill", "matched by name", held.pop()
            else:
                cid = company_id_for(f["company_name"])
                if cid in known:
                    line.reason = f"CDP id {cid} exists but is not live (merged)"
                    continue
                near = sorted(set(near_names(loose, loose_name(f["company_name"]))))
                if near and n not in create_anyway:
                    shown = "; ".join(f"{i} ({nm})" for i, nm in near[:3])
                    line.reason = (f"possible duplicate of CDP {shown}: put its company_id in "
                                   f"the row, or --create-anyway {n}")
                    continue
                if share_line(f["company_name"]) or bare_label(f["company_name"]):
                    # the pipeline names such a company by its legal name instead
                    line.reason = (f"{f['company_name']!r} looks like a share line or a label, "
                                   "not a legal name: type the legal name to create it")
                    continue
                line.action, line.reason, line.cdp_company_id = "create", "not in CDP", cid
        cid = line.cdp_company_id
        if cid in taken:
            line.action, line.reason = "skip", f"same CDP company as row {taken[cid]}"
            continue
        taken[cid] = n
        years = sorted(fins.get(n, []), key=lambda y: y["year"])
        fte = next((y["fte"] for y in reversed(years) if y["fte"] is not None), None)
        line.company = {**f, "company_id": cid, "headcount": fte}
        line.identifiers = ([{"company_id": cid, "id_type": "lei", "id_value": f["lei"]}]
                            if f["lei"] else []) + [
            {"company_id": cid, "id_type": "isin", "id_value": i} for i in dict.fromkeys(isins)]
        line.financials = [{**{k: v for k, v in y.items() if k != "_row"}, "company_id": cid}
                           for y in years]
        line.ownership = [{**{k: v for k, v in o.items() if k != "_row"}, "company_id": cid}
                          for o in sorted(owns.get(n, []), key=lambda o: o["year"])]

    # an existing company: only the fields CDP lacks; only identifiers and years it lacks
    filled = [x for x in lines if x.action == "fill"]
    current = cdp.companies([x.cdp_company_id for x in filled])
    held_ids = cdp.held_identifiers([x.cdp_company_id for x in filled])
    held_yrs = cdp.held_years([x.cdp_company_id for x in filled])
    held_own = cdp.held_owners([x.cdp_company_id for x in lines if x.ownership])
    for x in lines:
        # a year CDP already names a controlling owner for is left alone (the pipeline's rule)
        x.ownership = [o for o in x.ownership if (o["company_id"], o["year"]) not in held_own]
    for x in filled:
        cur = current.get(x.cdp_company_id, {})
        listed = OWN_LISTING.get(cur.get("listing_status"))
        for o in x.ownership:           # the listing status CDP holds, where the row gave none
            if o["listing_status"] is None and listed:
                o["listing_status"] = listed
                o["ownership_type"] = ownership_type(o["controlling_owner"], listed)
        x.fills = {c: x.company[c] for c in DIM_FILL
                   if cur.get(c) in (None, "") and x.company.get(c) not in (None, "")}
        x.company = {"company_id": x.cdp_company_id, **x.fills}
        x.identifiers = [i for i in x.identifiers
                         if (i["company_id"], i["id_type"], i["id_value"]) not in held_ids]
        x.financials = [y for y in x.financials if (y["company_id"], y["year"]) not in held_yrs]
    for x in lines:
        for i in x.identifiers:
            i["source_ref"] = f"{run_id}:row{x.row}"
        for y in x.financials:
            y["source_ref"] = f"{run_id}:row{x.row}:fy{y['year']}"
        for o in x.ownership:
            o["source_ref"] = f"{run_id}:row{x.row}:fy{o['year']}"
    plan = Plan("companies", run_id)
    plan.lines = [{"kind": "company", **asdict(x)} for x in lines] + [
        {"kind": "problem", **p} for p in problems]
    live_lines = [x for x in lines if x.action != "skip"]
    plan.counts = {"rows": len(lines), **tally(asdict(x) for x in lines),
                   "fields_filled": sum(len(x.fills) for x in lines),
                   "identifiers": sum(len(x.identifiers) for x in live_lines),
                   "financial_years": sum(len(x.financials) for x in live_lines),
                   "ownership_years": sum(len(x.ownership) for x in live_lines),
                   "sheet_problems": len(problems), "file_sha256": file_sha256(path)}
    return plan


def _source(columns: Iterable[tuple[str, str]]) -> str:
    cols = ", ".join(f"SAFE_CAST(JSON_VALUE(r, '$.{n}') AS {t}) AS {n}" if t != "STRING"
                     else f"JSON_VALUE(r, '$.{n}') AS {n}" for n, t in columns)
    return f"SELECT {cols} FROM UNNEST(JSON_QUERY_ARRAY(@rows)) AS r"


COMPANY_COLUMNS = (("company_id", "STRING"), ("company_name", "STRING"),
                   ("normalized_name", "STRING"), ("country_code", "STRING"), ("lei", "STRING"),
                   ("business_id", "STRING"), ("sector_primary", "STRING"),
                   ("listing_status", "STRING"), ("ticker_primary", "STRING"),
                   ("exchange_primary", "STRING"), ("hq_city", "STRING"),
                   ("headcount", "INT64"), ("source", "STRING"))
IDENTIFIER_COLUMNS = (("company_id", "STRING"), ("id_type", "STRING"), ("id_value", "STRING"),
                      ("is_primary", "BOOL"), ("source_ref", "STRING"))
FINANCIAL_COLUMNS = (("company_id", "STRING"), ("year", "INT64"), ("fiscal_year", "INT64"),
                     ("revenue", "FLOAT64"), ("total_assets", "FLOAT64"), ("fte", "INT64"),
                     ("currency", "STRING"), ("source_ref", "STRING"))


def companies_sql(cdp: Cdp) -> str:
    fill = ", ".join(f"{c} = COALESCE(T.{c}, S.{c})" for c in DIM_FILL)
    gap = " OR ".join(f"(T.{c} IS NULL AND S.{c} IS NOT NULL)" for c in DIM_FILL)
    cols = [n for n, _ in COMPANY_COLUMNS]
    return (f"MERGE {cdp.ref('dim_companies')} T USING ({_source(COMPANY_COLUMNS)}) S "
            "ON T.company_id = S.company_id "
            f"WHEN MATCHED AND ({gap}) THEN UPDATE SET {fill} "
            f"WHEN NOT MATCHED THEN INSERT ({', '.join(cols)}, created_at) "
            f"VALUES ({', '.join('S.' + c for c in cols)}, CURRENT_TIMESTAMP())")


def identifiers_sql(cdp: Cdp) -> str:
    i, d = cdp.ref("ref_company_identifiers"), cdp.ref("dim_companies")
    return (
        "BEGIN TRANSACTION; "
        f"INSERT INTO {i} (company_id, id_type, id_value, is_primary, source, source_ref, loaded_at) "
        f"SELECT S.company_id, S.id_type, S.id_value, S.is_primary AND NOT EXISTS ("
        f"SELECT 1 FROM {i} X WHERE X.company_id = S.company_id AND X.id_type = S.id_type), "
        f"@src, S.source_ref, CURRENT_TIMESTAMP() FROM ({_source(IDENTIFIER_COLUMNS)}) S "
        f"WHERE NOT EXISTS (SELECT 1 FROM {i} X WHERE X.company_id = S.company_id "
        "AND X.id_type = S.id_type AND UPPER(X.id_value) = S.id_value); "
        f"UPDATE {i} I SET held_reason = CONCAT('pair held by ', CAST(H.n AS STRING), "
        "' live companies') "
        f"FROM (SELECT X.id_type, UPPER(X.id_value) AS v, COUNT(DISTINCT X.company_id) AS n "
        f"FROM {i} X JOIN {d} D ON D.company_id = X.company_id AND D.merged_into IS NULL "
        f"WHERE EXISTS (SELECT 1 FROM ({_source(IDENTIFIER_COLUMNS)}) S "
        "WHERE S.id_type = X.id_type AND S.id_value = UPPER(X.id_value)) "
        "GROUP BY 1, 2 HAVING n > 1) H "
        "WHERE I.id_type = H.id_type AND UPPER(I.id_value) = H.v AND I.held_reason IS NULL; "
        "COMMIT TRANSACTION;")


def financials_sql(cdp: Cdp) -> str:
    return (f"MERGE {cdp.ref('ref_company_financials')} T USING ({_source(FINANCIAL_COLUMNS)}) S "
            "ON T.company_id = S.company_id AND (T.year = S.year OR T.fiscal_year = S.year) "
            "WHEN NOT MATCHED THEN INSERT (company_id, year, fiscal_year, revenue, total_assets, "
            "fte, currency, source, source_ref, loaded_at) VALUES (S.company_id, S.year, "
            "S.fiscal_year, S.revenue, S.total_assets, S.fte, S.currency, @src, S.source_ref, "
            "CURRENT_TIMESTAMP())")


OWNERSHIP_COLUMNS = (("company_id", "STRING"), ("year", "INT64"), ("ownership_type", "STRING"),
                     ("ownership_detail", "STRING"), ("controlling_owner", "STRING"),
                     ("has_pe_stake", "BOOL"), ("listing_status", "STRING"),
                     ("method", "STRING"), ("source_ref", "STRING"))


def ownership_sql(cdp: Cdp) -> str:
    """The pipeline's ownership MERGE: a year CDP holds with no controlling owner is filled
    (its other columns only where empty); a year it does not hold is inserted."""
    prov = ("source = CASE WHEN T.source IS NULL THEN CONCAT('unknown + ', @src) "
            "WHEN STRPOS(T.source, @src) > 0 THEN T.source "
            "ELSE CONCAT(T.source, ' + ', @src) END, loaded_at = CURRENT_TIMESTAMP()")
    return (f"MERGE {cdp.ref('ref_company_ownership')} T USING ({_source(OWNERSHIP_COLUMNS)}) S "
            "ON T.company_id = S.company_id AND T.year = S.year "
            "WHEN MATCHED AND T.controlling_owner IS NULL THEN UPDATE SET "
            "controlling_owner = S.controlling_owner, "
            "ownership_type = COALESCE(T.ownership_type, S.ownership_type), "
            "ownership_detail = COALESCE(T.ownership_detail, S.ownership_detail), "
            "has_pe_stake = COALESCE(T.has_pe_stake, S.has_pe_stake), "
            "listing_status = COALESCE(T.listing_status, S.listing_status), "
            "method = COALESCE(T.method, S.method), "
            "source_ref = CASE WHEN T.source_ref IS NULL THEN S.source_ref "
            "WHEN STRPOS(T.source_ref, S.source_ref) > 0 THEN T.source_ref "
            "ELSE CONCAT(T.source_ref, ' + ', S.source_ref) END, "
            f"{prov} "
            "WHEN NOT MATCHED THEN INSERT (company_id, year, ownership_type, ownership_detail, "
            "controlling_owner, has_pe_stake, listing_status, method, source, source_ref, "
            "loaded_at) VALUES (S.company_id, S.year, S.ownership_type, S.ownership_detail, "
            "S.controlling_owner, S.has_pe_stake, S.listing_status, S.method, @src, "
            "S.source_ref, CURRENT_TIMESTAMP())")


def apply_companies(cdp: Cdp, plan: Plan) -> dict[str, int]:
    lines = [x for x in plan.lines if x["kind"] == "company" and x["action"] != "skip"]
    rows = [x["company"] for x in lines if x["action"] == "create" or x["fills"]]
    idents = [i for x in lines for i in x["identifiers"]]
    n_type: dict[tuple[str, str], int] = {}
    for i in idents:
        n_type[(i["company_id"], i["id_type"])] = n_type.get((i["company_id"], i["id_type"]), 0) + 1
    idents = [{**i, "is_primary": n_type[(i["company_id"], i["id_type"])] == 1} for i in idents]
    fins = [y for x in lines for y in x["financials"]]
    dump = lambda rs: json.dumps(rs, ensure_ascii=False, default=_json_value)  # noqa: E731
    if rows:
        cdp.write("dim_companies", companies_sql(cdp), {"rows": dump(rows)})
    if idents:
        cdp.write("ref_company_identifiers", identifiers_sql(cdp), {"rows": dump(idents), "src": SOURCE})
    if fins:
        cdp.write("ref_company_financials", financials_sql(cdp), {"rows": dump(fins), "src": SOURCE})
    owns = [o for x in lines for o in x["ownership"]]
    if owns:
        cdp.write("ref_company_ownership", ownership_sql(cdp), {"rows": dump(owns), "src": SOURCE})
    return {"dim_companies": len(rows), "ref_company_identifiers": len(idents),
            "ref_company_financials": len(fins), "ref_company_ownership": len(owns)}


# =========================================================================== pay

PAY_MONEY = ("comp_base_salary", "comp_sti_actual", "comp_lti_actual", "lti_grant_value",
             "benefits_value_total", "pension_contribution")
PAY_PCT = ("comp_sti_target", "comp_sti_max", "comp_lti_target", "comp_lti_max")
TEAM_TITLE = "Management Team Member"           # CDP's generic title for an MGMT row
OTHER_EXECUTIVE_TITLE = "Executive Committee Member"
GENERIC_TITLES = {"ceo": "Chief Executive Officer", "deputy_ceo": "Deputy Chief Executive Officer",
                  "cfo": "Chief Financial Officer", "coo": "Chief Operating Officer"}
# the C-suite role a printed title names (the pipeline's ref_role source titles, with the
# long forms reports print: "Chief Finance Officer" at Richemont, "Chief operation officer"
# at Alpine Select); the first that matches wins
_ROLE_CODES = (
    ("deputy_ceo", r"\b(?:deputy|vice)\s+(?:group\s+)?(?:ceo|chief\s+executive(?:\s+officer)?)\b"),
    ("ceo", r"\b(?:ceo|chief\s+executive(?:\s+officer)?)\b"),
    ("cfo", r"\b(?:cfo|chief\s+financ(?:e|ial)\s+officer)\b"),
    ("coo", r"\b(?:coo|chief\s+operati(?:ng|ons|on)\s+officer)\b"))
_TITLE_GLUE = frozenset({"chief", "officer", "deputy", "and", "of", "the", "group", "global"})


def role_code(title: str | None) -> str | None:
    t = (title or "").lower()
    return next((code for code, rx in _ROLE_CODES if re.search(rx, t)), None)


def same_function(suggested: str, printed: str | None) -> bool:
    """Whether the printed title names the function of a suggested C-suite title."""
    words = [w for w in re.findall(r"[a-z]+", suggested.lower()) if w not in _TITLE_GLUE]
    text_ = (printed or "").lower()
    if not words or any(w[:5] in text_ for w in words):
        return True
    return re.search(rf"\b{'c' + ''.join(w[0] for w in words) + 'o'}\b", text_) is not None


def generic_title(printed: str | None, aggregated: bool, sector: str | None) -> tuple[str, str]:
    """(CDP generic title, how it was set), as the pipeline's publish-cdp sets it: the role
    CDP's upload wizard would accept for the printed title (cdp_roles, a port of its
    matcher), corrected by the C-suite role the title names; else that role; else
    Executive Committee Member. An aggregate line is Management Team Member."""
    if aggregated:
        return TEAM_TITLE, "team"
    accepted = cdp_roles.accepted_title(printed, sector or "")
    by_code = GENERIC_TITLES.get(role_code(printed))
    if (accepted and not by_code and cdp_roles.is_csuite_title(accepted)
            and not same_function(accepted, printed)):
        return OTHER_EXECUTIVE_TITLE, "fallback (matcher named a C-suite role the title does not)"
    if accepted and by_code and accepted != by_code and cdp_roles.is_csuite_title(accepted):
        return by_code, "role code (matcher named another C-suite role)"
    if accepted:
        return accepted, "matched"
    if by_code:
        return by_code, "role code"
    return OTHER_EXECUTIVE_TITLE, "fallback"


# A board of directors' or supervisory board's seat (publish-cdp skips board roles); a
# two-tier company's executive or management board is its executive team, not a board.
BOARD_TITLE = re.compile(
    r"\b(?:chair(?:man|woman|person)?|vice[\s-]?chair\w*|non[\s-]?executive|independent\s+director"
    r"|board\s+of\s+directors|supervisory\s+board|board\s+member|member\s+of\s+the\s+board"
    r"|directors?['’]?\s+fees?|verwaltungsrat|aufsichtsrat|conseil\s+d['’]administration"
    r"|styrelse\w*|bestyrelse\w*|hallitu\w*|raad\s+van\s+commissarissen|employee\s+representative)",
    re.IGNORECASE)
EXECUTIVE_BOARD = re.compile(
    r"\b(?:executive|management)\s+board\b|\bvorstand|\bdirectoire\b|\braad\s+van\s+bestuur\b"
    r"|\bdirektion\b|\bgeschäftsleitung|\bexecutive\s+committee\b|\bceo\b|\bchief\b", re.IGNORECASE)
TOKEN_SALARY_USD = Decimal(1000)            # a base below this (in USD) is a token salary
SCALES = {None: Decimal(1), "units": Decimal(1), "unit": Decimal(1), "1": Decimal(1),
          "thousands": Decimal(1000), "thousand": Decimal(1000), "000": Decimal(1000),
          "k": Decimal(1000), "millions": Decimal(1_000_000), "million": Decimal(1_000_000),
          "m": Decimal(1_000_000), "mn": Decimal(1_000_000)}
BASES = {None: "pct_of_base", "pct_of_base": "pct_of_base", "% of base": "pct_of_base",
         "amount": "amount", "pct_of_target": "pct_of_target", "% of target": "pct_of_target"}
MULTIPLE_BELOW = Decimal(10)                # a maximum "of target" under 10 is a multiple


def board_seat(title: str | None) -> bool:
    return bool(title and BOARD_TITLE.search(title) and not EXECUTIVE_BOARD.search(title))


def target_pct(value: Decimal | None, basis: str, *, base: Decimal, scale: Decimal,
               target: Decimal | None = None) -> Decimal | None:
    """A target or maximum as percent of base salary (CDP's unit), as publish-cdp converts it:
    a percent of base as is; an amount divided by the base; a maximum against the target
    times the target's percent (under 10 it is a multiple: 2 = 2x target)."""
    if value is None:
        return None
    if basis == "pct_of_base":
        return value
    if basis == "amount" and base > 0:
        return value * scale / base * 100
    if basis == "pct_of_target" and target is not None:
        of_target = value * 100 if value < MULTIPLE_BELOW else value
        return of_target * target / 100
    return None


def row_hash(row: Mapping[str, Any]) -> str:
    return hashlib.sha256(plan_line(row).encode("utf-8")).hexdigest()


def plan_pay(cdp: Cdp, path: str, run_id: str) -> Plan:
    rows = read_sheet(path, "Pay")
    if not rows:
        raise Refused("the Pay sheet has no rows")
    live = cdp.live_names()
    by_name: dict[str, list[dict]] = {}
    for c in live:
        by_name.setdefault(c.get("normalized_name") or "", []).append(c)
    currencies = {iso_currency(text(r.get("currency_code"))) for r in rows} - {None}
    fx = cdp.fx(currencies)
    lines: list[dict[str, Any]] = []
    staged: list[dict[str, Any]] = []
    identities: set[tuple] = set()
    cdp_keys: set[tuple] = set()

    for r in rows:
        n = r["_row"]
        line: dict[str, Any] = {"kind": "pay", "row": n, "company_name": text(r.get("company_name")),
                                "action": "skip", "reason": None, "warnings": [], "cdp_row": None}
        lines.append(line)
        units = (text(r.get("units")) or "").lower() or None
        bases = {k: (text(r.get(f"{k}_basis")) or "").lower() or None for k in PAY_PCT}
        try:
            if units not in SCALES:
                raise ValueError(f"units {units!r} is not units / thousands / millions")
            bad = [f"{k}_basis" for k, b in bases.items() if b not in BASES]
            if bad:
                raise ValueError(f"{bad[0]} is not pct_of_base / amount / pct_of_target")
            scale = SCALES[units]
            year = int(number(r.get("reporting_year")) or 0)
            money = {k: (None if (v := number(r.get(k))) is None else v * scale) for k in PAY_MONEY}
            raw_pct = {k: number(r.get(k)) for k in PAY_PCT}
            months = number(r.get("months_in_position"))
            size = number(r.get("aggregate_headcount"))
            aggregated = boolean(r.get("is_aggregated"))
        except ValueError as e:
            line["reason"] = str(e)
            continue
        hits = by_name.get(normalized_name(line["company_name"]), [])
        printed_currency = text(r.get("currency_code"))
        currency = iso_currency(printed_currency) or ""
        if currency and printed_currency and currency != printed_currency.upper():
            line["warnings"].append(f"currency {printed_currency!r} read as {currency}")
        generic = text(r.get("role_title_generic"))
        internal = text(r.get("role_title_internal"))
        base = money["comp_base_salary"]
        why = ("company_name is empty" if not line["company_name"] else
               "company not in CDP under this name: load companies first" if not hits else
               f"name held by {len(hits)} CDP companies" if len(hits) > 1 else
               "reporting_year is not a year" if not 2000 <= year <= dt.date.today().year + 1 else
               "currency_code is not ISO 4217" if not re.fullmatch(r"[A-Z]{3}", currency) else
               "no base salary" if base is None else
               "base salary 0: no salary paid in the year" if base == 0 else
               "role_title_internal is empty" if not internal else
               "board seat: CDP pay covers executives only" if board_seat(internal) else
               "is_aggregated is empty (TRUE or FALSE)" if aggregated is None else None)
        if why:
            line["reason"] = why
            continue
        company = hits[0]
        if normalized_name(company["company_name"]) != company.get("normalized_name"):
            # CDP's promote finds the company again by its name, normalised
            line["reason"] = ("CDP company name does not match its normalized_name: "
                              "CDP's promote would not find it")
            continue
        rate = Decimal(1) if currency == "USD" else fx.get((currency, year))
        if rate is None:
            line["reason"] = f"no CDP FX rate for {currency} {year}"
            continue
        if base * rate < TOKEN_SALARY_USD:
            line["reason"] = (f"token base salary ({base:f} {currency}): kept out of CDP's "
                              "benchmarks; check units")
            continue
        sti_t = target_pct(raw_pct["comp_sti_target"], BASES[bases["comp_sti_target"]],
                           base=base, scale=scale)
        lti_t = target_pct(raw_pct["comp_lti_target"], BASES[bases["comp_lti_target"]],
                           base=base, scale=scale)
        pct = {"comp_sti_target": sti_t,
               "comp_sti_max": target_pct(raw_pct["comp_sti_max"], BASES[bases["comp_sti_max"]],
                                          base=base, scale=scale, target=sti_t),
               "comp_lti_target": lti_t,
               "comp_lti_max": target_pct(raw_pct["comp_lti_max"], BASES[bases["comp_lti_max"]],
                                          base=base, scale=scale, target=lti_t)}
        for k, v in pct.items():
            if raw_pct[k] is not None and v is None:
                line["warnings"].append(f"{k} left empty: {bases[k]} needs the matching target")
        if size is not None and size > 1 and not aggregated:
            aggregated = True                     # publish-cdp: a headcount above 1 is a group
            line["warnings"].append("aggregate_headcount above 1: read as a group line")
        country = (text(r.get("location_country")) or company.get("country_code") or "").upper()
        sector = cdp_rules.normalize_sector(text(r.get("sector_primary")) or company.get("sector_primary"))
        if generic:
            if cdp_roles.taxonomy().by_name(generic) is None:
                line["reason"] = f"role_title_generic {generic!r} is not a CDP taxonomy title"
                continue
            line["generic_from"] = "given"
        else:
            generic, line["generic_from"] = generic_title(internal, aggregated, sector)
        headcount = max(1, int(size + Decimal("0.5"))) if size is not None and size > 0 else None
        if aggregated and internal != "MGMT":
            line["warnings"].append(f"group line titled {internal!r}: sent as MGMT, as CDP expects")
            internal = "MGMT"
        if aggregated and generic != TEAM_TITLE:
            line["warnings"].append(f"aggregate line's generic title is {generic!r}, "
                                    f"CDP gives MGMT rows {TEAM_TITLE!r}")
        row = {
            "reporting_year": year,
            "company_name": company["company_name"],
            "sector_primary": sector,
            "location_country": country or None,
            "role_title_internal": internal,
            "role_title_generic": generic,
            "currency_code": currency,
            "fx_rate_to_usd": rate,
            **{k: (None if v is None else v.quantize(MONEY, ROUND_HALF_UP)) for k, v in money.items()},
            **{k: (None if v is None else v.quantize(MONEY, ROUND_HALF_UP)) for k, v in pct.items()},
            "is_aggregated": aggregated,
            "aggregate_headcount": headcount if aggregated else None,
            "aggregate_excludes": text(r.get("aggregate_excludes")) if aggregated else None,
            "months_in_position": months,
            "data_provenance": text(r.get("data_provenance")) or "Public",
        }
        identity = (company["company_id"], year, currency, internal, generic,
                    *(row[k] or Decimal(0) for k in PAY_MONEY))
        if identity in identities:
            line["reason"] = "same person as an earlier row (title and every amount)"
            continue
        found = cdp_rules.anomalies(row)
        if found:
            line["reason"] = f"CDP anomaly, needs a person: {found[0]}"
            continue
        errors, warnings = cdp_rules.business_rules(row)
        if errors:
            line["reason"] = f"CDP rule: {errors[0]}"
            continue
        cdp_key = (company["company_id"], generic, year, row["comp_base_salary"], currency)
        if cdp_key in cdp_keys:
            warnings = [*warnings, "same generic role, year, base and currency as another row "
                                   "of the company: CDP's promote may flag it"]
        identities.add(identity)
        cdp_keys.add(cdp_key)
        line["warnings"] += warnings
        line.update(action="stage", reason=f"CDP company {company['company_id']}", cdp_row=row,
                    row_hash=row_hash(row))
        staged.append(line)

    held = cdp.staged_hashes(x["row_hash"] for x in staged)
    for x in staged:
        if x["row_hash"] in held:
            x.update(action="skip", reason=f"already staged in upload {held[x['row_hash']]}")
    plan = Plan("pay", run_id)
    plan.lines = lines
    plan.counts = {"rows": len(lines), **tally(lines),
                   "skipped": tally((x for x in lines if x["action"] == "skip"), "reason"),
                   "generic_titles": tally((x for x in lines if x["action"] == "stage"),
                                           "generic_from"),
                   "file_sha256": file_sha256(path)}
    return plan


def apply_pay(cdp: Cdp, plan: Plan, uploaded_by: str, path: str) -> dict[str, Any]:
    stage = [x for x in plan.lines if x["action"] == "stage"]
    if not stage:
        return {"uploads_staging": 0}
    upload_id = str(uuid.uuid5(UPLOAD_NAMESPACE, plan.plan_hash))
    if cdp.upload_exists(upload_id):
        raise Refused(f"this plan was already uploaded as {upload_id}")
    at = dt.datetime.now(dt.timezone.utc)
    rows = [{**x["cdp_row"], "_upload_id": upload_id, "_uploaded_at": at.isoformat(),
             "_schema_version": SCHEMA_VERSION} for x in stage]
    cdp.append("uploads_staging", rows)
    warnings = sum(1 for x in stage if x["warnings"])
    cdp.append("upload_metadata", [{
        "upload_id": upload_id, "filename": Path(path).name, "uploaded_at": at.isoformat(),
        "schema_version": SCHEMA_VERSION, "uploaded_by": uploaded_by, "uploader": uploaded_by,
        "row_count": len(rows), "valid_rows": len(rows), "error_rows": 0, "status": "staged",
        "gcs_path": None, "error_message": None, "promoted_at": None, "promoted_by": None,
        "auto_fixed_count": 0, "auto_wiped_count": 0, "error_count": 0,
        "warning_count": warnings, "triage_tracked": False, "data_grain": "role",
        "content_hash": plan.plan_hash, "corrections_count": 0, "is_load_test": False,
        "extra_metadata": json.dumps({
            "source": SOURCE, "run_id": plan.run_id, "plan_hash": plan.plan_hash,
            "file_sha256": plan.counts.get("file_sha256"),
            "line_hashes": [x["row_hash"] for x in stage],
            "excel_rows": [x["row"] for x in stage]}, sort_keys=True)}])
    return {"upload_id": upload_id, "uploads_staging": len(rows), "upload_metadata": 1}


# =========================================================================== command

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("what", choices=("companies", "pay"))
    p.add_argument("--file", required=True, help="the filled-in Excel template")
    p.add_argument("--project", required=True, help="GCP project of CDP's dataset")
    p.add_argument("--dataset", required=True, help="CDP's dataset, e.g. compensation_data_prod")
    p.add_argument("--location", default="europe-west1")
    p.add_argument("--out", help="the plan file (default: plan-<what>-<run_id>.jsonl)")
    p.add_argument("--apply", action="store_true", help="write the reviewed plan to CDP")
    p.add_argument("--run-id", help="with --apply: the reviewed plan's run_id")
    p.add_argument("--plan-hash", help="with --apply: the reviewed plan's plan_hash")
    p.add_argument("--uploaded-by", help="pay: the uploader's email (the promoter must be "
                                         "someone else)")
    p.add_argument("--create-anyway", type=int, action="append", default=[],
                   metavar="ROW", help="companies: create this Excel row although its name is "
                                       "close to an existing CDP company's")
    a = p.parse_args(argv)
    if a.what == "pay" and not a.uploaded_by:
        p.error("pay needs --uploaded-by")
    if a.apply and not (a.run_id and a.plan_hash):
        p.error("--apply needs the reviewed plan's --run-id and --plan-hash")
    try:
        cdp = Cdp(a.project, a.dataset, a.location)
        run_id = a.run_id or new_run_id(a.what)
        plan = (plan_companies(cdp, a.file, run_id, set(a.create_anyway))
                if a.what == "companies" else plan_pay(cdp, a.file, run_id))
        out = a.out or f"plan-{a.what}-{run_id}.jsonl"
        written: dict[str, Any] = {}
        if a.apply:
            if plan.plan_hash != a.plan_hash:
                plan.save(out.replace(".jsonl", "-changed.jsonl"), applied=False)
                raise Refused(f"the plan is not the one reviewed (now {plan.plan_hash[:12]}..., "
                              f"reviewed {a.plan_hash[:12]}...): nothing written. CDP or the "
                              "file changed; make and review a new plan.")
            written = (apply_companies(cdp, plan) if a.what == "companies"
                       else apply_pay(cdp, plan, a.uploaded_by, a.file))
        plan.save(out, applied=a.apply)
        print(json.dumps({**plan.summary(a.apply), "written": written, "plan_file": out},
                         indent=2, default=_json_value))
        if not a.apply:
            print(f"\nDry run: nothing written. Review {out}, then run again with\n"
                  f"  --apply --run-id {run_id} --plan-hash {plan.plan_hash}")
        return 0
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
