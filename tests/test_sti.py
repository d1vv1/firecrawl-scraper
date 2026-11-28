"""STI runner (extractor/sti.py = the LTI runner with the STI Kind): the remuneration
report first and whole, the annual report as fallback, the handover's metadata line, STI
plans counted, resume from the cache. No network: reports, pages and the AI are fakes."""

import csv
import json
from types import SimpleNamespace

import pytest

from extractor import llm, lti, lti_sections, models, sti, sti_schema
from extractor import pay_roles as pr
from extractor import report_library as rl
from extractor.scraper import Page

STD, DEEP = "google/gemini-2.5-flash", "google/gemini-3.1-pro-preview"
REPORT = {"company_name": "Acme AB", "publish_year": 2025, "financial_development_graph": False,
          "avg_base_salary_disclosed": False, "avg_variable_salary_disclosed": False,
          "deputy_ceo_remuneration_disclosed": None, "note": ""}


def plan(pid, kind, name):
    return {"plan_id": pid, "plan_type": kind, "plan_name": name, "plan_year": 2025,
            "plan_period_specifications": None, "target_group": "CEO",
            "max_pct_of_salary": 0.6, "max_shares": None, "total_achievement_pct_disclosed": True}


def crit(pid, ctype, w):
    return {"plan_id": pid, "criterion_name": ctype, "criterion_type": ctype,
            "is_exact_metric": True, "weight": w, "ongoing_target_level": None,
            "ongoing_min_level": None, "ongoing_max_level": None, "paid_target_level": None,
            "paid_min_level": None, "paid_max_level": None, "min_payout_pct": None,
            "target_payout_pct": None, "max_payout_pct": None, "achievement_pct": None,
            "achievement_value": None}


WITH_STI = {"report": REPORT, "plans": [plan(1, "STI", "STI 2025"), plan(2, "LTI", "LTIP 2025")],
            "criteria": [crit(1, "EBIT", 0.6), crit(1, "CASH_FLOW", 0.4), crit(2, "rTSR", 1.0)],
            "source_quotes": [], "attention_flags": []}
LTI_ONLY = {**WITH_STI, "plans": [plan(2, "LTI", "LTIP 2025")], "criteria": [crit(2, "rTSR", 1.0)]}
EMPTY = {**WITH_STI, "plans": [], "criteria": []}


def report(name, kind):
    return rl.Report(company=name, country="SE", region="Nordics", report_type=kind,
                     format="pdf", file_name=f"SE_{name}_FY2025_{kind}.pdf",
                     path=f"/reports/{name}-{kind}.pdf", lei=None, cdp_company_id=None,
                     period_end="2025-12-31", drive_link=None, in_scope_28Oct="yes")


