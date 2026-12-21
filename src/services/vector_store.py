# -*- coding: utf-8 -*-
"""Chroma 向量存储 - RAG 检索"""
import functools
import logging
import time
import chromadb
from typing import Optional

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.config import (
    CHROMA_DIR, CHROMA_COLLECTION_NAME,
    CHROMA_CLIENT_MODE, CHROMA_HOST, CHROMA_PORT,
    EMBEDDING_API_KEY, EMBEDDING_BASE_URL, EMBEDDING_MODEL,
    CHUNK_SIZE, CHUNK_OVERLAP
)
from src.services.performance_monitor import monitor
from src.services.data_flow_monitor import data_flow_monitor
from src.services.llm_override import get_current_override

logger = logging.getLogger(__name__)

# DashScope Embedding API 限制每批最多 10 条
EMBEDDING_BATCH_SIZE = 10


def _timed_vector(action: str):
    """装饰器：为向量库操作计时并记录到数据流监控"""
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            start = time.time()
            user_id = kwargs.get("user_id", "")
            try:
                result = fn(*args, **kwargs)
                monitor.record_vector_operation(time.time() - start, is_error=False)
                data_flow_monitor.record(
                    "vector", action, user_id=user_id,
                    duration_ms=(time.time() - start) * 1000, detail="ok",
                )
                return result
            except Exception as exc:  # noqa: BLE001
                monitor.record_vector_operation(time.time() - start, is_error=True)
                data_flow_monitor.record(
                    "vector", action, user_id=user_id, status="error",
                    duration_ms=(time.time() - start) * 1000, detail=str(exc),
                )
                raise
        return wrapper
    return decorator


class OpenAICompatibleEmbeddingFunction(chromadb.EmbeddingFunction):
    """OpenAI 兼容 Embedding 函数"""

    def __init__(self, api_key: str, base_url: str, model: str):
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self._client = None

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url
            )
        return self._client

    def name(self) -> str:
        return f"openai_compatible_{self.model}"

    def __call__(self, input: list[str]) -> list[list[float]]:
        """批量调用 embedding API（自动分批）"""
        client = self._get_client()
        all_embeddings = []
        start = time.time()

        # 分批请求，每批 EMBEDDING_BATCH_SIZE 条
        for i in range(0, len(input), EMBEDDING_BATCH_SIZE):
            batch = input[i:i + EMBEDDING_BATCH_SIZE]
            try:
                response = client.embeddings.create(
                    model=self.model,
                    input=batch
                )
                batch_embeddings = [item.embedding for item in response.data]
                all_embeddings.extend(batch_embeddings)
            except Exception as e:
                logger.error(f"Embedding API batch {i // EMBEDDING_BATCH_SIZE + 1} failed: {e}")
                data_flow_monitor.record_llm(
                    source_flow="vector", model=self.model,
                    duration_ms=(time.time() - start) * 1000, tokens=0, cost=0.0, is_error=True,
                )
                raise

        data_flow_monitor.record_llm(
            source_flow="vector", model=self.model,
            duration_ms=(time.time() - start) * 1000, tokens=0, cost=0.0, is_error=False,
        )
        return all_embeddings


def get_embedding_function() -> Optional[chromadb.EmbeddingFunction]:
    """获取 Embedding 函数。

    优先使用**当前请求**的 BYOK 配置（用户的 key / base_url / 向量模型），
    这样开源版用户只需在浏览器里填一次自己的配置，上传与检索就能工作，
    服务端不需要任何密钥。没有 BYOK 时回退到服务端 EMBEDDING_* 配置。
    """
    override = get_current_override()
    if override is not None:
        if not override.embedding_model:
            # 用户填了对话模型但没填向量模型：视为「没有向量能力」，
            # 不再回退到服务端 EMBEDDING_MODEL——那只会打到用户厂商
            # 不存在的 /embeddings 端点上。
            logger.info("BYOK override has no embedding model; skipping vector indexing")
            return None
        try:
            return OpenAICompatibleEmbeddingFunction(
                api_key=override.api_key,
                base_url=override.base_url,
                model=override.embedding_model,
            )
        except Exception as e:
            logger.warning(f"Failed to create BYOK embedding function: {e}")

    if EMBEDDING_API_KEY:
        try:
            return OpenAICompatibleEmbeddingFunction(
                api_key=EMBEDDING_API_KEY,
                base_url=EMBEDDING_BASE_URL,
                model=EMBEDDING_MODEL
            )
        except Exception as e:
            logger.warning(f"Failed to create embedding function: {e}")

    return None


_client_instance = None


def get_chroma_client() -> chromadb.ClientAPI:
    """获取 ChromaDB 客户端（http 独立服务 / embedded 进程内，复用单例）"""
    global _client_instance
    if _client_instance is not None:
        return _client_instance
    if CHROMA_CLIENT_MODE == "http":
        from chromadb.config import Settings
        _client_instance = chromadb.HttpClient(
            host=CHROMA_HOST,
            port=CHROMA_PORT,
            settings=Settings(anonymized_telemetry=False),
        )
    else:
        _client_instance = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return _client_instance


def get_or_create_collection() -> chromadb.Collection:
    """获取或创建集合"""
    client = get_chroma_client()
    embedding_fn = get_embedding_function()

    collection = client.get_or_create_collection(
        name=CHROMA_COLLECTION_NAME,
        embedding_function=embedding_fn,
        metadata={"hnsw:space": "cosine"}
    )

    return collection


