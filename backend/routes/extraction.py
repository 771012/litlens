# -*- coding: utf-8 -*-
"""结构化抽取路由（qwen3.7-plus，手动触发，按次配额计费）"""
import asyncio
import logging
from fastapi import APIRouter, Request
from pydantic import BaseModel

from src.services.extraction import run_structured_extraction
from src.services.database import (
    get_extraction, get_paper_by_id, get_extraction_edit,
    save_extraction_edit, clear_extraction_edit,
    check_quota, increment_usage,
    ensure_domain_templates, list_templates, get_template,
    get_template_schema, create_template, update_template,
    delete_template, count_user_templates, get_quota_limit,
)
from backend.deps import require_auth
from backend.i18n import api_error
from src.services.data_flow_monitor import data_flow_monitor as dfm

logger = logging.getLogger(__name__)
router = APIRouter()


# === 抽取模板管理 ===

@router.get("/templates")
async def list_extraction_templates(request: Request):
    user = await require_auth(request)
    ensure_domain_templates()
    templates = list_templates(user["id"])
    return {"templates": templates}


@router.get("/templates/{template_id}")
async def get_template_detail(request: Request, template_id: int):
    user = await require_auth(request)
    tpl = get_template(template_id, user["id"])
    if not tpl:
        raise api_error(request, 404, "模板不存在", "Template not found")
    return {"template": tpl}


@router.post("/templates")
async def create_extraction_template(request: Request):
    user = await require_auth(request)
    user_id = user["id"]
    
    max_templates = get_quota_limit(user_id, "custom_templates")
    current = count_user_templates(user_id)
    if current >= max_templates:
        raise api_error(request, 403, "自定义模板数量已达上限", "Custom template limit reached")
    
    body = await request.json()
    name = (body.get("name") or "").strip()
    description = body.get("description", "")
    categories = body.get("categories", [])
    
    if not name:
        raise api_error(request, 400, "请填写模板名称", "Template name required")
    if not categories:
        raise api_error(request, 400, "至少需要一个分类", "At least one category required")
    
    max_cats = get_quota_limit(user_id, "max_categories_per_template")
    max_fields = get_quota_limit(user_id, "max_fields_per_category")
    
    if len(categories) > max_cats:
        raise api_error(request, 400, f"每个模板最多 {max_cats} 个分类", f"Max {max_cats} categories per template")
    
    total = 0
    for cat in categories:
        fields = cat.get("fields", [])
        if len(fields) > max_fields:
            raise api_error(request, 400, f"每个分类最多 {max_fields} 个字段", f"Max {max_fields} fields per category")
        total += len(fields)
    
    if total == 0:
        raise api_error(request, 400, "至少需要一个字段", "At least one field required")
    
    template_id = create_template(user_id, name, description, categories)
    dfm.record("extraction", "template_create", user_id=user_id)
    return {"template_id": template_id}


@router.put("/templates/{template_id}")
async def update_extraction_template(request: Request, template_id: int):
    user = await require_auth(request)
    
    body = await request.json()
    name = body.get("name")
    description = body.get("description")
    categories = body.get("categories")
    
    if categories is not None:
        max_cats = get_quota_limit(user["id"], "max_categories_per_template")
        max_fields = get_quota_limit(user["id"], "max_fields_per_category")
        if len(categories) > max_cats:
            raise api_error(request, 400, f"最多 {max_cats} 个分类", f"Max {max_cats} categories")
        for cat in categories:
            if len(cat.get("fields", [])) > max_fields:
                raise api_error(request, 400, f"每个分类最多 {max_fields} 个字段", f"Max {max_fields} fields per category")
    
    success = update_template(template_id, user["id"], name=name, description=description, categories=categories)
    if not success:
        raise api_error(request, 404, "模板不存在", "Template not found")
    dfm.record("extraction", "template_update", user_id=user["id"], detail=str(template_id))
    return {"success": True}


@router.delete("/templates/{template_id}")
async def delete_extraction_template(request: Request, template_id: int):
    user = await require_auth(request)
    success = delete_template(template_id, user["id"])
    if not success:
        raise api_error(request, 404, "模板不存在", "Template not found")
    dfm.record("extraction", "template_delete", user_id=user["id"], detail=str(template_id))
    return {"success": True}

@router.get("/{paper_id}")
async def get_extraction_result(request: Request, paper_id: str):
    user = await require_auth(request)
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    if paper.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权操作此论文", "No permission to operate this paper")

    result = get_extraction(paper_id)
    edits = get_extraction_edit(paper_id)
    if not result:
        return {"paper_id": paper_id, "data": None, "edits": edits, "extracted": False}
    return {"paper_id": paper_id, "data": result, "edits": edits, "extracted": True, "ai_generated": True}


class ExtractionEditRequest(BaseModel):
    data: dict


@router.put("/{paper_id}")
async def update_extraction_edit(request: Request, paper_id: str, req: ExtractionEditRequest):
    """保存用户对抽取结果的编辑（覆盖层）"""
    user = await require_auth(request)
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    if paper.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权操作此论文", "No permission to operate this paper")
    if not get_extraction(paper_id):
        raise api_error(request, 400, "尚无抽取结果，无法编辑", "No extraction result yet, cannot edit")
    save_extraction_edit(paper_id, req.data)
    dfm.record("extraction", "save_edit", user_id=user["id"], detail=paper_id)
    return {"paper_id": paper_id, "edits": req.data, "saved": True}


@router.delete("/{paper_id}")
async def clear_extraction_edit_route(request: Request, paper_id: str):
    """清除用户编辑，还原为 LLM 原始结果"""
    user = await require_auth(request)
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    if paper.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权操作此论文", "No permission to operate this paper")
    clear_extraction_edit(paper_id)
    dfm.record("extraction", "clear_edit", user_id=user["id"], detail=paper_id)
    return {"paper_id": paper_id, "cleared": True}


@router.post("/{paper_id}/extract")
async def run_extraction(request: Request, paper_id: str):
    """全量结构化抽取（qwen3.7-plus），收费点，手动触发"""
    user = await require_auth(request)
    user_id = user["id"]

    paper = get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    if paper.get("user_id") != user_id:
        raise api_error(request, 403, "无权操作此论文", "No permission to operate this paper")

    allowed, current, limit = check_quota(user_id, "extractions_per_day")
    if not allowed:
        raise api_error(
            request,
            status_code=429,
            zh=f"今日抽取次数已达上限 ({current}/{limit})，升级 Pro 版解锁更多额度",
            en=f"Extraction quota reached today ({current}/{limit}). Upgrade to Pro for more.",
        )

    # template_id 可选：请求体可能为空（不指定模板时），需容忍无/非法 body
    body = None
    try:
        body = await request.json()
    except Exception:
        body = None
    template_id = body.get("template_id") if body else None

    try:
        result = await asyncio.to_thread(run_structured_extraction, paper_id, template_id, user_id)
        increment_usage(user_id, "extractions_per_day")
        dfm.record("extraction", "extract", user_id=user_id, detail=paper_id, meta={"template_id": template_id})
        return {
            "paper_id": paper_id,
            "data": result.get("extraction_result"),
            "extracted": True,
            "ai_generated": True,
        }
    except Exception as e:
        logger.error(f"结构化抽取失败: {e}", exc_info=True)
        dfm.record("extraction", "extract", user_id=user_id, status="error", detail=paper_id)
        raise api_error(request, 500, "抽取失败，请稍后重试", "Extraction failed, please try again later")
