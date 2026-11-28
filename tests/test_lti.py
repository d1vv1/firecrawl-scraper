"""LTI runner (extractor/lti.py): company list -> annual report on disk -> LTI pages ->
AI (deep again when no plan) -> companies/<id>.json, summary.csv, run.json; resume, the
done rule, the circuit breaker. No network: reports, pages and the AI are fakes."""

import csv
import json
from types import SimpleNamespace

import openai
import pytest

from extractor import llm, lti, lti_schema, lti_sections, models
from extractor import pay_roles as pr
from extractor import report_library as rl
from extractor.scraper import Page

STD, DEEP = "google/gemini-2.5-flash", "google/gemini-3.1-pro-preview"
FIXTURE = json.loads(open("tests/fixtures/lti_example_named.json", encoding="utf-8").read())
PLANS = FIXTURE["EuropeanLTINamedExtraction"]                 # 1 plan, 10 rows, 3 criteria
EMPTY = {"plans": [], "participation": [], "performance_criteria": [], "source_quotes": [],
         "attention_flags": []}
LTI_PAGE = ("Remuneration report. The long-term incentive plan (LTIP) grants performance "
            "share units; vesting after three years subject to relative TSR.")


def report(name, country="SE", fmt="pdf"):
    return rl.Report(company=name, country=country, region="Nordics", report_type="Annual",
                     format=fmt, file_name=f"{country}_{name}_FY2025_Annual.{fmt}",
                     path=f"/reports/{name}.{fmt}", lei=None, cdp_company_id=None,
                     period_end="2025-12-31", drive_link=None, in_scope_28Oct="yes")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Companies Acme (plans), Beta (plans only from deep), Gamma (none anywhere), Noreport,
    and Acme B (the same annual report as Acme)."""
    companies = tmp_path / "companies.csv"
    with companies.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["company_id", "company_name", "country", "lei"])
        for cid, name in (("acme", "Acme AB"), ("beta", "Beta AB"), ("gamma", "Gamma AB"),
                          ("noreport", "Noreport AB"), ("acme-b", "Acme B")):
            w.writerow([cid, name, "SE", ""])
    reports = {"Acme AB": report("Acme"), "Acme B": report("Acme"), "Beta AB": report("Beta"),
               "Gamma AB": report("Gamma")}
    rems: dict = {}                      # remuneration reports: per test (state.rems)

    def local_reports(lib, name, country, lei):
        found = {}
        if name in reports:
            found["Annual"] = reports[name]
        if name in rems:
            found["Remuneration"] = rems[name]
        return found, "name-exact" if found else ""
    monkeypatch.setattr(pr.rl, "local_reports", local_reports)
    monkeypatch.setattr(rl, "default_root", lambda: str(tmp_path / "reports"))
    monkeypatch.setattr(rl, "ReportRetriever", lambda root: None)
    monkeypatch.setattr(lti_sections, "read_report", lambda path, fmt: (
        [Page(i, LTI_PAGE if i in (5, 6, 7) else "Revenue grew.") for i in range(1, 30)], [],
        "pdf_" + path.stem.lower()))
    for mod in (lti, lti_sections):
        monkeypatch.setattr(mod, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(lti, "RUNS_DIR", tmp_path / "runs")

    s = SimpleNamespace(llm_provider="vertex", vertex_model=STD, foundry_deployment=None)
    monkeypatch.setattr(models, "load_settings", lambda: s)
    monkeypatch.setattr(llm, "load_settings", lambda: s)
    for k in ("LLM_MODEL_SMALL", "LLM_MODEL_STANDARD", "LLM_MODEL_DEEP",
              "VERTEX_MODEL_OVERRIDE", "LLM_NO_ESCALATE"):
        monkeypatch.delenv(k, raising=False)

    state = SimpleNamespace(calls=[], fail=set(), rems=rems, reports=reports)
    answers = state.answers = {("Acme AB", STD): PLANS, ("Beta AB", DEEP): PLANS}

    def call_llm(system, user, schema, **kw):
        model = kw.get("model", STD)
        if schema is lti_sections.SectionRanges:                  # the page locator
            state.calls.append((user.split("Company: ")[1].splitlines()[0] + " pages", model))
            return schema(ranges=[])
        company = user.split("company=")[1].split(";")[0]
        if "remuneration report for fiscal year" in user:          # the remuneration report
            company += " rem"
        state.calls.append((company, model))
        if company in state.fail:
            raise openai.APIConnectionError(request=None)
        llm.log.info("LLM %s: %d prompt + %d completion tokens", schema.__name__, 900, 100)
        return schema.model_validate(answers.get((company, model), EMPTY))
    monkeypatch.setattr(llm, "call_llm", call_llm)
    state.run = lambda *a: lti.main(["--companies", str(companies), "--run-id", "r1", *a])
    state.dir = tmp_path / "runs" / "r1"
    state.doc = lambda cid: json.loads((state.dir / "companies" / f"{cid}.json").read_text(encoding="utf-8"))
    return state


def test_run_end_to_end(env):
    assert env.run() == 0
    # Acme: standard found plans; Beta: deep again; Gamma: deep confirmed none
    assert env.calls == [("Acme AB", STD), ("Beta AB", STD), ("Beta AB", DEEP),
                         ("Gamma AB", STD), ("Gamma AB", DEEP)]
    acme = env.doc("acme")
    meta = acme["_extraction_meta"]
    lti_schema.EuropeanLTINamedExtraction.model_validate(acme["EuropeanLTINamedExtraction"])
    assert len(acme["EuropeanLTINamedExtraction"]["plans"]) == 1
    assert meta["schema_version"] == "eu_named_v1.1" and meta["model"] == STD
    assert meta["pro_fallback_used"] is False and meta["pro_confirmed_empty"] is False
    assert meta["year"] == 2025 and meta["language"] == "SV"
    assert meta["source_file"] == "SE_Acme_FY2025_Annual.pdf"
    assert meta["selection"]["method"] == "keyword" and meta["selection"]["selected_pages"] == [5, 6, 7]
    assert meta["prompt_tokens"] == 900 and meta["completion_tokens"] == 100

    beta = env.doc("beta")["_extraction_meta"]
    assert beta["model"] == DEEP and beta["pro_fallback_used"] and not beta["pro_confirmed_empty"]
    assert beta["route"]["moved_up_from"] == STD and beta["route"]["reason"] == "no LTI plan found"
    gamma = env.doc("gamma")["_extraction_meta"]
    assert gamma["pro_fallback_used"] and gamma["pro_confirmed_empty"]

    rows = {r["company_id"]: r for r in csv.DictReader(
        (env.dir / "summary.csv").open(encoding="utf-8-sig"))}
    assert {k: r["status"] for k, r in rows.items()} == {
        "acme": "ok", "beta": "ok", "gamma": "no_plans", "noreport": "no_report",
        "acme-b": "duplicate_of:acme"}
    assert rows["acme"]["plans"] == "1" and rows["acme"]["participation"] == "10"
    assert rows["beta"]["moved_up"] == "yes"
    run = json.loads((env.dir / "run.json").read_text(encoding="utf-8"))
    assert run["variant"] == "named" and run["schema_version"] == "eu_named_v1.1"
    assert run["models"]["deep"] == DEEP and run["statuses"]["ok"] == 2


def test_prompt_is_the_handovers(env):
    seen = []
    orig = llm.call_llm
    llm.call_llm = lambda s, u, schema, **kw: seen.append((s, u)) or orig(s, u, schema, **kw)
    try:
        env.run("--only", "acme")
    finally:
        llm.call_llm = orig
    system, user = seen[0]
    assert system == lti_schema._INSTRUCTION_NAMED
    assert user.startswith("Document metadata: company=Acme AB; annual report for fiscal year "
                           "2025; source language=SV; source file=SE_Acme_FY2025_Annual.pdf"
                           "\n\nDocument content:\n--- Page 4 ---")


def test_resume_asks_nothing_twice(env, capsys):
    env.run()
    n = len(env.calls)
    capsys.readouterr()
    assert env.run() == 0 and len(env.calls) == n              # every company done
    assert "run r1: 0 to do, 5 already done" in capsys.readouterr().out
    out = env.run("--force")                                      # all again: from the cache
    assert out == 0 and len(env.calls) == n


def test_a_failed_call_is_never_saved_as_done(env):
    env.fail.add("Beta AB")
    assert env.run() == 1                                         # an error: exit 1
    err = json.loads((env.dir / "companies" / "beta.error.json").read_text(encoding="utf-8"))
    assert err["api_error"] is True
    assert not (env.dir / "companies" / "beta.json").exists()
    env.fail.clear()
    n = len(env.calls)
    env.run()                                                     # failed: not retried
    assert len(env.calls) == n
    env.run("--retry-failed")                                     # only Beta asked again
    assert env.calls[n:] == [("Beta AB", STD), ("Beta AB", DEEP)]
    assert env.doc("beta")["_extraction_meta"]["model"] == DEEP
    assert not (env.dir / "companies" / "beta.error.json").exists()


def test_no_plans_without_the_deep_model_is_asked_again(env):
    env.run("--no-escalate", "--only", "gamma")
    assert env.doc("gamma")["_extraction_meta"]["pro_confirmed_empty"] is False
    assert env.calls == [("Gamma AB", STD)]
    import os
    os.environ.pop("LLM_NO_ESCALATE", None)
    env.run("--only", "gamma")                  # not done: asked again, now deep too
    assert env.calls[1:] == [("Gamma AB", DEEP)]                 # standard from the cache
    assert env.doc("gamma")["_extraction_meta"]["pro_confirmed_empty"] is True


def test_circuit_breaker(env, monkeypatch, capsys):
    env.fail.update({"Acme AB", "Beta AB", "Gamma AB"})
    monkeypatch.setattr(lti, "MAX_CONSECUTIVE_CALL_ERRORS", 2)
    assert env.run() == 1
    assert [c for c, _ in env.calls] == ["Acme AB", "Beta AB"]   # stopped before Gamma
    assert "STOPPED" in capsys.readouterr().out
    assert json.loads((env.dir / "run.json").read_text())["stopped_after_api_errors"] is True


def test_dry_run_asks_and_writes_nothing(env, monkeypatch):
    from extractor import ocr
    monkeypatch.setattr(ocr, "ENABLED", True)        # main turns OCR off: put it back after
    assert env.run("--dry-run") == 0
    assert ocr.ENABLED is False
    assert env.calls == [] and not env.dir.exists()


def test_anonymised_variant(env):
    env.run("--variant", "anonymised", "--only", "gamma")
    doc = env.doc("gamma")
    assert "EuropeanLTIExtraction" in doc and doc["_extraction_meta"]["schema_version"] == "eu_v1.2"


def test_one_deep_call_per_company(env, monkeypatch):
    """The locator would move up too if it could; its ceiling keeps the deep call for LTI."""
    monkeypatch.setattr(lti_sections, "read_report", lambda path, fmt: (
        [Page(i, "Revenue grew.") for i in range(1, 30)], [], "pdf_x"))
    env.run("--only", "gamma")
    assert [m for c, m in env.calls] == [STD, STD, DEEP]          # locator, lti, lti deep


# --- the checks (step 6) -----------------------------------------------------------------

def broken(plans=PLANS):
    """PLANS with a participation row pointing at a plan that does not exist."""
    a = json.loads(json.dumps(plans))
    a["participation"][0]["plan_id"] = 99
    return a


def test_a_failed_check_asks_the_deep_model(env):
    env.answers[("Acme AB", STD)] = broken()
    env.answers[("Acme AB", DEEP)] = PLANS
    assert env.run("--only", "acme") == 0
    assert env.calls == [("Acme AB", STD), ("Acme AB", DEEP)]
    doc = env.doc("acme")
    assert doc["_extraction_meta"]["route"]["reason"].startswith("LTI check: plan_id_orphan")
    assert doc["_extraction_meta"]["check_errors"] == 0 and doc["_checks"]["summary"].get(
        "plan_id_orphan") is None
    row = next(csv.DictReader((env.dir / "summary.csv").open(encoding="utf-8-sig")))
    assert row["status"] == "ok" and row["errors"] == "0" and row["moved_up"] == "yes"


def test_the_deep_answer_is_final_even_with_errors(env, capsys):
    env.answers[("Acme AB", STD)] = env.answers[("Acme AB", DEEP)] = broken()
    env.run("--only", "acme")
    doc = env.doc("acme")
    assert doc["_checks"]["summary"]["plan_id_orphan"] == 1
    flag = next(f for f in doc["_checks"]["flags"] if f["code"] == "plan_id_orphan")
    assert flag == {"code": "plan_id_orphan", "severity": "error", "table": "participation",
                    "row": 0, "field": "plan_id",
                    "message": "plan_id 99 is not in the plans table"}
    row = next(csv.DictReader((env.dir / "summary.csv").open(encoding="utf-8-sig")))
    assert row["status"] == "ok_with_errors" and row["errors"] == "1"
    assert "plan_id_orphan 1" in row["flags"]
    n = len(env.calls)
    capsys.readouterr()
    env.run("--only", "acme")                      # done: the deep model answered
    assert len(env.calls) == n and "0 to do" in capsys.readouterr().out


def test_errors_without_the_deep_model_are_asked_again(env, monkeypatch):
    env.answers[("Acme AB", STD)] = broken()
    env.answers[("Acme AB", DEEP)] = PLANS
    env.run("--only", "acme", "--no-escalate")
    assert env.calls == [("Acme AB", STD)]
    assert next(csv.DictReader((env.dir / "summary.csv").open(encoding="utf-8-sig")))[
        "status"] == "check_errors_unconfirmed"
    monkeypatch.delenv("LLM_NO_ESCALATE", raising=False)
    env.run("--only", "acme")                      # standard from the cache, deep only
    assert env.calls[1:] == [("Acme AB", DEEP)]
    assert env.doc("acme")["_extraction_meta"]["check_errors"] == 0


def test_warnings_never_ask_again(env):
    a = json.loads(json.dumps(PLANS))
    a["participation"][0]["currency"] = "Euro"
    env.answers[("Acme AB", STD)] = a
    env.run("--only", "acme")
    assert env.calls == [("Acme AB", STD)]
    assert env.doc("acme")["_checks"]["summary"]["currency_not_iso"] == 1


# --- the remuneration report when the annual report gives no plan ---------------------------

def rem_report(name):
    r = report(name)
    return rl.Report(**{**r.__dict__, "report_type": "Remuneration",
                        "file_name": f"SE_{name}_FY2025_Remuneration.pdf",
                        "path": f"/reports/{name}-rem.pdf"})


NO_LTIP = {**EMPTY, "plans": [{**PLANS["plans"][0], "plan_name": "No LTIP",
                               "plan_type": "No LTIP"}],
           "source_quotes": [{"field": "plan_type", "quote": "Revenue grew.", "reasoning": "x"}]}


def test_no_ltip_in_the_annual_report_reads_the_remuneration_report(env):
    env.rems["Gamma AB"] = rem_report("Gamma")
    env.answers[("Gamma AB", STD)] = NO_LTIP                     # quoted: no deep call
    env.answers[("Gamma AB rem", STD)] = PLANS
    assert env.run("--only", "gamma") == 0
    assert env.calls == [("Gamma AB", STD), ("Gamma AB rem", STD)]
    doc = env.doc("gamma")
    meta = doc["_extraction_meta"]
    assert meta["source"] == "remuneration"
    assert meta["source_file"] == "SE_Gamma_FY2025_Remuneration.pdf"
    assert len(doc["EuropeanLTINamedExtraction"]["plans"]) == 1
    assert meta["other_source"]["source"] == "annual"
    assert meta["other_source"]["plans"][0]["plan_type"] == "No LTIP"
    row = next(csv.DictReader((env.dir / "summary.csv").open(encoding="utf-8-sig")))
    assert row["status"] == "ok" and row["source"] == "remuneration"
    assert "annual report also read" in row["note"]


def test_plans_in_the_annual_report_leave_the_remuneration_report_unread(env):
    env.rems["Acme AB"] = rem_report("Acme")
    env.run("--only", "acme")
    assert env.calls == [("Acme AB", STD)]
    assert env.doc("acme")["_extraction_meta"]["source"] == "annual"
    assert env.doc("acme")["_extraction_meta"]["other_source"] is None


def test_no_ltip_in_both_keeps_the_remuneration_reports(env):
    env.rems["Gamma AB"] = rem_report("Gamma")
    env.answers[("Gamma AB", STD)] = env.answers[("Gamma AB rem", STD)] = NO_LTIP
    env.run("--only", "gamma")
    assert env.calls == [("Gamma AB", STD), ("Gamma AB rem", STD)]
    meta = env.doc("gamma")["_extraction_meta"]
    assert meta["source"] == "remuneration" and meta["other_source"]["source"] == "annual"


def test_no_plan_in_either_keeps_the_annual_answer(env):
    env.rems["Gamma AB"] = rem_report("Gamma")
    env.run("--only", "gamma")                  # nothing anywhere: deep on both
    assert env.calls == [("Gamma AB", STD), ("Gamma AB", DEEP), ("Gamma AB rem", STD)]
    meta = env.doc("gamma")["_extraction_meta"]
    assert meta["source"] == "annual" and meta["pro_confirmed_empty"] is True
    assert meta["other_source"]["route"]["tier"] == "standard"   # one deep call per company


def test_no_annual_report_reads_the_remuneration_report(env):
    env.rems["Noreport AB"] = rem_report("Noreport")
    env.answers[("Noreport AB rem", STD)] = PLANS
    env.run("--only", "noreport")
    assert env.calls == [("Noreport AB rem", STD)]
    meta = env.doc("noreport")["_extraction_meta"]
    assert meta["source"] == "remuneration" and meta["other_source"] is None


def test_a_rerun_asks_nothing_again(env, capsys):
    env.rems["Gamma AB"] = rem_report("Gamma")
    env.answers[("Gamma AB", STD)] = NO_LTIP
    env.answers[("Gamma AB rem", STD)] = PLANS
    env.run("--only", "gamma")
    n = len(env.calls)
    env.run("--only", "gamma", "--force")       # both answers from the cache
    assert len(env.calls) == n
    assert env.doc("gamma")["_extraction_meta"]["source"] == "remuneration"
