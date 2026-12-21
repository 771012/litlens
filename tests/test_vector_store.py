# -*- coding: utf-8 -*-
"""向量存储服务测试"""
import os
import pytest
from unittest.mock import patch, MagicMock, PropertyMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


@pytest.fixture(autouse=True)
def _embedding_available(monkeypatch):
    """本文件关注向量操作本身：默认假定已配置向量模型。

    未配置向量模型时 add/search 会被守卫短路（返回 -1 / []），
    那条路径的行为由 test_vector_guard.py 单独覆盖。
    """
    from src.services import vector_store as vs

    monkeypatch.setattr(vs, "get_embedding_function", lambda: object())


class TestEmbeddingFunction:
    """Embedding 函数测试"""

    def test_openai_embedding_init(self):
        from src.services.vector_store import OpenAICompatibleEmbeddingFunction
        ef = OpenAICompatibleEmbeddingFunction("key", "http://api.test", "model-x")
        assert ef.api_key == "key"
        assert ef.model == "model-x"

    def test_embedding_name(self):
        from src.services.vector_store import OpenAICompatibleEmbeddingFunction
        ef = OpenAICompatibleEmbeddingFunction("key", "http://api.test", "model-x")
        assert "model-x" in ef.name()


class TestVectorOperations:
    """向量操作测试（使用 mock）"""

    @patch("src.services.vector_store.get_or_create_collection")
    def test_add_paper_to_vector(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import add_paper_to_vector
        text = "A" * 3000
        count = add_paper_to_vector("p1", text, {"title": "Test"})
        assert count > 0
        assert mock_collection.add.called

    @patch("src.services.vector_store.get_or_create_collection")
    def test_add_empty_text(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import add_paper_to_vector
        count = add_paper_to_vector("p1", "", {})
        assert count == 0

    @patch("src.services.vector_store.get_or_create_collection")
    def test_search_papers(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_collection.query.return_value = {
            "documents": [["chunk text"]],
            "metadatas": [[{"paper_id": "p1"}]],
            "distances": [[0.3]],
        }
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import search_papers
        results = search_papers("attention mechanism", top_k=1)
        assert len(results) == 1
        assert results[0]["document"] == "chunk text"

    @patch("src.services.vector_store.get_or_create_collection")
    def test_search_with_filter(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_collection.query.return_value = {
            "documents": [["result"]],
            "metadatas": [[{"paper_id": "p1"}]],
            "distances": [[0.1]],
        }
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import search_papers
        results = search_papers("query", user_id="u1", paper_id_filter="p1")
        mock_collection.query.assert_called_once()
        call_kwargs = mock_collection.query.call_args[1]
        assert call_kwargs["where"] == {"$and": [{"user_id": "u1"}, {"paper_id": "p1"}]}

    @patch("src.services.vector_store.get_or_create_collection")
    def test_search_scoped_by_user(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_collection.query.return_value = {
            "documents": [["chunk"]],
            "metadatas": [[{"paper_id": "p1", "user_id": "u1"}]],
            "distances": [[0.2]],
        }
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import search_papers
        search_papers("query", user_id="u1")
        call_kwargs = mock_collection.query.call_args[1]
        # 即使不带 paper_id 过滤，也必须按 user_id 隔离
        assert call_kwargs["where"] == {"user_id": "u1"}

    @patch("src.services.vector_store.get_or_create_collection")
    def test_add_includes_user_id_metadata(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import add_paper_to_vector
        text = "A" * 3000
        add_paper_to_vector("p1", text, {"title": "T"}, user_id="u1")
        for meta in mock_collection.add.call_args.kwargs["metadatas"]:
            assert meta["user_id"] == "u1"

    @patch("src.services.vector_store.get_or_create_collection")
    def test_delete_paper_from_vector(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_collection.get.return_value = {"ids": ["p1_chunk_0", "p1_chunk_1"]}
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import delete_paper_from_vector
        result = delete_paper_from_vector("p1")
        assert result is True
        mock_collection.delete.assert_called_once()

    @patch("src.services.vector_store.get_or_create_collection")
    def test_delete_nonexistent_paper(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_collection.get.return_value = {"ids": []}
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import delete_paper_from_vector
        result = delete_paper_from_vector("nonexistent")
        assert result is False

    @patch("src.services.vector_store.get_or_create_collection")
    def test_delete_exception_returns_false(self, mock_get_collection):
        mock_get_collection.side_effect = Exception("DB error")
        from src.services.vector_store import delete_paper_from_vector
        result = delete_paper_from_vector("p1")
        assert result is False

    @patch("src.services.vector_store.get_or_create_collection")
    def test_search_empty_results(self, mock_get_collection):
        mock_collection = MagicMock()
        mock_collection.query.return_value = {
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
        }
        mock_get_collection.return_value = mock_collection

        from src.services.vector_store import search_papers
        results = search_papers("nonexistent query")
        assert results == []
