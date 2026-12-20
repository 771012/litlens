# -*- coding: utf-8 -*-
"""PDF 解析服务测试"""
import os
import pytest
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from src.services.pdf_parser import (
    extract_text_from_pdf,
    extract_pdf_metadata,
    get_page_count,
    save_uploaded_pdf,
)

MINIMAL_PDF = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>
endobj
4 0 obj
<< /Length 44 >>
stream
BT
/F1 12 Tf
100 700 Td
(Hello World) Tj
ET
endstream
endobj
5 0 obj
<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>
endobj
xref
0 6
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000266 00000 n 
0000000360 00000 n 
trailer
<< /Size 6 /Root 1 0 R >>
startxref
434
%%EOF"""


@pytest.fixture
def pdf_file(tmp_path):
    """创建临时 PDF 文件"""
    pdf_path = tmp_path / "test_paper.pdf"
    pdf_path.write_bytes(MINIMAL_PDF)
    return str(pdf_path)


class TestExtractText:
    """文本提取测试"""

    def test_extract_returns_string(self, pdf_file):
        text = extract_text_from_pdf(pdf_file)
        assert isinstance(text, str)

    def test_extract_contains_content(self, pdf_file):
        text = extract_text_from_pdf(pdf_file)
        assert "Hello World" in text or "Page" in text

    def test_extract_with_max_pages(self, pdf_file):
        text = extract_text_from_pdf(pdf_file, max_pages=1)
        assert isinstance(text, str)

    def test_extract_page_markers(self, pdf_file):
        text = extract_text_from_pdf(pdf_file)
        assert "--- Page 1 ---" in text


class TestExtractMetadata:
    """元数据提取测试"""

    def test_metadata_returns_dict(self, pdf_file):
        meta = extract_pdf_metadata(pdf_file)
        assert isinstance(meta, dict)

    def test_metadata_has_required_fields(self, pdf_file):
        meta = extract_pdf_metadata(pdf_file)
        assert "title" in meta
        assert "author" in meta
        assert "page_count" in meta
        assert "creation_date" in meta

    def test_metadata_page_count(self, pdf_file):
        meta = extract_pdf_metadata(pdf_file)
        assert meta["page_count"] == 1

    def test_metadata_title_fallback(self, pdf_file):
        meta = extract_pdf_metadata(pdf_file)
        assert meta["title"] != ""


class TestGetPageCount:
    """页数获取测试"""

    def test_page_count(self, pdf_file):
        count = get_page_count(pdf_file)
        assert count == 1

    def test_page_count_positive(self, pdf_file):
        count = get_page_count(pdf_file)
        assert count > 0


class TestSaveUploadedPdf:
    """上传保存测试"""

    def test_save_creates_file(self, tmp_path):
        mock_file = MagicMock()
        mock_file.name = "paper.pdf"
        mock_file.getbuffer.return_value = b"fake pdf content"
        target = str(tmp_path / "uploads")
        os.makedirs(target, exist_ok=True)
        path = save_uploaded_pdf(mock_file, target)
        assert os.path.exists(path)
        assert path.endswith("paper.pdf")

    def test_save_handles_duplicate(self, tmp_path):
        target = str(tmp_path / "uploads")
        os.makedirs(target, exist_ok=True)
        (Path(target) / "paper.pdf").write_bytes(b"existing")

        mock_file = MagicMock()
        mock_file.name = "paper.pdf"
        mock_file.getbuffer.return_value = b"new content"

        path = save_uploaded_pdf(mock_file, target)
        assert "_1" in path


def _fake_doc(metadata=None, first_text=""):
    doc = MagicMock()
    doc.metadata = metadata or {}
    page = MagicMock()
    page.get_text.return_value = first_text
    doc.__len__.return_value = 1
    doc.__getitem__.return_value = page
    return doc


@patch("src.services.pdf_parser.fitz.open")
def test_year_from_creation_date(mock_open):
    mock_open.return_value = _fake_doc(
        {"creationDate": "D:20230815123045+00'00'", "title": "T"}, "Some title"
    )
    meta = extract_pdf_metadata("/fake.pdf")
    assert meta["year"] == "2023"


@patch("src.services.pdf_parser.fitz.open")
def test_year_fallback_to_first_page(mock_open):
    mock_open.return_value = _fake_doc({"creationDate": ""}, "A Paper Published In 2024")
    meta = extract_pdf_metadata("/fake.pdf")
    assert meta["year"] == "2024"


@patch("src.services.pdf_parser.fitz.open")
def test_year_missing(mock_open):
    mock_open.return_value = _fake_doc({"creationDate": ""}, "No year here")
    meta = extract_pdf_metadata("/fake.pdf")
    assert meta["year"] == ""


def test_extract_authors_from_first_page():
    from src.services.pdf_parser import _extract_authors_from_first_page
    text = (
        "Attention Is All You Need\n\n"
        "Ashish Vaswani, Noam Shazeer, Niki Parmar, Jakob Uszkoreit\n"
        "Llion Jones, Aidan N. Gomez, Lukasz Kaiser, Illia Polosukhin\n\n"
        "Google Brain, Google Research\n"
        "Abstract: ..."
    )
    assert _extract_authors_from_first_page(text) == (
        "Ashish Vaswani, Noam Shazeer, Niki Parmar, Jakob Uszkoreit, "
        "Llion Jones, Aidan N. Gomez, Lukasz Kaiser, Illia Polosukhin"
    )


def test_extract_authors_from_first_page_skips_title_with_comma():
    from src.services.pdf_parser import _extract_authors_from_first_page
    text = (
        "A Survey, Taxonomy, and Future Directions\n\n"
        "John Smith, Alice Wang\n"
        "Department of Computer Science\n"
    )
    assert _extract_authors_from_first_page(text) == "John Smith, Alice Wang"


@patch("src.services.pdf_parser.fitz.open")
def test_author_fallback_to_first_page(mock_open):
    mock_open.return_value = _fake_doc(
        {"creationDate": "", "title": "T"},
        "Some Paper Title\n\nJohn Smith, Alice Wang\n\nDepartment of Computer Science\n\nAbstract text",
    )
    meta = extract_pdf_metadata("/fake.pdf")
    assert meta["author"] == "John Smith, Alice Wang"


@patch("src.services.pdf_parser.fitz.open")
def test_year_from_arxiv_header(mock_open):
    from src.services.pdf_parser import _extract_year_from_arxiv_header
    assert _extract_year_from_arxiv_header("arXiv:2402.04927v3 [math.PR] 29 Jan 2025") == "2025"
    assert _extract_year_from_arxiv_header("arXiv.2005.14165v4 [cs.LG] 26 Aug 2020") == "2020"
    assert _extract_year_from_arxiv_header("No arxiv header 2024") == ""


@patch("src.services.pdf_parser.fitz.open")
def test_year_prefers_arxiv_header_over_arxiv_id(mock_open):
    # 首页第一个 4 位数是 arXiv 编号投稿年(2402→2024)，页眉日期才是版本年 2025
    mock_open.return_value = _fake_doc(
        {"creationDate": ""},
        "arXiv:2402.04927v3 [math.PR] 29 Jan 2025\n\nSome Paper Title\n\nAuthors here",
    )
    meta = extract_pdf_metadata("/fake.pdf")
    assert meta["year"] == "2025"


def _fake_dict_page(dict_data, text=""):
    page = MagicMock()
    page.get_text.side_effect = lambda mode: dict_data if mode == "dict" else text
    return page


def test_title_from_first_page_multiline():
    from src.services.pdf_parser import _extract_title_from_first_page
    page = _fake_dict_page({
        "height": 792,
        "blocks": [{"type": 0, "lines": [
            {"spans": [{"text": "Attention Is All You Need", "size": 16, "bbox": (72, 50, 300, 62)}], "bbox": (72, 50, 300, 62)},
            {"spans": [{"text": "and Its Applications", "size": 16, "bbox": (72, 64, 260, 76)}], "bbox": (72, 64, 260, 76)},
            {"spans": [{"text": "Ashish Vaswani, Noam Shazeer", "size": 11, "bbox": (72, 90, 300, 100)}], "bbox": (72, 90, 300, 100)},
        ]}],
    })
    assert _extract_title_from_first_page(page) == "Attention Is All You Need and Its Applications"


def test_title_from_first_page_ignores_small_text():
    from src.services.pdf_parser import _extract_title_from_first_page
    page = _fake_dict_page({
        "height": 792,
        "blocks": [{"type": 0, "lines": [
            {"spans": [{"text": "A Simple Method", "size": 18, "bbox": (72, 40, 200, 52)}], "bbox": (72, 40, 200, 52)},
            {"spans": [{"text": "body text here", "size": 9, "bbox": (72, 100, 200, 110)}], "bbox": (72, 100, 200, 110)},
        ]}],
    })
    assert _extract_title_from_first_page(page) == "A Simple Method"


@patch("src.services.pdf_parser.fitz.open")
def test_title_metadata_extract_multiline(mock_open):
    def _fake_dict_doc(dict_data, text):
        doc = MagicMock()
        doc.metadata = {}
        page = MagicMock()
        page.get_text.side_effect = lambda mode: dict_data if mode == "dict" else text
        doc.__len__.return_value = 1
        doc.__getitem__.return_value = page
        return doc

    dict_data = {
        "height": 792,
        "blocks": [{"type": 0, "lines": [
            {"spans": [{"text": "Long Title That Spans", "size": 17, "bbox": (72, 40, 300, 52)}], "bbox": (72, 40, 300, 52)},
            {"spans": [{"text": "Across Two Lines", "size": 17, "bbox": (72, 54, 240, 66)}], "bbox": (72, 54, 240, 66)},
        ]}],
    }
    mock_open.return_value = _fake_dict_doc(
        dict_data, "Long Title That Spans\nAcross Two Lines\n\nJohn Smith"
    )
    meta = extract_pdf_metadata("/fake.pdf")
    assert meta["title"] == "Long Title That Spans Across Two Lines"


@patch("src.services.pdf_parser.fitz.open")
def test_author_from_pdf_metadata_preferred(mock_open):
    mock_open.return_value = _fake_doc(
        {"creationDate": "", "title": "T", "author": "Metadata Author"},
        "Some Paper Title\n\nJohn Smith, Alice Wang\n\nAbstract text",
    )
    meta = extract_pdf_metadata("/fake.pdf")
    assert meta["author"] == "Metadata Author"

def test_title_from_first_page_excludes_arxiv_watermark():
    from src.services.pdf_parser import _extract_title_from_first_page
    page = _fake_dict_page({
        "height": 792,
        "blocks": [{"type": 0, "lines": [
            {"spans": [{"text": "Training Compute-Optimal Large Language Models", "size": 17, "bbox": (72, 40, 300, 52)}], "bbox": (72, 40, 300, 52)},
            {"spans": [{"text": "arXiv:2203.15556v1  [cs.CL]  29 Mar 2022", "size": 20, "bbox": (10, 250, 400, 262)}], "bbox": (10, 250, 400, 262)},
        ]}],
    })
    result = _extract_title_from_first_page(page)
    assert result == "Training Compute-Optimal Large Language Models"
    assert "arXiv" not in result


@patch("src.services.pdf_parser.fitz.open")
def test_year_prefers_arxiv_header_over_creation_date(mock_open):
    # 回归：PDF 创建时间（2026）不应覆盖 arXiv 页眉真实年份（2025）
    mock_open.return_value = _fake_doc(
        {"creationDate": "D:20260813193037+00'00'"},
        "Some Paper Title\n\narXiv:2402.04927v3 [math.PR] 29 Jan 2025\n\nAuthors here",
    )
    meta = extract_pdf_metadata("/fake.pdf")
    assert meta["year"] == "2025"
