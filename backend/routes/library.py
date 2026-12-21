# -*- coding: utf-8 -*-
"""文献库管理路由"""
import uuid
import asyncio
import logging
import re
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Request
from fastapi.responses import FileResponse

from src.config import PDF_DIR, MAX_UPLOAD_SIZE_MB, ALLOWED_EXTENSIONS
from src.services.database import (
    get_all_papers, add_paper, delete_paper, update_paper_category, update_paper,
    get_paper_by_id, check_quota, increment_usage, get_quota_limit, get_upgrade_limit,
    get_extracted_paper_ids,
)
from src.services.pdf_parser import extract_pdf_metadata, extract_text_from_pdf, get_page_count
from src.services.vector_store import (
    add_paper_to_vector,
    delete_paper_from_vector,
    update_paper_metadata,
    get_embedding_function,
)
from src.services.data_flow_monitor import data_flow_monitor as dfm
from backend.deps import require_auth
from backend.i18n import api_error, get_lang

logger = logging.getLogger(__name__)
router = APIRouter()


def sanitize_filename(filename: str) -> str:
    filename = filename.replace("../", "").replace("..\\", "")
    filename = re.sub(r'[^\w\u4e00-\u9fa5\-.]', '_', filename)
    filename = re.sub(r'\.{2,}', '.', filename)
    return filename.strip()


def validate_upload_file(file: UploadFile, lang: str) -> None:
    if not file.filename:
        raise api_error(lang, 400, "文件名不能为空", "Filename cannot be empty")
    safe_name = sanitize_filename(file.filename)
    if not safe_name:
        raise api_error(lang, 400, "文件名无效", "Invalid filename")
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise api_error(lang, 400, f"不支持的文件类型: {ext}", f"Unsupported file type: {ext}")
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    max_size_bytes = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if file_size > max_size_bytes:
        raise api_error(lang, 400, f"文件过大，限制为 {MAX_UPLOAD_SIZE_MB}MB", f"File too large, limit is {MAX_UPLOAD_SIZE_MB}MB")


def save_upload(upload_file: UploadFile, target_dir: str) -> str:
    safe_name = sanitize_filename(upload_file.filename)
    target_path = Path(target_dir) / safe_name
    if target_path.exists():
        stem = target_path.stem
        suffix = target_path.suffix
        counter = 1
        while target_path.exists():
            target_path = Path(target_dir) / f"{stem}_{counter}{suffix}"
            counter += 1
    with open(target_path, "wb") as f:
        f.write(upload_file.file.read())
        upload_file.file.seek(0)
    return str(target_path)


@router.get("/papers")
async def list_papers(request: Request, search: Optional[str] = None, category: Optional[str] = None):
    user = await require_auth(request)
    papers = get_all_papers(user["id"])
    if search:
        papers = [p for p in papers if search.lower() in p["title"].lower()]
    if category and category != "全部":
        if category == "未分类":
            papers = [p for p in papers if not p.get("category")]
        else:
            papers = [p for p in papers if p.get("category") == category]
    extracted_ids = get_extracted_paper_ids([p["id"] for p in papers])
    papers = [{**p, "extracted": p["id"] in extracted_ids} for p in papers]
    return {"papers": papers, "total": len(papers)}


def _upload_file_detail(filename: str, size_kb, pages, status: str) -> str:
    """逐篇上传事件的可读详情：文件名 | 体积 | 页数 | 结果"""
    parts = [filename or "-"]
    if size_kb is not None:
        parts.append(str(size_kb) + "KB")
    if pages is not None:
        parts.append(str(pages) + "p")
    parts.append(status)
    return " | ".join(parts)


def _record_upload_file_event(user_id: str, batch_id: str, item: dict) -> None:
    """把单篇上传结果写进数据流监控：成功也记，失败带结构化原因"""
    status = item.get("status", "")
    dfm.record(
        "library", "upload_file", user_id=user_id,
        status="error" if status in ("too_large", "too_many_pages", "quota_exceeded") else "success",
        detail=_upload_file_detail(item.get("filename", ""), item.get("size_kb"), item.get("pages"), status),
        meta={
            "batch_id": batch_id,
            "filename": item.get("filename", ""),
            "status": status,
            "reason": item.get("error", ""),
            "size_kb": item.get("size_kb"),
            "pages": item.get("pages"),
        },
    )


