# -*- coding: utf-8 -*-
"""User feedback routes"""
import logging
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.rates import limiter
from backend.i18n import api_error
from src.services.email_service import send_feedback_email
from src.services.data_flow_monitor import data_flow_monitor as dfm

logger = logging.getLogger(__name__)
router = APIRouter()


class FeedbackRequest(BaseModel):
    type: str = Field(..., max_length=20)
    text: str = Field(..., min_length=1, max_length=1000)
    email: str = Field(default="", max_length=100)


@router.post("/submit")
@limiter.limit("3/minute")
async def submit_feedback(request: Request, req: FeedbackRequest):
    """Submit user feedback via email"""
    result = send_feedback_email(
        feedback_type=req.type,
        feedback_text=req.text,
        user_email=req.email,
    )
    if not result["success"]:
        dfm.record("feedback", "submit", status="error", detail=result["message"])
        raise api_error(request, 500, result["message"], "Failed to submit feedback, please try again later")
    dfm.record("feedback", "submit", detail=req.type)
    return {"message": result["message"]}
