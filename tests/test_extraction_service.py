# -*- coding: utf-8 -*-
"""轻量元数据提取服务测试"""
import os
import json
import pytest
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from src.services.extraction import (
    extract_paper_metadata,
    get_cached_extraction,
    is_empty_value,
    METADATA_PROMPT,
)


bt3 = chr(96) * 3


class TestExtractPaperMetadata:
    """轻量元数据提取测试"""

    @patch("src.services.extraction.chat_completion")
    @patch("src.services.extraction.extract_text_from_pdf")
    @patch("src.services.extraction.extract_pdf_metadata")
    def test_metadata_from_pdf(self, mock_pdf_meta, mock_pdf_text, mock_llm):
        mock_pdf_meta.return_value = {"title": "My Paper", "author": "John Doe"}
        mock_pdf_text.return_value = "Fake paper text"
        mock_llm.return_value = json.dumps({
            "title": "My Paper", "authors": "John Doe",
            "year": "2024", "abstract": "A test paper",
            "task_direction": "NLP",
        }, ensure_ascii=False)

        result = extract_paper_metadata("/fake/path.pdf")
        assert result["title"] == "My Paper"
        assert result["authors"] == "John Doe"

    @patch("src.services.extraction.chat_completion")
    @patch("src.services.extraction.extract_text_from_pdf")
    @patch("src.services.extraction.extract_pdf_metadata")
    def test_metadata_llm_fills_gaps(self, mock_pdf_meta, mock_pdf_text, mock_llm):
        mock_pdf_meta.return_value = {"title": "", "author": ""}
        mock_pdf_text.return_value = "Fake paper text about transformers"
        mock_llm.return_value = json.dumps({
            "title": "LLM Found Title", "authors": "Jane",
            "year": "2025", "abstract": "Summary",
            "task_direction": "CV",
        }, ensure_ascii=False)

        result = extract_paper_metadata("/fake/path.pdf")
        assert result["title"] == "LLM Found Title"

    @patch("src.services.extraction.chat_completion")
    @patch("src.services.extraction.extract_text_from_pdf")
    @patch("src.services.extraction.extract_pdf_metadata")
    def test_metadata_llm_failure(self, mock_pdf_meta, mock_pdf_text, mock_llm):
        mock_pdf_meta.return_value = {"title": "PDF Title", "author": "Author"}
        mock_pdf_text.return_value = "Some text"
        mock_llm.side_effect = Exception("LLM error")

        result = extract_paper_metadata("/fake/path.pdf")
        assert result["title"] == "PDF Title"
        assert result["authors"] == "Author"

    @patch("src.services.extraction.chat_completion")
    @patch("src.services.extraction.extract_text_from_pdf")
    @patch("src.services.extraction.extract_pdf_metadata")
    def test_metadata_code_block_parsing(self, mock_pdf_meta, mock_pdf_text, mock_llm):
        mock_pdf_meta.return_value = {"title": "", "author": ""}
        mock_pdf_text.return_value = "text"
        json_data = json.dumps({"title": "Block Title", "year": "2024"}, ensure_ascii=False)
        mock_llm.return_value = bt3 + "json\n" + json_data + "\n" + bt3

        result = extract_paper_metadata("/fake/path.pdf")
        assert result["title"] == "Block Title"

    @patch("src.services.extraction.chat_completion")
    @patch("src.services.extraction.extract_text_from_pdf")
    @patch("src.services.extraction.extract_pdf_metadata")
    def test_metadata_uses_json_mode(self, mock_pdf_meta, mock_pdf_text, mock_llm):
        mock_pdf_meta.return_value = {"title": "", "author": ""}
        mock_pdf_text.return_value = "text"
        mock_llm.return_value = json.dumps(
            {"title": "T", "authors": "A", "year": "2024", "abstract": "abs", "task_direction": "NLP"},
            ensure_ascii=False,
        )
        result = extract_paper_metadata("/fake/path.pdf")
        assert result["title"] == "T"
        _, kwargs = mock_llm.call_args
        assert kwargs["response_format"] == {"type": "json_object"}
        assert kwargs["flow"] == "extraction"

    def test_metadata_prompt_structure(self):
        assert "title" in METADATA_PROMPT
        assert "authors" in METADATA_PROMPT
        assert "year" in METADATA_PROMPT
        assert "未提及" in METADATA_PROMPT


