"""PDF_FAST_PAGES: long PDFs get the layout conversion only on their pay pages."""
import pymupdf

from extractor import scraper


class FakeDoc:
    def __init__(self, toc):
        self.toc = toc

    def get_toc(self, simple=True):
        return self.toc


def test_pay_pages_keeps_pay_pages_neighbours_and_toc_section():
    texts = ["cover"] * 20
    texts[5] = "Remuneration report: salary, bonus and pension of the CEO"
    toc = [[1, "Financial statements", 10], [1, "Vergütungsbericht", 14], [1, "Notes", 17]]
    got = scraper.pay_pages(FakeDoc(toc), texts)
    assert {4, 5, 6} <= set(got)                    # the pay page and one page either side
    assert {13, 14, 15} <= set(got)                 # TOC section pages 14-16 (0-based 13-15)
    assert 0 not in got and 19 not in got


def _pdf(tmp_path, n=70, pay=(30,)):
    doc = pymupdf.open()
    for i in range(n):
        page = doc.new_page()
        text = (f"Page {i + 1}. Remuneration of the board: salary 100, bonus 50, pension 10."
                if i in pay else f"Page {i + 1}. Revenue grew in the period.")
        page.insert_text((72, 72), text)
    path = tmp_path / "ar.pdf"
    doc.save(path)
    return path


def test_fast_mode_returns_every_page_in_order(tmp_path, monkeypatch):
    path = _pdf(tmp_path)
    monkeypatch.setenv("PDF_FAST_PAGES", "1")
    pages = scraper.pdf_to_pages(path)
    assert [p.number for p in pages] == list(range(1, 71))
    assert "Remuneration" in pages[30].text and "Revenue" in pages[0].text


def test_short_pdfs_and_fast_off_convert_in_full(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_FAST_PAGES", "1")
    short = _pdf(tmp_path, n=5, pay=(2,))
    assert len(scraper.pdf_to_pages(short)) == 5
    monkeypatch.delenv("PDF_FAST_PAGES")
    assert not scraper.pdf_fast()
