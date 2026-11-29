"""European LTI data points from the annual reports on disk.

    python -m extractor.lti [--variant named|anonymised] [--companies CSV]
        [--countries SE,DK] [--only company_id,...] [--limit N] [--run-id ID]
        [--workers N] [--force] [--retry-failed] [--dry-run] [--model M]
        [--no-escalate] [--no-llm-locator]

The extraction of the LTI_data_extractor handover (main_annual_reports.py), run the way
pay_roles runs: the company list (default ../fy2025_pipeline_required.csv), each company's
annual report from the local reports folder (report_library), the LTI pages picked by
lti_sections, one AI call with the handover's schema and instruction (lti_schema), and
the deep model asked again when no plan was found (the handover's Pro fallback, here
models' move-up rule).

Output, per run in output/lti/<run_id>/:
  companies/<company_id>.json   the handover's result: {"EuropeanLTINamedExtraction": {...},
                                "_extraction_meta": {...}} (named variant; the anonymised
                                variant's key is "EuropeanLTIExtraction")
  companies/<company_id>.error.json   a company that failed (asked again with --retry-failed)
  summary.csv                   one row per company
  run.json                      the request: variant, schema version, models, list, commit

When the annual report gives no real plan (none, or only the 'No LTIP' row), the
company's remuneration report on disk is read too and the answer with plans is kept
(a company with no annual report is read from its remuneration report alone).

A company is done when its result has at least one plan, or the deep model also found
none (the handover's rule). Otherwise it is asked again on the next run of the same
--run-id; the AI's answers are cached by request, so asking again costs nothing unless
something changed.

NOTE: the named variant's results hold executives' names; output/ is not in git.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import logging
import os
import re
import sys
import time
from dataclasses import asdict, dataclass
from typing import Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from . import llm, lti_checks, lti_schema, lti_sections, models
from . import report_library as rl
from . import run_review
from .config import CACHE_DIR, OUTPUT_DIR, ConfigError
from .pay_roles import (DEFAULT_COMPANIES, Company, _Tokens, find_reports, git_commit,
                        read_companies)

log = logging.getLogger(__name__)

RUNS_DIR = OUTPUT_DIR / "lti"
# Stop after this many API failures in a row (expired sign-in, quota): the handover's
# circuit breaker, so an unattended run does not race through its list failing.
MAX_CONSECUTIVE_CALL_ERRORS = 5
SUMMARY_COLUMNS = ["company_id", "company_name", "country", "also_listed_as", "status", "note",
                   "match_type", "source", "source_file", "format", "fiscal_year", "method",
                   "pages_selected", "total_pages", "chars", "plans", "participation",
                   "criteria", "errors", "warnings", "flags", "model", "moved_up",
                   "prompt_tokens", "completion_tokens", "cached", "seconds"]


# --- one company ----------------------------------------------------------------------------

def fiscal_year(report: dict) -> str:
    """The report's fiscal year: its period end, else 'FY2025' in the file name."""
    if report.get("period_end"):
        return str(report["period_end"])[:4]
    m = re.search(r"FY(\d{4})", report.get("file_name") or "")
    return m.group(1) if m else ""


def metadata(company: str, year: str, language: str, source_file: str) -> str:
    """The handover's document metadata line (main_annual_reports.run_batch)."""
    return (f"company={company}; annual report for fiscal year {year}; "
            f"source language={language}; source file={source_file}")


def build_prompt(text: str, meta: str) -> str:
    """The handover's user prompt (extraction_agent.ExtractionAgent._build_prompt)."""
    parts: list[str] = []
    if meta:
        parts.append(f"Document metadata: {meta}")
    parts.append(f"Document content:\n{text}")
    return "\n\n".join(parts)


def has_plans(answer: dict | None) -> bool:
    return isinstance(answer, dict) and bool(answer.get("plans"))