@_timed_vector("add_paper")
def add_paper_to_vector(
    paper_id: str,
    text: str,
    metadata: Optional[dict] = None,
    user_id: str = "",
) -> int:
    """添加论文到向量库（自动分批）

    Args:
        paper_id: 论文ID
        text: 全文
        metadata: 元数据

    Returns:
        添加的 chunk 数量；未配置向量模型时返回 -1（跳过，不抛异常）
    """
    # 守卫：没有可用的向量模型时绝不能让 collection.add 落到
    # Chroma 服务端默认向量化上——它内置的 tokenizers 在部分环境下
    # 会直接崩溃（'tokenizers.Tokenizer' object has no attribute
    # 'enable_truncation'），且其向量与用户后续配置的模型不兼容。
    if get_embedding_function() is None:
        logger.warning(f"向量模型未配置，跳过检索索引: paper={paper_id}")
        data_flow_monitor.record(
            "vector", "add_paper", user_id=user_id, status="error",
            detail="no embedding model configured",
        )
        return -1

    collection = get_or_create_collection()

    # 解析页码标记，建立字符位置到页码的映射
    page_markers = []
    import re
    for match in re.finditer(r'--- Page (\d+) ---', text):
        page_num = int(match.group(1))
        page_markers.append((match.start(), page_num))

    # 切分文本
    chunks = []
    chunk_size = CHUNK_SIZE
    overlap = CHUNK_OVERLAP

    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append((chunk, start, end))
        start = end - overlap

    if not chunks:
        return 0

    # 生成 ID 和元数据，包含页码信息
    ids = [f"{paper_id}_chunk_{i}" for i in range(len(chunks))]
    metadatas = []
    for i, (chunk, chunk_start, chunk_end) in enumerate(chunks):
        meta = metadata.copy() if metadata else {}
        meta["chunk_index"] = i
        meta["paper_id"] = paper_id
        meta["user_id"] = user_id
        
        # 查找该 chunk 覆盖的页码范围
        pages_in_chunk = []
        for pos, page in page_markers:
            if chunk_start <= pos < chunk_end:
                pages_in_chunk.append(page)
        
        if pages_in_chunk:
            meta["page_start"] = min(pages_in_chunk)
            meta["page_end"] = max(pages_in_chunk)
        
        metadatas.append(meta)

    # 分批添加到 ChromaDB（每批最多 EMBEDDING_BATCH_SIZE 条）
    total_added = 0
    for i in range(0, len(chunks), EMBEDDING_BATCH_SIZE):
        batch_end = min(i + EMBEDDING_BATCH_SIZE, len(chunks))
        batch_chunks = [c[0] for c in chunks[i:batch_end]]
        batch_ids = ids[i:batch_end]
        batch_metadatas = metadatas[i:batch_end]

        try:
            collection.add(
                documents=batch_chunks,
                ids=batch_ids,
                metadatas=batch_metadatas
            )
            total_added += len(batch_chunks)
            logger.info(f"Added batch {i // EMBEDDING_BATCH_SIZE + 1}: {len(batch_chunks)} chunks")
        except Exception as e:
            logger.error(f"Failed to add batch {i // EMBEDDING_BATCH_SIZE + 1}: {e}")
            # 继续处理后续批次，但记录错误
            raise

    logger.info(f"Added {total_added} chunks for paper {paper_id}")
    return total_added


@_timed_vector("search")
def search_papers(
    query: str,
    user_id: str = "",
    paper_id_filter: Optional[str] = None,
    top_k: int = 5
) -> list[dict]:
    """搜索相关论文

    Args:
        query: 查询文本
        paper_id_filter: 限定某篇论文
        top_k: 返回数量

    Returns:
        搜索结果列表
    """
    if get_embedding_function() is None:
        logger.warning(f"向量模型未配置，跳过向量检索: query={query[:40]}")
        data_flow_monitor.record(
            "vector", "search", user_id=user_id, status="error",
            detail="no embedding model configured",
        )
        return []

    collection = get_or_create_collection()

    query_params = {
        "query_texts": [query],
        "n_results": top_k,
    }

    if paper_id_filter:
        query_params["where"] = {"$and": [{"user_id": user_id}, {"paper_id": paper_id_filter}]}
    else:
        query_params["where"] = {"user_id": user_id}

    results = collection.query(**query_params)

    formatted_results = []
    if results and results["documents"]:
        for i, doc in enumerate(results["documents"][0]):
            result = {
                "document": doc,
                "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                "distance": results["distances"][0][i] if results["distances"] else None,
            }
            formatted_results.append(result)

    return formatted_results


@_timed_vector("update_metadata")
def update_paper_metadata(paper_id: str, title: str, user_id: str = "") -> None:
    """更新论文在向量库中的标题元数据（仅更新 metadata，不重新向量化）"""
    try:
        collection = get_or_create_collection()
        results = collection.get(where={"$and": [{"user_id": user_id}, {"paper_id": paper_id}]})
        if not results or not results.get("ids"):
            return
        metadatas = [dict(m) for m in (results.get("metadatas") or [])]
        for meta in metadatas:
            meta["title"] = title
        collection.update(ids=results["ids"], metadatas=metadatas)
        logger.info(f"Updated vector metadata for paper {paper_id}")
    except Exception as e:
        logger.error(f"update_paper_metadata failed: {e}")
        raise


@_timed_vector("delete_paper")
def delete_paper_from_vector(paper_id: str, user_id: str = "") -> bool:
    """从向量库删除论文的所有 chunks

    Args:
        paper_id: 论文ID

    Returns:
        是否成功
    """
    try:
        collection = get_or_create_collection()

        results = collection.get(
            where={"$and": [{"user_id": user_id}, {"paper_id": paper_id}]}
        )

        if results and results["ids"]:
            collection.delete(ids=results["ids"])
            logger.info(f"Deleted {len(results['ids'])} chunks for paper {paper_id}")
            return True

        return False
    except Exception as e:
        logger.error(f"Failed to delete paper {paper_id} from vector store: {e}")
        return False