@router.post("/upload")
async def upload_papers(request: Request, files: list[UploadFile] = File(...)):
    user = await require_auth(request)
    user_id = user["id"]
    lang = get_lang(request)
    batch_id = uuid.uuid4().hex[:8]

    # 向量模型是上传的前置条件：论文入库时必须同步建立检索索引，
    # 否则对比与检索对这篇论文永远不可用。在处理任何文件之前整体拒绝。
    if get_embedding_function() is None:
        dfm.record("library", "upload", user_id=user_id, status="error",
                   detail="no embedding model configured")
        raise api_error(
            request, 400,
            "尚未配置向量模型，无法上传论文：请在左下角「模型配置」中填写向量模型"
            "（用于建立检索索引），保存后重新上传",
            "Embedding model not configured. Fill in an embedding model in "
            "Model Settings (required for retrieval indexing) and try again.",
        )

    for upload_file in files:
        validate_upload_file(upload_file, get_lang(request))

    results = []

    def _reject(filename: str, status: str, error: str, size_kb: int = None, pages: int = None,
                limit: int = None, limit_action: str = "", upgrade_suggested: bool = False) -> None:
        # 逐篇记录被拒原因：既回给前端，也落到数据流监控
        item = {
            "filename": filename, "title": filename, "status": status, "error": error,
            "size_kb": size_kb, "pages": pages,
            "limit": limit, "limit_action": limit_action, "upgrade_suggested": upgrade_suggested,
        }
        results.append(item)
        _record_upload_file_event(user_id, batch_id, item)

    for upload_file in files:
        display_name = sanitize_filename(upload_file.filename) or (upload_file.filename or "")

        # 逐个检查配额
        allowed, current, limit = check_quota(user_id, "papers")
        if not allowed:
            upgrade_papers = get_upgrade_limit(user_id, "papers")
            _reject(display_name, "quota_exceeded", (
                f"论文库已满（{current}/{limit}），删除已有论文或升级 Pro 版可收录 {upgrade_papers} 篇" if lang == "zh" and upgrade_papers
                else f"Library is full ({current}/{limit}). Delete papers or upgrade to Pro for up to {upgrade_papers} papers" if upgrade_papers
                else f"论文库已满（{current}/{limit}），删除已有论文后可继续上传" if lang == "zh"
                else f"Library is full ({current}/{limit}). Delete papers to upload more"
            ), limit=limit, limit_action="papers", upgrade_suggested=bool(upgrade_papers))
            continue

        filepath = save_upload(upload_file, str(PDF_DIR))
        file_size = Path(filepath).stat().st_size
        size_kb = round(file_size / 1024)

        # 按用户配额检查文件大小
        max_size_mb = get_quota_limit(user_id, "max_file_size_mb")
        if file_size > max_size_mb * 1024 * 1024:
            Path(filepath).unlink(missing_ok=True)
            upgrade_mb = get_upgrade_limit(user_id, "max_file_size_mb")
            _reject(display_name, "too_large", (
                f"文件大小超过限制（当前版本 {max_size_mb}MB），升级 Pro 版可上传 {upgrade_mb}MB" if lang == "zh" and upgrade_mb
                else f"File size exceeds the limit ({max_size_mb}MB). Upgrade to Pro for up to {upgrade_mb}MB" if upgrade_mb
                else f"文件大小超过限制（当前版本 {max_size_mb}MB）" if lang == "zh"
                else f"File size exceeds the limit ({max_size_mb}MB)"
            ), size_kb=size_kb, limit=max_size_mb, limit_action="max_file_size_mb",
               upgrade_suggested=bool(upgrade_mb))
            continue

        # 检查页数限制
        page_count = None
        try:
            page_count = await asyncio.to_thread(get_page_count, filepath)
            max_pages = get_quota_limit(user_id, "max_pages_per_paper")
            if page_count > max_pages:
                Path(filepath).unlink(missing_ok=True)
                upgrade_pages = get_upgrade_limit(user_id, "max_pages_per_paper")
                _reject(display_name, "too_many_pages", (
                    f"论文页数 {page_count} 页，超过当前版本上限（{max_pages} 页），升级 Pro 版可上传 {upgrade_pages} 页" if lang == "zh" and upgrade_pages
                    else f"Paper has {page_count} pages, over the limit ({max_pages} pages). Upgrade to Pro for up to {upgrade_pages} pages" if upgrade_pages
                    else f"论文页数 {page_count} 页，超过当前版本上限（{max_pages} 页）" if lang == "zh"
                    else f"Paper has {page_count} pages, over the limit ({max_pages} pages)"
                ), size_kb=size_kb, pages=page_count, limit=max_pages,
                   limit_action="max_pages_per_paper", upgrade_suggested=bool(upgrade_pages))
                continue
        except Exception as e:
            logger.warning(f"无法获取页数 {upload_file.filename}: {e}")

        metadata = await asyncio.to_thread(extract_pdf_metadata, filepath)

        paper_id = str(uuid.uuid4())
        add_paper(
            paper_id=paper_id, user_id=user_id,
            title=metadata["title"] or upload_file.filename,
            filename=Path(filepath).name, filepath=filepath,
            authors=metadata.get("author", ""), file_size=file_size,
        )
        increment_usage(user_id, "papers")

        stored_name = Path(filepath).name
        # chunk_count: 成功=chunk 数；向量模型未配置=-1（守卫跳过）；异常=未定义
        chunk_count = None
        try:
            text = await asyncio.to_thread(extract_text_from_pdf, filepath)
            chunk_count = await asyncio.to_thread(
                add_paper_to_vector,
                paper_id=paper_id,
                text=text,
                metadata={"title": metadata["title"], "filename": stored_name},
                user_id=user_id,
            )
            item = {
                "id": paper_id, "filename": stored_name, "title": metadata["title"],
                "status": "success", "chunks": chunk_count, "error": "",
                "size_kb": size_kb, "pages": page_count,
            }
        except Exception as e:
            logger.warning(f"向量化跳过: {upload_file.filename}, {e}")
            item = {
                "id": paper_id, "filename": stored_name, "title": metadata["title"],
                "status": "partial", "error": str(e),
                "size_kb": size_kb, "pages": page_count,
            }
        if chunk_count == -1:
            # 向量模型未配置：给用户一句能看懂的指引，而不是内部堆栈
            item = {
                "id": paper_id, "filename": stored_name, "title": metadata["title"],
                "status": "partial",
                "error": (
                    "向量模型未配置，已跳过检索索引：对比与检索需在「模型配置」中"
                    "填写向量模型后重新上传"
                ),
                "size_kb": size_kb, "pages": page_count,
            }
        results.append(item)
        _record_upload_file_event(user_id, batch_id, item)

    status_counts = {}
    for item in results:
        key = item.get("status", "unknown")
        status_counts[key] = status_counts.get(key, 0) + 1
    stored_count = status_counts.get("success", 0) + status_counts.get("partial", 0)
    failed_count = len(results) - stored_count
    dfm.record("library", "upload", user_id=user_id,
               status="error" if failed_count else "success",
               detail=f"files={len(results)} ok={stored_count} failed={failed_count}",
               meta={"batch_id": batch_id, "files": len(results), "success": stored_count,
                     "failed": failed_count, "statuses": status_counts,
                     "filenames": [r.get("filename", "") for r in results]})
    return {"uploaded": results, "count": stored_count, "success_count": stored_count,
            "failed_count": failed_count, "batch_id": batch_id}