def real_plans(answer: dict | None) -> bool:
    """At least one plan that is not the 'No LTIP' row."""
    return any(p.get("plan_type") != "No LTIP" for p in (answer or {}).get("plans") or [])


@dataclass(frozen=True)
class Kind:
    """What the runner extracts. LTI_KIND (below) is the handover's LTI extraction;
    extractor.sti has the STI one. Everything that differs between the two is here."""
    name: str                        # "lti": output/lti, cache lti_*, models task "lti"
    label: str                       # "LTI", in messages and problem reasons
    variants: dict                   # variant: (schema, instruction, section key, version)
    default_variant: str
    sources: tuple                   # report order: the first, then the fallback
    find: Callable                   # (report, source, company, country, locator) -> sections
    metadata: Callable               # (company, year, language, file name, source) -> str
    has_plans: Callable              # an answer with plans (status ok / no_plans)
    real_plans: Callable             # an answer that ends the fallback
    check: Callable                  # (answer, text, year, variant) -> [lti_checks.Flag]
    counts: Callable                 # answer -> {"plans", "participation", "criteria"}
    plan_brief: Callable             # plan row -> {"plan_name", "plan_type", "year"}
    runs_dir: Callable               # () -> Path (read at run time: tests move it)
    prog: str
    description: str


def _lti_find(report: dict, source: str, company: str, country: str, locator: bool):
    return lti_sections.find_lti_sections(report["path"], report["format"], company, country,
                                          use_llm_fallback=locator)


def _lti_metadata(company: str, year: str, language: str, file_name: str, source: str) -> str:
    meta = metadata(company, year, language, file_name)
    if source == "remuneration":        # the handover's line, naming the document read
        meta = meta.replace("annual report for", "remuneration report for")
    return meta


LTI_KIND = Kind(
    name="lti", label="LTI", variants=lti_schema.VARIANTS, default_variant="named",
    sources=("annual", "remuneration"), find=_lti_find, metadata=_lti_metadata,
    has_plans=has_plans, real_plans=real_plans, check=lti_checks.check,
    counts=lambda a: {"plans": len(a.get("plans") or []),
                      "participation": len(a.get("participation") or []),
                      "criteria": len(a.get("performance_criteria") or [])},
    plan_brief=lambda p: {"plan_name": p.get("plan_name"), "plan_type": p.get("plan_type"),
                          "fiscal_year": p.get("fiscal_year")},
    runs_dir=lambda: RUNS_DIR, prog="python -m extractor.lti",
    description="European LTI data points from the annual reports on disk.")


def problem_of(text: str | None, year: int | None, variant: str, kind: "Kind | None" = None):
    """What makes the deep model be asked again about an answer (a dict): no plan found
    (the handover's Pro fallback), or an error-level check. None: fine."""
    kind = kind or LTI_KIND

    def problem(answer: dict) -> str | None:
        if not kind.has_plans(answer):
            return f"no {kind.label} plan found"
        errs = lti_checks.errors(kind.check(answer, text, year, variant))
        return f"{kind.label} check: {errs[0].code} ({errs[0].message})" if errs else None
    return problem


