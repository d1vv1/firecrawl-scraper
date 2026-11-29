import csv

from extractor import run_review


def test_review_csv_and_workbook_share_the_expected_schema(tmp_path):
    row = {"company_id": "acme", "name": "Acme AG", "country": "DE", "mode": "pay",
           "reason": "no remuneration report", "report_file": ""}
    csv_path = run_review.write_csv(tmp_path / "pay" / "not_run_review.csv", [row])
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        assert next(csv.DictReader(fh)) == row
    xlsx_path = run_review.write_combined(tmp_path / "not_run_review.xlsx", [row])
    from openpyxl import load_workbook
    ws = load_workbook(xlsx_path, read_only=True).active
    assert list(next(ws.iter_rows(values_only=True))) == run_review.REVIEW_COLUMNS
    assert list(next(ws.iter_rows(min_row=2, values_only=True))) == [*list(row.values())[:-1], None]


def test_review_statuses_explain_missing_report_and_markdown():
    assert run_review.from_status("x", "X", "SE", "pay", "no_local_report",
                                  "annual_only:annual.pdf", "annual.pdf")["reason"] == \
        "no remuneration report"
    assert run_review.from_status("x", "X", "SE", "lti", "no_md",
                                  "no .md for annual.pdf", "annual.pdf")["reason"] == \
        "no .md for annual.pdf"
    assert run_review.from_status("x", "X", "SE", "pay", "ok") is None


def test_combined_review_removes_exact_duplicates(tmp_path):
    row = {key: "same" for key in run_review.REVIEW_COLUMNS}
    out = run_review.write_combined(tmp_path / "review.xlsx", [row, row])
    from openpyxl import load_workbook
    ws = load_workbook(out, read_only=True).active
    assert list(ws.values)[1:] == [tuple(row[key] for key in run_review.REVIEW_COLUMNS)]