@router.put("/papers/{paper_id}/category")
async def update_category(request: Request, paper_id: str, body: dict):
    user = await require_auth(request)
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    if paper.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权操作该论文", "No permission to operate this paper")
    category = body.get("category", "")
    update_paper_category(paper_id, category)
    dfm.record("library", "update_category", user_id=user["id"], detail=paper_id)
    return {"success": True, "paper_id": paper_id, "category": category}


@router.put("/papers/{paper_id}")
async def update_paper_info(request: Request, paper_id: str):
    """编辑论文属性（title/authors/year/task_direction/category）"""
    user = await require_auth(request)
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    if paper.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权操作该论文", "No permission to operate this paper")

    body = None
    try:
        body = await request.json()
    except Exception:
        body = None

    fields = {}
    for key in ("title", "authors", "year", "task_direction", "category"):
        if body and body.get(key) is not None:
            value = str(body.get(key)).strip() if key != "category" else body.get(key)
            fields[key] = value

    if "title" in fields and not fields["title"]:
        raise api_error(request, 400, "论文标题不能为空", "Paper title cannot be empty")

    updated = update_paper(paper_id, fields)
    if not updated:
        return {"success": True, "paper_id": paper_id, "updated": {}}

    # 标题变化时同步向量库元数据（尽力而为，失败不影响保存）
    if "title" in fields and fields["title"] and fields["title"] != paper.get("title"):
        try:
            update_paper_metadata(paper_id, fields["title"], user["id"])
        except Exception as e:
            logger.warning(f"同步向量元数据失败: {e}")

    dfm.record("library", "update_paper", user_id=user["id"], detail=paper_id, meta={"fields": list(fields.keys())})
    return {"success": True, "paper_id": paper_id, "updated": fields}


@router.delete("/papers/{paper_id}")
async def remove_paper(request: Request, paper_id: str):
    user = await require_auth(request)
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    if paper.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权操作此论文", "No permission to operate this paper")

    success = delete_paper(paper_id)
    if not success:
        raise api_error(request, 404, "论文不存在", "Paper not found")

    try:
        pdf_path = Path(paper["filepath"])
        if pdf_path.exists():
            pdf_path.unlink()
            logger.info(f"已删除 PDF: {pdf_path}")
    except Exception as e:
        logger.warning(f"删除 PDF 失败: {e}")

    try:
        delete_paper_from_vector(paper_id, user["id"])
    except Exception as e:
        logger.warning(f"向量删除失败: {e}")

    dfm.record("library", "delete_paper", user_id=user["id"], detail=paper_id)
    return {"success": True, "paper_id": paper_id}


@router.get("/paper/{paper_id}/pdf")
async def download_paper_pdf(paper_id: str, request: Request):
    """下载或查看论文 PDF"""
    user = await require_auth(request)
    user_id = user["id"]
    
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    if paper.get("user_id") != user_id:
        raise api_error(request, 403, "无权访问该论文", "No permission to access this paper")
    
    filepath = paper.get("filepath")
    if not filepath or not Path(filepath).exists():
        raise api_error(request, 404, "PDF 文件不存在", "PDF file not found")
    
    filename = paper.get("filename", "paper.pdf")
    dfm.record("library", "download_pdf", user_id=user_id, detail=paper_id)
    return FileResponse(
        path=filepath,
        filename=filename,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={filename}"},
    )