def ask(variant: str, user: str, problem, kind: "Kind | None" = None
        ) -> tuple[dict, dict, _Tokens, bool]:
    """The AI's answer for one report, from the cache when asked before. `problem` (from
    problem_of) decides whether the standard answer goes to the deep model.
    Returns (answer dict, route, tokens, cached)."""
    kind = kind or LTI_KIND
    schema, instruction, _, version = kind.variants[variant]
    key = hashlib.sha1(f"{version}\n{instruction}\n{user}".encode()).hexdigest()[:20]
    cache = CACHE_DIR / f"{kind.name}_{key}.json"
    tokens = _Tokens()
    saved = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else None
    if saved and not models.reusable(saved.get("model"), kind.name):
        saved = None
    if saved:
        tokens.prompt = saved.get("prompt_tokens", 0)
        tokens.completion = saved.get("completion_tokens", 0)
        route = saved.get("route") or {}
        reason = problem(saved["answer"])
        if reason is None or route.get("tier") == "deep":
            return saved["answer"], route, tokens, True
    llm_log = logging.getLogger(llm.__name__)
    level = llm_log.level
    llm_log.setLevel(logging.INFO)              # the token line is INFO, whatever the setup
    llm_log.addHandler(tokens)
    try:
        if saved:
            # a cached standard answer with a problem, saved when moving up was off (or
            # before a check existed): ask only the deep model now, never standard again
            again = models.retry(kind.name, instruction, user, schema, from_model=saved["model"],
                                 reason=reason)
            if again is None:
                return saved["answer"], saved.get("route") or {}, tokens, True
            parsed, route = again
        else:
            parsed, route = models.ask(kind.name, instruction, user, schema,
                                       check=lambda m: problem(m.model_dump()))
    finally:
        llm_log.removeHandler(tokens)
        llm_log.setLevel(level)
    answer = parsed.model_dump()
    CACHE_DIR.mkdir(exist_ok=True)
    cache.write_text(json.dumps({"model": route.model, "route": route.meta(), "request_key": key,
                                 "prompt_tokens": tokens.prompt,
                                 "completion_tokens": tokens.completion, "answer": answer},
                                ensure_ascii=False, indent=1), encoding="utf-8")
    return answer, route.meta(), tokens, False


FINAL = ("no_report", "no_text", "duplicate_of")   # nothing an AI call can change