@pytest.fixture
def env(tmp_path, monkeypatch):
    companies = tmp_path / "companies.csv"
    with companies.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["company_id", "company_name", "country", "lei"])
        for cid, name in (("acme", "Acme AB"), ("beta", "Beta AB"), ("gamma", "Gamma AB")):
            w.writerow([cid, name, "SE", ""])
    found = {"Acme AB": {"Annual": report("Acme", "Annual"),
                         "Remuneration": report("Acme", "Remuneration")},
             "Beta AB": {"Annual": report("Beta", "Annual"),
                         "Remuneration": report("Beta", "Remuneration")},
             "Gamma AB": {"Annual": report("Gamma", "Annual")}}
    monkeypatch.setattr(pr.rl, "local_reports", lambda lib, name, country, lei:
                        (found.get(name, {}), "name-exact" if name in found else ""))
    monkeypatch.setattr(rl, "default_root", lambda: str(tmp_path / "reports"))
    monkeypatch.setattr(rl, "ReportRetriever", lambda root: None)
    bonus = "Remuneration report. The annual bonus (STI) is capped at 60% of base salary."
    monkeypatch.setattr(lti_sections, "read_report", lambda path, fmt: (
        [Page(i, bonus if i in (5, 6, 7) else "Revenue grew.") for i in range(1, 20)], [],
        "pdf_" + path.stem.lower()))
    for mod in (lti, lti_sections):
        monkeypatch.setattr(mod, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(sti, "RUNS_DIR", tmp_path / "runs")
    s = SimpleNamespace(llm_provider="vertex", vertex_model=STD, foundry_deployment=None)
    monkeypatch.setattr(models, "load_settings", lambda: s)
    monkeypatch.setattr(llm, "load_settings", lambda: s)
    for k in ("LLM_MODEL_SMALL", "LLM_MODEL_STANDARD", "LLM_MODEL_DEEP",
              "VERTEX_MODEL_OVERRIDE", "LLM_NO_ESCALATE"):
        monkeypatch.delenv(k, raising=False)

    state = SimpleNamespace(calls=[], users=[], answers={
        ("Acme-Remuneration", STD): WITH_STI,
        ("Beta-Remuneration", STD): LTI_ONLY, ("Beta-Remuneration", DEEP): LTI_ONLY,
        ("Beta-Annual", STD): WITH_STI,
        ("Gamma-Annual", STD): WITH_STI})

    def call_llm(system, user, schema, **kw):
        model = kw.get("model", STD)
        if schema is lti_sections.SectionRanges:
            state.calls.append(("locator", model))
            return schema(ranges=[])
        assert system == sti_schema.INSTRUCTION and schema is sti_schema.RemunerationExtraction
        doc = user.split("filename=SE_")[1].split("_FY2025_")[0] + "-" + \
            user.split("_FY2025_")[1].split(".pdf")[0]
        state.calls.append((doc, model))
        state.users.append(user)
        llm.log.info("LLM %s: %d prompt + %d completion tokens", schema.__name__, 500, 50)
        return schema.model_validate(state.answers.get((doc, model), EMPTY))
    monkeypatch.setattr(llm, "call_llm", call_llm)
    state.run = lambda *a: sti.main(["--companies", str(companies), "--run-id", "r1", *a])
    state.dir = tmp_path / "runs" / "r1"
    state.doc = lambda cid: json.loads((state.dir / "companies" / f"{cid}.json").read_text(encoding="utf-8"))
    state.rows = lambda: {r["company_id"]: r for r in csv.DictReader(
        (state.dir / "summary.csv").open(encoding="utf-8-sig"))}
    return state


def test_remuneration_report_first_and_whole(env):
    assert env.run("--only", "acme") == 0
    assert env.calls == [("Acme-Remuneration", STD)]               # annual report not read
    assert env.users[0].startswith("Document metadata: source=remuneration_report; "
                                   "filename=SE_Acme_FY2025_Remuneration.pdf\n\nDocument content:\n"
                                   "--- Page 1 ---")
    doc = env.doc("acme")
    meta = doc["_extraction_meta"]
    assert set(doc) == {"RemunerationBenchmark", "_extraction_meta", "_checks"}
    assert meta["kind"] == "sti" and meta["source"] == "remuneration"
    assert meta["selection"]["method"] == "whole" and meta["schema_version"] == "rem_handover_2026-11-28"
    sti_schema.RemunerationExtraction.model_validate(doc["RemunerationBenchmark"])
    row = env.rows()["acme"]
    assert row["status"] == "ok" and row["plans"] == "1" and row["criteria"] == "2"


def test_no_sti_in_the_remuneration_report_reads_the_annual_report(env):
    env.run("--only", "beta")
    # remuneration: LTI rows only -> deep once; still none -> the annual report
    assert env.calls == [("Beta-Remuneration", STD), ("Beta-Remuneration", DEEP),
                         ("Beta-Annual", STD)]
    assert "source=annual_report; filename=SE_Beta_FY2025_Annual.pdf" in env.users[-1]
    meta = env.doc("beta")["_extraction_meta"]
    assert meta["source"] == "annual" and meta["other_source"]["source"] == "remuneration"
    assert meta["other_source"]["plans"] == [{"plan_name": "LTIP 2025", "plan_type": "LTI",
                                              "plan_year": 2025}]
    assert meta["selection"]["method"] == "keyword"               # the STI page finder
    assert env.rows()["beta"]["status"] == "ok"


def test_annual_report_only(env):
    env.run("--only", "gamma")
    assert env.calls == [("Gamma-Annual", STD)]
    assert env.doc("gamma")["_extraction_meta"]["source"] == "annual"


def test_no_sti_anywhere(env):
    env.answers.pop(("Gamma-Annual", STD))
    env.run("--only", "gamma")
    assert env.calls == [("Gamma-Annual", STD), ("Gamma-Annual", DEEP)]
    assert env.rows()["gamma"]["status"] == "no_plans"


def test_resume_and_cache(env, capsys):
    env.run()
    n = len(env.calls)
    capsys.readouterr()
    env.run()
    assert len(env.calls) == n and "0 to do, 3 already done" in capsys.readouterr().out
    env.run("--force")
    assert len(env.calls) == n


def test_dry_run(env, monkeypatch):
    from extractor import ocr
    monkeypatch.setattr(ocr, "ENABLED", True)
    assert env.run("--dry-run") == 0
    assert env.calls == [] and not env.dir.exists()


def test_run_json(env):
    env.run("--only", "acme")
    run = json.loads((env.dir / "run.json").read_text(encoding="utf-8"))
    assert run["kind"] == "sti" and run["sources"] == ["remuneration", "annual"]
    assert run["section_key"] == "RemunerationBenchmark"


def test_a_failed_check_asks_the_deep_model(env):
    broken = json.loads(json.dumps(WITH_STI))
    broken["plans"][0]["max_pct_of_salary"] = 60              # percent form
    env.answers[("Acme-Remuneration", STD)] = broken
    env.answers[("Acme-Remuneration", DEEP)] = WITH_STI
    env.run("--only", "acme")
    assert env.calls == [("Acme-Remuneration", STD), ("Acme-Remuneration", DEEP)]
    meta = env.doc("acme")["_extraction_meta"]
    assert meta["route"]["reason"].startswith("STI check: ratio_percent_form")
    assert meta["check_errors"] == 0 and env.rows()["acme"]["status"] == "ok"


def test_warnings_never_ask_again(env):
    na = json.loads(json.dumps(WITH_STI))
    na["criteria"][0]["paid_max_level"] = "N/A"
    env.answers[("Acme-Remuneration", STD)] = na
    env.run("--only", "acme")
    assert env.calls == [("Acme-Remuneration", STD)]
    assert env.doc("acme")["_checks"]["summary"] == {"na_as_text": 1}