class TestGetCachedExtraction:
    """缓存抽取结果测试"""

    @patch("src.services.extraction.get_extraction")
    def test_get_cached(self, mock_get):
        mock_get.return_value = {"title": "Cached"}
        result = get_cached_extraction("p1")
        assert result["title"] == "Cached"

    @patch("src.services.extraction.get_extraction")
    def test_get_cached_empty(self, mock_get):
        mock_get.return_value = None
        result = get_cached_extraction("p1")
        assert result is None


from src.services.extraction import run_structured_extraction


@patch("src.services.extraction.save_extraction")
@patch("src.services.extraction.get_paper_by_id")
@patch("src.services.extraction.extract_pdf_metadata")
@patch("src.services.extraction.extract_text_from_pdf")
@patch("src.services.extraction.run_extraction")
def test_run_structured_extraction_injects_known_fields(
    mock_agent, mock_text, mock_pdf_meta, mock_paper, mock_save
):
    mock_paper.return_value = {"id": "p1", "filepath": "/tmp/p.pdf"}
    mock_pdf_meta.return_value = {"title": "PDF Title", "author": "Author", "year": "2023"}
    mock_text.return_value = "full text " * 3000
    mock_agent.return_value = {"extraction_result": {"基础信息": {}}, "extraction_error": False}

    result = run_structured_extraction("p1")

    assert result["known_fields"] == {"title": "PDF Title", "authors": "Author", "year": "2023"}
    mock_agent.assert_called_once()
    assert mock_agent.call_args.kwargs["known_fields"] == result["known_fields"]
    mock_save.assert_called_once()
    assert mock_save.call_args.args[0] == "p1"

def test_metadata_prompt_authors_location_guidance():
    assert "Abstract" in METADATA_PROMPT
    assert "Introduction" in METADATA_PROMPT
    assert "作者列表" in METADATA_PROMPT


@patch("src.services.extraction.save_extraction")
@patch("src.services.extraction.get_paper_by_id")
@patch("src.services.extraction.extract_pdf_metadata")
@patch("src.services.extraction.extract_text_from_pdf")
@patch("src.services.extraction.get_template")
@patch("src.services.extraction.get_template_schema")
@patch("src.services.extraction.run_extraction")
def test_run_structured_extraction_uses_template_schema(
    mock_agent, mock_schema, mock_template, mock_text, mock_pdf_meta, mock_paper, mock_save
):
    mock_paper.return_value = {"id": "p1", "filepath": "/tmp/p.pdf"}
    mock_pdf_meta.return_value = {"title": "PDF Title", "author": "Author", "year": "2023"}
    mock_text.return_value = "full text " * 3000
    mock_template.return_value = {"domain": None}
    mock_schema.return_value = {"自定义分类": {"my_field": "自定义字段说明"}}
    mock_agent.return_value = {"extraction_result": {}, "extraction_error": False}

    run_structured_extraction("p1", template_id=123, user_id="u1")

    mock_schema.assert_called_once_with(123, "u1")
    assert mock_agent.call_args.kwargs["schema"] == {"自定义分类": {"my_field": "自定义字段说明"}}
    assert mock_agent.call_args.kwargs["domain_name"] is None
    mock_save.assert_called_once()


@patch("src.services.extraction.save_extraction")
@patch("src.services.extraction.get_paper_by_id")
@patch("src.services.extraction.extract_pdf_metadata")
@patch("src.services.extraction.extract_text_from_pdf")
@patch("src.services.extraction.get_template_schema")
@patch("src.services.extraction.run_extraction")
def test_run_structured_extraction_without_template_uses_default(
    mock_agent, mock_schema, mock_text, mock_pdf_meta, mock_paper, mock_save
):
    mock_paper.return_value = {"id": "p1", "filepath": "/tmp/p.pdf"}
    mock_pdf_meta.return_value = {"title": "PDF Title", "author": "Author", "year": "2023"}
    mock_text.return_value = "full text " * 3000
    mock_agent.return_value = {"extraction_result": {}, "extraction_error": False}

    run_structured_extraction("p1")

    mock_schema.assert_not_called()
    assert mock_agent.call_args.kwargs["schema"] is None
    mock_save.assert_called_once()


class TestIsEmptyValue:
    """抽取占位值判定测试"""

    def test_placeholders_detected(self):
        assert is_empty_value(None) is True
        assert is_empty_value("") is True
        assert is_empty_value("  ") is True
        assert is_empty_value("未提及") is True
        assert is_empty_value("Not mentioned") is True

    def test_real_values_kept(self):
        assert is_empty_value("Transformer") is False
        assert is_empty_value("未提及的细节") is False