def is_done(path: Path, kind: "Kind | None" = None) -> bool:
    """The handover's completion rule, with the checks: a clean answer (a plan found, no
    error-level check), or the deep model's answer whatever it holds. A company with no
    report, no text or a shared report is done once written."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if "_extraction_meta" not in doc:
        return str(doc.get("status", "")).startswith(FINAL)
    meta = doc["_extraction_meta"]
    if (meta.get("route") or {}).get("tier") == "deep" or meta.get("pro_confirmed_empty"):
        return True
    return ((kind or LTI_KIND).has_plans(doc.get(meta.get("section_key", ""), {}))
            and not meta.get("check_errors"))


def extract(c: Company, report: dict, source: str, variant: str, use_llm_locator: bool,
            dry_run: bool, kind: "Kind | None" = None) -> dict:
    """One report of a company: its pages, and (unless a dry run) the AI's answer with
    its checks. `source`: "annual" or "remuneration"."""
    kind = kind or LTI_KIND
    language = lti_sections.language_for(c.country)
    year = fiscal_year(report)
    text, selection, report_key = kind.find(report, source, c.company_name, c.country,
                                            use_llm_locator and not dry_run)
    got = {"source": source, "report": report, "language": language, "year": year,
           "text": text, "selection": selection, "report_key": report_key, "answer": None}
    if text is None or dry_run:
        return got
    meta = kind.metadata(c.company_name, year, language, report["file_name"], source)
    year_n = int(year) if year.isdigit() else None
    answer, route, tokens, cached = ask(variant, build_prompt(text, meta),
                                        problem_of(text, year_n, variant, kind), kind)
    got.update(answer=answer, route=route, tokens=tokens, cached=cached,
               flags=kind.check(answer, text, year_n, variant))
    return got


@models.company()
def run_company(c: Company, variant: str, run_dir: Path, dry_run: bool = False,
                use_llm_locator: bool = True, kind: "Kind | None" = None) -> dict:
    """One company, start to end. Returns its summary row; writes companies/<id>.json.

    The annual report first (the handover's source). When it gives no real plan (none,
    or only the 'No LTIP' row) and the company's remuneration report is on disk, that is
    read too: many annual reports leave executive pay to a separate remuneration report
    (pilot, 29 Nov 2026: Kapsch, Warimpex, Brioschi, KRONES). The answer with real plans
    is kept; when neither has one, the remuneration report's 'No LTIP' row is kept over the
    annual report's. The other is summarised under _extraction_meta.other_source.

    `kind` (default LTI) sets the report order: STI reads the remuneration report first."""
    kind = kind or LTI_KIND
    started = time.monotonic()
    annual = None if c.duplicate_of else c.report
    rem = getattr(c, "rem_report", None)
    first = annual or rem or {}
    row = {"company_id": c.company_id, "company_name": c.company_name, "country": c.country,
           "also_listed_as": "; ".join(c.also_listed_as), "match_type": c.match_type,
           "source_file": first.get("file_name", ""), "format": first.get("format", "")}
    out = run_dir / "companies" / f"{c.company_id}.json"
    err = out.with_suffix(".error.json")

    def finish(status: str, note: str = "", doc: dict | None = None, **extra) -> dict:
        row.update(status=status, note=note, seconds=round(time.monotonic() - started, 1), **extra)
        if not dry_run:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(doc if doc is not None else row, ensure_ascii=False,
                                      indent=1), encoding="utf-8")
            err.unlink(missing_ok=True)
        return row

    if c.duplicate_of:
        return finish(f"duplicate_of:{c.duplicate_of}", "same annual report")
    if c.no_md_file:
        return finish("no_md", f"no .md for {c.no_md_file}")
    if not annual and not rem:
        return finish("no_report")

    schema, instruction, section_key, version = kind.variants[variant]
    have = {"annual": annual, "remuneration": rem}
    order = [s for s in kind.sources if have[s]]
    tried = [extract(c, have[order[0]], order[0], variant, use_llm_locator, dry_run, kind)]
    if len(order) > 1 and not dry_run and not kind.real_plans(tried[0]["answer"]):
        tried.append(extract(c, have[order[1]], order[1], variant, use_llm_locator, dry_run, kind))
    if dry_run:
        g = tried[0]
        s = g["selection"]
        return finish("dry_run", f"{g['source']}: {s.method}, {len(s.selected_pages)} page(s)"
                      + (f", {order[1]} report too if no plan" if len(order) > 1 else ""),
                      method=s.method, pages_selected=len(s.selected_pages),
                      total_pages=s.total_pages, chars=len(g["text"] or ""),
                      prompt_tokens=(len(instruction) + len(g["text"] or "")) // 4)
    answered = [g for g in tried if g["answer"] is not None]
    if not answered:
        s = tried[-1]["selection"]
        return finish("no_text", s.notes, method=s.method, total_pages=s.total_pages)
    # the answer with real plans; else the remuneration report's 'No LTIP' (the document
    # that has to disclose the plans states it there: Warimpex, Kapsch, Brioschi); else
    # the annual report's answer
    chosen = (next((g for g in answered if kind.real_plans(g["answer"])), None)
              or next((g for g in answered if g["source"] == "remuneration"
                       and kind.has_plans(g["answer"])), None)
              or answered[0])
    other = next((g for g in answered if g is not chosen), None)

    answer, route, report = chosen["answer"], chosen["route"], chosen["report"]
    selection, year, flags = chosen["selection"], chosen["year"], chosen["flags"]
    plans = kind.has_plans(answer)
    deep_used = route.get("tier") == "deep"
    n_err = len(lti_checks.errors(flags))
    sel = {"method": selection.method, "pages_selected": len(selection.selected_pages),
           "total_pages": selection.total_pages, "chars": len(chosen["text"]), "fiscal_year": year}
    meta = {
        # the handover's fields
        "schema_version": version, "model": route.get("model"),
        "pro_fallback_used": bool(route.get("moved_up_from")),
        "pro_confirmed_empty": deep_used and not plans,
        "company": c.company_name, "year": int(year) if year.isdigit() else year,
        "language": chosen["language"], "source_file": report["file_name"],
        "selection": selection.to_dict(),
        "elapsed_seconds": round(time.monotonic() - started, 1),
        # this repo's
        "kind": kind.name, "variant": variant, "section_key": section_key,
        "company_id": c.company_id,
        "country": c.country, "match_type": c.match_type,
        "source": chosen["source"], "other_source": _other(other, kind),
        "report_path": report["path"], "report_key": chosen["report_key"], "route": route,
        "prompt_tokens": sum(g["tokens"].prompt for g in answered),
        "completion_tokens": sum(g["tokens"].completion for g in answered),
        "cached": all(g["cached"] for g in answered),
        "check_errors": n_err, "check_warnings": len(flags) - n_err}
    doc = {section_key: answer, "_extraction_meta": meta,
           "_checks": {"summary": lti_checks.summary(flags),
                       "flags": [f.as_dict() for f in flags]}}
    status = status_of(plans, n_err, deep_used)
    notes = []
    if route.get("moved_up_from"):
        notes.append(f"deep model asked: {route['reason']}")
    if other:
        notes.append(f"{chosen['source']} report used; {other['source']} report also read")
    row.update(source_file=report["file_name"], format=report["format"])
    return finish(status, "; ".join(notes), doc, source=chosen["source"],
                  **kind.counts(answer), errors=n_err, warnings=len(flags) - n_err, flags=_flag_text(flags),
                  model=route.get("model", ""), moved_up="yes" if route.get("moved_up_from") else "",
                  prompt_tokens=meta["prompt_tokens"], completion_tokens=meta["completion_tokens"],
                  cached=meta["cached"], **sel)


def _other(g: dict | None, kind: "Kind | None" = None) -> dict | None:
    """The report read but not used, in short: what it gave and which model answered."""
    if g is None:
        return None
    return {"source": g["source"], "source_file": g["report"]["file_name"],
            "report_key": g["report_key"], "method": g["selection"].method,
            "plans": [(kind or LTI_KIND).plan_brief(p) for p in g["answer"].get("plans") or []],
            "route": g["route"], "checks": lti_checks.summary(g["flags"])}


def status_of(plans: bool, errors: int, deep_used: bool) -> str:
    """ok: a plan and no error-level check. A problem the deep model was asked about is
    final (no_plans, ok_with_errors); one it was not asked about yet is *_unconfirmed
    and asked again on the next run."""
    if not plans:
        return "no_plans" if deep_used else "no_plans_unconfirmed"
    if errors:
        return "ok_with_errors" if deep_used else "check_errors_unconfirmed"
    return "ok"


def _flag_text(flags) -> str:
    return "; ".join(f"{k} {v}" for k, v in lti_checks.summary(flags).items())


def summary_row(doc: dict, kind: "Kind | None" = None) -> dict:
    """A summary row from a saved companies/<id>.json."""
    kind = kind or LTI_KIND
    meta = doc.get("_extraction_meta")
    if meta is None:                                   # no report, duplicate: the row itself
        return doc
    answer = doc.get(meta.get("section_key", ""), {})
    sel = meta.get("selection") or {}
    plans = kind.has_plans(answer)
    checks = doc.get("_checks") or {}
    return {"company_id": meta.get("company_id"), "company_name": meta.get("company"),
            "country": meta.get("country"), "match_type": meta.get("match_type"),
            "status": status_of(plans, meta.get("check_errors") or 0,
                                (meta.get("route") or {}).get("tier") == "deep"),
            "errors": meta.get("check_errors"), "warnings": meta.get("check_warnings"),
            "flags": "; ".join(f"{k} {v}" for k, v in (checks.get("summary") or {}).items()),
            "source": meta.get("source", "annual"),
            "source_file": meta.get("source_file"), "fiscal_year": meta.get("year"),
            "method": sel.get("method"), "pages_selected": len(sel.get("selected_pages") or []),
            "total_pages": sel.get("total_pages"), **kind.counts(answer),
            "model": meta.get("model"), "moved_up": "yes" if meta.get("pro_fallback_used") else "",
            "prompt_tokens": meta.get("prompt_tokens"),
            "completion_tokens": meta.get("completion_tokens"), "cached": meta.get("cached"),
            "seconds": meta.get("elapsed_seconds")}


# --- the run --------------------------------------------------------------------------------

def find_lti_reports(companies: list[Company], lib) -> None:
    """Each company's annual report (c.report, pay_roles.find_reports) and remuneration
    report (c.rem_report), both from the local folder."""
    find_reports(companies, lib, "annual")
    for c in companies:
        reports, _ = rl.local_reports(lib, c.company_name, c.country, c.lei or None)
        r = reports.get("Remuneration")
        c.rem_report = asdict(r) if r else None

def _worker(c: Company, variant: str, run_dir: Path, dry_run: bool, locator: bool,
            kind: "Kind | None" = None) -> dict:
    try:
        return run_company(c, variant, run_dir, dry_run, locator, kind)
    except Exception as e:  # noqa: BLE001 - one company's failure must not stop the run
        log.exception("%s failed", c.company_id)
        if not dry_run:
            err = run_dir / "companies" / f"{c.company_id}.error.json"
            err.parent.mkdir(parents=True, exist_ok=True)
            err.write_text(json.dumps({"company_id": c.company_id, "error": repr(e)[:2000],
                                       "api_error": _api_error(e)},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
        return {"company_id": c.company_id, "company_name": c.company_name,
                "country": c.country, "status": "error", "note": repr(e)[:300],
                "api_error": _api_error(e)}


def _api_error(e: Exception) -> bool:
    """The AI call itself failed (sign-in, quota, network), not the report: the handover's
    ExtractionCallError. A failed answer is not an empty one, so it is never saved as done."""
    import openai
    kinds: tuple = (openai.APIError, ConfigError)
    try:
        from google.auth.exceptions import GoogleAuthError
        kinds += (GoogleAuthError,)
    except ImportError:
        pass
    return isinstance(e, kinds)


def _worker_init(dry_run: bool = False) -> None:
    _setup_logging()
    if dry_run:
        from . import ocr
        ocr.ENABLED = False


def _setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "openai", "urllib3", "google"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def write_summary(run_dir: Path, companies: list[Company], rows: dict[str, dict],
                  kind: "Kind | None" = None) -> Path:
    path = run_dir / "summary.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=SUMMARY_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for c in companies:
            row = rows.get(c.company_id)
            if row is None:
                done = run_dir / "companies" / f"{c.company_id}.json"
                failed = done.with_suffix(".error.json")
                if done.exists():
                    row = summary_row(json.loads(done.read_text(encoding="utf-8")), kind)
                elif failed.exists():
                    row = {"company_id": c.company_id, "company_name": c.company_name,
                           "country": c.country, "status": "error",
                           "note": json.loads(failed.read_text(encoding="utf-8"))["error"][:300]}
                else:
                    row = {"company_id": c.company_id, "company_name": c.company_name,
                           "country": c.country, "status": "not_run"}
            w.writerow(row)
    return path


def to_do(companies: list[Company], run_dir: Path, force: bool, retry_failed: bool,
          kind: "Kind | None" = None) -> list[Company]:
    """The companies this run still has to do: not done (the handover's rule), not failed
    (unless --retry-failed); a company without a report or a duplicate is done once written."""
    out = []
    for c in companies:
        done = run_dir / "companies" / f"{c.company_id}.json"
        failed = done.with_suffix(".error.json")
        if not force:
            if done.exists() and is_done(done, kind):
                continue
            if failed.exists() and not retry_failed:
                continue
        out.append(c)
    return out


def main(argv: list[str] | None = None, kind: "Kind | None" = None) -> int:
    kind = kind or LTI_KIND
    p = argparse.ArgumentParser(prog=kind.prog, description=kind.description)
    p.add_argument("--variant", choices=sorted(kind.variants), default=kind.default_variant,
                   help="LTI: named (default; participants by name, as the handover ran it) "
                        "or anonymised (participant groups only)")
    p.add_argument("--companies", type=Path, default=DEFAULT_COMPANIES)
    p.add_argument("--countries", default="", help="ISO-2 codes, comma-separated (default: all)")
    p.add_argument("--only", default="", help="company_ids, comma-separated")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--run-id", default="", help="resume this run (default: a new one)")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--force", action="store_true", help="run companies already done again")
    p.add_argument("--retry-failed", action="store_true")
    p.add_argument("--dry-run", action="store_true",
                   help="find and read the reports and pick the pages by keyword, but ask no AI")
    p.add_argument("--md-only", action="store_true",
                   help="read indexed report .md files only; skip reports without one")
    p.add_argument("--model", default="",
                   help="one Vertex model for every question of this run (turns moving up off)")
    p.add_argument("--no-escalate", action="store_true",
                   help="never ask the deep model again when no plan is found")
    p.add_argument("--no-llm-locator", action="store_true",
                   help="pick pages by keyword only, else read the whole report")
    args = p.parse_args(argv)
    if args.md_only:
        os.environ["REPORTS_MD_ONLY"] = "1"
    if args.model:                  # before any AI client exists; workers inherit it
        os.environ["VERTEX_MODEL_OVERRIDE"] = args.model
    if args.no_escalate:
        os.environ["LLM_NO_ESCALATE"] = "1"
    _setup_logging()

    root = rl.default_root()
    if not root:
        print("ERROR: LOCAL_REPORTS_DIR is not set: the reports folder is the only source",
              file=sys.stderr)
        return 1
    if not args.companies.is_file():
        print(f"ERROR: no company list at {args.companies}", file=sys.stderr)
        return 1
    if args.dry_run:
        from . import ocr
        ocr.ENABLED = False         # OCR reads scans with the AI: a dry run reports them instead

    countries = {c.strip().upper() for c in args.countries.split(",") if c.strip()}
    only = {c.strip() for c in args.only.split(",") if c.strip()}
    companies = read_companies(args.companies, countries, only, args.limit)
    lib = rl.ReportRetriever(root)
    find_lti_reports(companies, lib)
    if args.md_only:
        for c in companies:
            for report in (c.report, c.rem_report):
                if report and lib.markdown_for_path(report["path"]) is None:
                    c.no_md_file = report["file_name"]
                    break
    found = [c for c in companies if c.report]
    rem = [c for c in companies if getattr(c, "rem_report", None)]
    first, then = kind.sources
    print(f"{len(companies)} companies; annual report on disk for {len(found)}, remuneration "
          f"report for {len(rem)} (the {first} report first; the {then} report when it gives "
          f"no {kind.label} plan, or there is no {first} report); "
          f"{sum(1 for c in companies if c.duplicate_of)} share a report with another")
    for c in companies:
        if c.report and c.report["country"] != c.country:
            print(f"  check: {c.company_name} ({c.country}) -> {c.report['file_name']} "
                  f"[{c.match_type}]")

    run_id = args.run_id or f"{dt.datetime.now():%Y%m%d-%H%M}_{args.variant}"
    run_dir = kind.runs_dir() / run_id
    if args.md_only:
        reviews = []
        for c in companies:
            report_file = c.no_md_file or ""
            reason = (f"no .md for {report_file}" if report_file else
                      "no annual report" if not c.report and not c.rem_report else "")
            if reason:
                reviews.append({"company_id": c.company_id, "name": c.company_name,
                                "country": c.country, "mode": kind.name,
                                "reason": reason, "report_file": report_file})
        run_review.write_csv(run_dir / "not_run_review.csv", reviews)
        print(f"Review file: {run_dir / 'not_run_review.csv'}")
    todo = companies if args.dry_run else to_do(companies, run_dir, args.force,
                                                args.retry_failed, kind)
    schema, instruction, section_key, version = kind.variants[args.variant]
    meta = {"run_id": run_id, "kind": kind.name, "variant": args.variant,
            "schema_version": version, "sources": list(kind.sources),
            "section_key": section_key,
            "instruction_sha": hashlib.sha1(instruction.encode()).hexdigest()[:12],
            "companies_file": str(args.companies), "countries": sorted(countries),
            "only": sorted(only), "reports_folder": root,
            "models": {t: models.model_for_tier(t) for t in models.TIERS},
            "escalation": models.escalation_on(), "llm_locator": not args.no_llm_locator,
            "git_commit": git_commit(),
            "started": dt.datetime.now().isoformat(timespec="seconds")}
    if not args.dry_run:
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "run.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"run {run_id}: {len(todo)} to do, {len(companies) - len(todo)} already done"
          + (" (dry run: no AI calls, nothing written)" if args.dry_run else ""))

    rows: dict[str, dict] = {}
    locator = not args.no_llm_locator
    errors_in_a_row = 0
    stopped = False

    def record(row: dict) -> bool:
        """Keep the row; True when the run should stop (the circuit breaker)."""
        nonlocal errors_in_a_row
        rows[row["company_id"]] = row
        _progress(row, len(rows), len(todo))
        errors_in_a_row = errors_in_a_row + 1 if row.get("api_error") else 0
        return errors_in_a_row >= MAX_CONSECUTIVE_CALL_ERRORS

    if max(1, args.workers) == 1:
        for c in todo:
            if record(_worker(c, args.variant, run_dir, args.dry_run, locator, kind)):
                stopped = True
                break
    else:
        with ProcessPoolExecutor(max_workers=args.workers, initializer=_worker_init,
                                 initargs=(args.dry_run,)) as pool:
            futures = [pool.submit(_worker, c, args.variant, run_dir, args.dry_run, locator,
                                   kind) for c in todo]
            for f in as_completed(futures):
                if record(f.result()):
                    stopped = True
                    for other in futures:
                        other.cancel()
                    break
    if stopped:
        print(f"\nSTOPPED: {MAX_CONSECUTIVE_CALL_ERRORS} AI calls failed in a row; usually an "
              "expired sign-in. Run `gcloud auth application-default login`, then the same "
              f"command with --run-id {run_id} --retry-failed resumes.")

    statuses: dict[str, int] = {}
    for row in rows.values():
        s = row.get("status", "").split(":")[0]
        statuses[s] = statuses.get(s, 0) + 1
    print("statuses: " + ", ".join(f"{k} {v}" for k, v in sorted(statuses.items())))
    if args.dry_run:
        tokens = sum(int(r.get("prompt_tokens") or 0) for r in rows.values())
        print(f"estimated prompt tokens: {tokens:,} for {statuses.get('dry_run', 0)} AI call(s) "
              "(output tokens, the page locator and deep retries not estimated)")
        return 0
    meta["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    meta["statuses"] = statuses
    meta["stopped_after_api_errors"] = stopped
    (run_dir / "run.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"summary: {write_summary(run_dir, companies, rows, kind)}")
    return 1 if statuses.get("error") or stopped else 0


def _progress(row: dict, n: int, total: int) -> None:
    parts = [f"{row.get('plans', 0)} plan(s)"]
    if row.get("participation") != "":           # STI has no participation table
        parts.append(f"{row.get('participation', 0)} participation")
    parts.append(f"{row.get('criteria', 0)} criteria")
    extra = " " + ", ".join(parts) if row.get("plans") else ""
    if row.get("flags"):
        extra += f" [{row['flags']}]"
    print(f"[{n}/{total}] {row.get('company_name')}: {row.get('status')}{extra}"
          + (f" ({row['note']})" if row.get("note") else ""), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
