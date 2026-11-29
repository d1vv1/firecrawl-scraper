"""Per-company targets for pay_roles: the company list's `roles` and `fields` columns (CSV or
Excel) ask only those roles and/or pay fields for that company."""
import openpyxl
import pytest

from extractor import pay_roles as pr, pay_roles_prompts as prompts, ref_roles
from extractor.input_file import read_rows
from extractor.pay_roles_schema import CORE_FIELDS
from tests.test_ref_roles import write


@pytest.fixture
def ref(tmp_path):
    return ref_roles.load(write(tmp_path / "ref_roles.xlsx"))


@pytest.fixture
def req(ref):
    return pr.Request("role", list(CORE_FIELDS), ref.select("required"), "required", "auto", str(ref.path))


def company(roles="", fields=""):
    return pr.Company("acme", "Acme AG", "DE", "", roles_spec=roles, fields_spec=fields)


def test_no_target_keeps_the_run_request(req, ref):
    assert pr.company_request(company(), req, ref) is req


def test_roles_only(req, ref):
    r = pr.company_request(company(roles="cfo,deputy_ceo"), req, ref)
    assert (r.mode, r.roles, r.fields) == ("role", ["cfo", "deputy_ceo"], list(CORE_FIELDS))


def test_a_role_code_stands_for_its_details(req, ref):
    r = pr.company_request(company(roles="board_member"), req, ref)
    assert r.roles == ["non_executive_director", "supervisory_board_member"]


def test_fields_only(req, ref):
    r = pr.company_request(company(fields="base_salary, sti_paid"), req, ref)
    assert (r.mode, r.roles, r.fields) == ("field", [], ["base_salary", "sti_paid"])


def test_roles_and_fields(req, ref):
    r = pr.company_request(company(roles="ceo", fields="base_salary"), req, ref)
    assert (r.mode, r.roles, r.fields) == ("role", ["ceo"], ["base_salary"])
    # the prompt: only that field is defined, only that role is asked for
    system = prompts.system_prompt(r.mode, r.fields)
    assert "### base_salary" in system and "### sti_paid" not in system
    user = prompts.user_message(r.mode, company="Acme AG", source="x.pdf", what="the report", chunks=[],
                                ref=ref, country="DE", selected=r.roles)
    assert "Roles to extract" in user


@pytest.mark.parametrize("roles,fields,word", [("cheif", "", "cheif"), ("", "base_salaryy", "base_salaryy")])
def test_unknown_names_the_company(req, ref, roles, fields, word):
    with pytest.raises(ValueError, match=rf"Acme AG \(acme\).*{word}"):
        pr.company_request(company(roles, fields), req, ref)


def test_gapfill_ignores_targets(req, ref):
    gap = pr.Request("gapfill", [], [], "", "auto", str(ref.path))
    assert pr.company_request(company(roles="cfo"), gap, ref) is gap


def test_read_companies_from_excel(tmp_path):
    p = tmp_path / "list.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Companies"
    ws.append(["Company_ID", "company_name", "Country", "lei", "Roles", "fields"])
    ws.append(["acme", "Acme AG", "de", None, "cfo", None])
    ws.append(["beta", "Beta SA", "BE", None, None, "base_salary,sti_paid"])
    ws.append([123, "Gamma plc", "GB", None, None, None])       # a number typed as the id
    wb.save(p)
    cs = pr.read_companies(p, set(), set(), 0)
    assert [(c.company_id, c.country, c.roles_spec, c.fields_spec) for c in cs] == [
        ("acme", "DE", "cfo", ""), ("beta", "BE", "", "base_salary,sti_paid"), ("123", "GB", "", "")]


def test_read_companies_from_csv_with_semicolons(tmp_path):
    p = tmp_path / "list.csv"
    p.write_text("company_id;company_name;country;lei;roles;fields\nacme;Acme AG;DE;;ceo,cfo;base_salary\n",
                 encoding="utf-8")
    c = pr.read_companies(p, set(), set(), 0)[0]
    assert (c.roles_spec, c.fields_spec) == ("ceo,cfo", "base_salary")


def test_read_rows_takes_the_companies_sheet(tmp_path):
    p = tmp_path / "book.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "Notes"
    wb.active.append(["not", "this"])
    ws = wb.create_sheet("Companies")
    ws.append(["company_id", "company_name"])
    ws.append(["acme", "Acme AG"])
    ws.append([None, None])                                     # empty rows are skipped
    wb.save(p)
    assert read_rows(p) == [{"company_id": "acme", "company_name": "Acme AG"}]
