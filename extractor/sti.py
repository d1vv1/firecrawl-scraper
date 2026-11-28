"""STI (short-term incentive) plans from the reports on disk.

    python -m extractor.sti [--companies CSV] [--countries SE,DK] [--only id,...]
        [--limit N] [--run-id ID] [--workers N] [--force] [--retry-failed] [--dry-run]
        [--model M] [--no-escalate] [--no-llm-locator]

The LTI runner (extractor.lti) with the handover's remuneration benchmark schema
(sti_schema). What differs from LTI:
  - the remuneration report is read first, whole (as the handover's remuneration
    pipeline read it); the annual report, through the page finder with the STI profile
    (sti_sections), only when the remuneration report gives no STI plan or is missing;
  - the document metadata line is the handover's: "source=remuneration_report;
    filename=<file>" ("source=annual_report" for an annual report);
  - a plan is found when the answer has at least one STI row (the schema also returns
    the report's LTI plans; they are kept, labelled LTI);
  - the deep model is asked once when no STI plan is found or an error-level check
    fails (sti_checks: plan links, weights, ratios in percent form).

Output, per run in output/sti/<run_id>/: companies/<id>.json ({"RemunerationBenchmark":
{...}, "_extraction_meta": {...}, "_checks": {...}}), summary.csv, run.json; the same
statuses, resume and caching as extractor.lti (docs/lti_runbook.md).
"""

from __future__ import annotations

from .config import OUTPUT_DIR
from .lti import Kind, main as _main
from . import sti_checks, sti_schema, sti_sections

RUNS_DIR = OUTPUT_DIR / "sti"
VARIANTS = {"benchmark": (sti_schema.RemunerationExtraction, sti_schema.INSTRUCTION,
                          sti_schema.SECTION_KEY, sti_schema.SCHEMA_VERSION)}


def sti_plans(answer: dict | None) -> bool:
    """At least one STI plan row."""
    return any(p.get("plan_type") == "STI" for p in (answer or {}).get("plans") or [])


def checks(answer: dict, text: str | None, year: int | None, variant: str) -> list:
    """The STI checks (sti_checks): error-level ones send the answer to the deep model."""
    return sti_checks.check(answer, text, year, variant)


def _find(report: dict, source: str, company: str, country: str, locator: bool):
    return sti_sections.find_sti_sections(report["path"], report["format"], company, country,
                                          source, use_llm_fallback=locator)


def _metadata(company: str, year: str, language: str, file_name: str, source: str) -> str:
    """The handover's line (main_remuneration.process_single); for an annual report the
    same line naming it."""
    line = sti_schema.handover_metadata(file_name)
    return line if source == "remuneration" else line.replace("remuneration_report",
                                                              "annual_report")


def _counts(answer: dict) -> dict:
    plans = answer.get("plans") or []
    sti_ids = {p.get("plan_id") for p in plans if p.get("plan_type") == "STI"}
    return {"plans": len(sti_ids),
            "participation": "",
            "criteria": sum(1 for c in answer.get("criteria") or [] if c.get("plan_id") in sti_ids)}


STI_KIND = Kind(
    name="sti", label="STI", variants=VARIANTS, default_variant="benchmark",
    sources=("remuneration", "annual"), find=_find, metadata=_metadata,
    has_plans=sti_plans, real_plans=sti_plans, check=lambda *a: checks(*a),
    counts=_counts,
    plan_brief=lambda p: {"plan_name": p.get("plan_name"), "plan_type": p.get("plan_type"),
                          "plan_year": p.get("plan_year")},
    runs_dir=lambda: RUNS_DIR, prog="python -m extractor.sti",
    description="STI plans and criteria from the remuneration (or annual) reports on disk.")


def main(argv: list[str] | None = None) -> int:
    return _main(argv, STI_KIND)


if __name__ == "__main__":
    raise SystemExit(main())
