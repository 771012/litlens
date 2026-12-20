# -*- coding: utf-8 -*-
"""用户认证路由"""
import re
import logging
import sqlite3
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, EmailStr

from backend.rates import limiter
from backend.i18n import api_error, get_lang
from src import config
from src.services import database as db
from src.services.auth import (
    hash_password, verify_password, generate_user_id,
    create_access_token, create_refresh_token, decode_token,
)
from src.services.email_service import send_verification_code, verify_code, consume_verification
from src.services.data_flow_monitor import data_flow_monitor as dfm

logger = logging.getLogger(__name__)
router = APIRouter()

# === 请求模型 ===

class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=30, pattern=r"^[a-zA-Z0-9_]+$")
    email: str = Field(..., max_length=100)
    password: str = Field(..., min_length=6, max_length=100)
    verification_code: str = Field(..., min_length=6, max_length=6)
    display_name: str = Field(default="", max_length=50)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=100)


class DeleteAccountRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=100)


class UpgradeRequest(BaseModel):
    plan: str = Field(..., pattern=r'^(pro|enterprise)$')


class SendCodeRequest(BaseModel):
    email: str = Field(..., max_length=100)


class ForgotPasswordSendCodeRequest(BaseModel):
    email: str = Field(..., max_length=100)


class ResetPasswordRequest(BaseModel):
    email: str = Field(..., max_length=100)
    verification_code: str = Field(..., min_length=6, max_length=6)
    new_password: str = Field(..., min_length=6, max_length=100)


class UpdateProfileRequest(BaseModel):
    display_name: str = Field(default=None, max_length=50)
    avatar: str = Field(default=None, max_length=500)


def _serialize_user(user: dict) -> dict:
    data = dict(user)
    data["plan"] = db.get_effective_plan(data["id"])
    return data


def _validate_password(request: Request, password: str) -> None:
    """校验密码安全性：至少6位，且包含字母、数字、特殊字符中的至少两种"""
    if len(password) < 6:
        raise api_error(request, 400, "密码至少6位", "Password must be at least 6 characters")
    complexity = 0
    if re.search(r"[a-z]", password):
        complexity += 1
    if re.search(r"[A-Z]", password):
        complexity += 1
    if re.search(r"[0-9]", password):
        complexity += 1
    if re.search(r"[^a-zA-Z0-9]", password):
        complexity += 1
    if complexity < 2:
        raise api_error(request, 400, "密码必须包含字母、数字、特殊字符中的至少两种", "Password must include at least two of: letters, numbers, special characters")


# === 路由 ===

@router.post('/send-code')
@limiter.limit('3/minute')
async def send_code(request: Request, req: SendCodeRequest):
    """发送邮箱验证码"""
    if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', req.email):
        raise api_error(request, 400, '邮箱格式不正确', 'Invalid email format')
    result = send_verification_code(req.email)
    if not result['success']:
        dfm.record("auth", "send_code", status="error", detail=result['message'])
        raise api_error(request, 429, result['message'], 'Failed to send verification code. Please try again later.')
    dfm.record("auth", "send_code", detail="to=" + req.email)
    return {'message': result['message']}


@router.post('/forgot-password/send-code')
@limiter.limit('3/minute')
async def forgot_password_send_code(request: Request, req: ForgotPasswordSendCodeRequest):
    """发送重置密码邮箱验证码"""
    if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', req.email):
        raise api_error(request, 400, '邮箱格式不正确', 'Invalid email format')

    user = db.get_user_by_email(req.email)
    if not user:
        logger.info("重置密码：邮箱未注册，不发送验证码: %s", req.email)
        dfm.record("auth", "forgot_password_send_code", status="error", detail="email not registered")
        raise api_error(request, 400, '该邮箱未注册', 'Email is not registered')

    result = send_verification_code(req.email)
    if not result['success']:
        dfm.record("auth", "forgot_password_send_code", status="error", detail=result['message'])
        raise api_error(request, 429, result['message'], 'Failed to send verification code. Please try again later.')
    dfm.record("auth", "forgot_password_send_code", detail="to=" + req.email)
    return {'message': result['message']}


@router.post('/forgot-password/reset')
@limiter.limit('5/minute')
async def forgot_password_reset(request: Request, req: ResetPasswordRequest):
    """通过邮箱验证码重置密码"""
    if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', req.email):
        raise api_error(request, 400, '邮箱格式不正确', 'Invalid email format')

    _validate_password(request, req.new_password)

    if not verify_code(req.email, req.verification_code):
        dfm.record("auth", "forgot_password_reset", status="error", detail="invalid verification code")
        raise api_error(request, 400, '验证码不正确或已过期，请重新获取', 'Verification code is incorrect or expired, please request a new one')
    if not consume_verification(req.email):
        dfm.record("auth", "forgot_password_reset", status="error", detail="consume verification failed")
        raise api_error(request, 400, '验证码验证失败，请重新获取', 'Verification code verification failed, please request a new one')

    user = db.get_user_by_email(req.email)
    if not user:
        raise api_error(request, 400, '用户不存在', 'User does not exist')

    db.update_user_password(user["id"], hash_password(req.new_password))
    dfm.record("auth", "forgot_password_reset", user_id=user["id"])
    lang = get_lang(request)
    return {"message": "密码重置成功" if lang == "zh" else "Password reset successfully"}


@router.post("/register")
@limiter.limit("5/minute")
async def register(request: Request, req: RegisterRequest):
    """用户注册"""
    # 校验用户名格式
    if not re.match(r"^[a-zA-Z0-9_]+$", req.username):
        raise api_error(request, 400, "用户名只能包含字母、数字和下划线", "Username can only contain letters, numbers and underscores")
    
    # 校验密码安全性
    _validate_password(request, req.password)
    # 校验邮箱格式
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", req.email):
        raise api_error(request, 400, "邮箱格式不正确", "Invalid email format")

    # 验证邮箱验证码
    if not verify_code(req.email, req.verification_code):
        dfm.record("auth", "register", status="error", detail="invalid verification code")
        raise api_error(request, 400, '验证码不正确或已过期，请重新获取', 'Verification code is incorrect or expired, please request a new one')
    if not consume_verification(req.email):
        dfm.record("auth", "register", status="error", detail="consume verification failed")
        raise api_error(request, 400, '验证码验证失败，请重新获取', 'Verification code verification failed, please request a new one')

    # 检查用户名是否已存在
    if db.get_user_by_username(req.username):
        raise api_error(request, 409, "用户名已被注册", "Username already registered")

    # 检查邮箱是否已存在
    if db.get_user_by_email(req.email):
        raise api_error(request, 409, "邮箱已被注册", "Email already registered")

    # 创建用户（并发注册可能撞唯一约束，捕获后返回 409 而不是 500）
    user_id = generate_user_id()
    password_hash = hash_password(req.password)
    try:
        user = db.create_user(
            user_id=user_id,
            username=req.username,
            email=req.email,
            password_hash=password_hash,
            display_name=req.display_name,
        )
    except sqlite3.IntegrityError:
        logger.info("注册冲突（并发重复）: %s / %s", req.username, req.email)
        dfm.record("auth", "register", status="error", detail="conflict")
        if db.get_user_by_username(req.username):
            raise api_error(request, 409, "用户名已被注册", "Username already registered")
        raise api_error(request, 409, "邮箱已被注册", "Email already registered")
    # 生成令牌
    access_token = create_access_token(user_id)
    refresh_token = create_refresh_token(user_id)

    logger.info(f"新用户注册: {req.username} ({user_id})")
    dfm.record("auth", "register", user_id=user_id, detail=req.username)
    return {
        "user": _serialize_user(user),
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


@router.post("/login")
@limiter.limit("10/minute")
async def login(request: Request, req: LoginRequest):
    """用户登录"""
    user = db.get_user_by_username(req.username)
    if not user:
        dfm.record("auth", "login", status="error", detail="user not found")
        raise api_error(request, 401, "用户名或密码错误", "Incorrect username or password")

    if not verify_password(req.password, user["password_hash"]):
        dfm.record("auth", "login", status="error", detail="wrong password")
        raise api_error(request, 401, "用户名或密码错误", "Incorrect username or password")

    if not user.get("is_active", 1):
        dfm.record("auth", "login", user_id=user["id"], status="error", detail="account disabled")
        raise api_error(request, 403, "账号已被禁用", "Account has been disabled")

    user_id = user["id"]
    access_token = create_access_token(user_id)
    refresh_token = create_refresh_token(user_id)

    # 移除敏感字段
    user.pop("password_hash", None)

    logger.info(f"用户登录: {req.username} ({user_id})")
    dfm.record("auth", "login", user_id=user_id, detail=req.username)
    return {
        "user": _serialize_user(user),
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


@router.post("/refresh")
async def refresh_token(request: Request, req: RefreshRequest):
    """刷新访问令牌"""
    payload = decode_token(req.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise api_error(request, 401, "刷新令牌无效或已过期", "Refresh token is invalid or expired")

    user_id = payload.get("sub")
    user = db.get_user_by_id(user_id)
    if not user:
        raise api_error(request, 401, "用户不存在", "User does not exist")

    access_token = create_access_token(user_id)
    refresh_token = create_refresh_token(user_id)
    dfm.record("auth", "refresh", user_id=user_id)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


@router.get("/me")
async def get_profile(request: Request):
    """获取当前用户信息（需要认证）"""
    from backend.routes.auth import get_current_user
    user = await get_current_user(request)
    return {"user": _serialize_user(user)}


@router.put("/me")
async def update_profile(request: Request, req: UpdateProfileRequest):
    """更新个人资料"""
    from backend.routes.auth import get_current_user
    user = await get_current_user(request)
    db.update_user_profile(user["id"], display_name=req.display_name, avatar=req.avatar)
    updated = db.get_user_by_id(user["id"])
    dfm.record("auth", "update_profile", user_id=user["id"])
    return {"user": _serialize_user(updated)}


@router.post("/change-password")
async def change_password(request: Request, req: ChangePasswordRequest):
    """修改密码"""
    from backend.routes.auth import get_current_user
    user_row = db.get_user_by_username(
        (await get_current_user(request))["username"]
    )
    if not verify_password(req.old_password, user_row["password_hash"]):
        raise api_error(request, 400, "原密码错误", "Original password is incorrect")

    db.update_user_password(user_row["id"], hash_password(req.new_password))
    dfm.record("auth", "change_password", user_id=user_row["id"])
    lang = get_lang(request)
    return {"message": "密码修改成功" if lang == "zh" else "Password changed successfully"}


@router.post("/delete-account")
@limiter.limit("5/minute")
async def delete_account(request: Request, req: DeleteAccountRequest):
    """自助注销账号（硬删除用户及其全部数据）"""
    from backend.routes.auth import get_current_user
    user = await get_current_user(request)
    user_row = db.get_user_by_username(user["username"])

    if not verify_password(req.password, user_row["password_hash"]):
        dfm.record("auth", "delete_account", status="error", detail="wrong password")
        raise api_error(request, 400, "密码不正确", "Incorrect password")

    # 清理向量库中该用户的论文分块
    try:
        from src.services.vector_store import delete_paper_from_vector
        for paper in db.get_all_papers(user["id"]):
            try:
                delete_paper_from_vector(paper["id"], user["id"])
            except Exception:
                pass
    except Exception:
        pass

    success = db.delete_user_account(user["id"])
    if not success:
        dfm.record("auth", "delete_account", status="error", detail="delete failed")
        raise api_error(request, 500, "注销失败，请稍后重试", "Failed to delete account, please try again later")

    logger.info("用户注销账号: %s (%s)", user.get("username"), user["id"])
    dfm.record("auth", "delete_account", user_id=user["id"], detail=user.get("username", ""))
    lang = get_lang(request)
    return {"message": "账号已注销" if lang == "zh" else "Account deleted"}


@router.get("/usage")
async def get_usage(request: Request):
    """获取当前用户用量"""
    from backend.routes.auth import get_current_user
    user = await get_current_user(request)
    summary = db.get_user_usage_summary(user["id"])
    return summary


@router.post("/upgrade-request")
async def create_upgrade_request(request: Request, req: UpgradeRequest):
    """提交升级申请（pro/enterprise）"""
    from backend.routes.auth import get_current_user
    user = await get_current_user(request)
    existing = db.create_plan_request(user["id"], req.plan)
    dfm.record("plan_request", "create", user_id=user["id"], detail=req.plan)
    return {"request": existing}


@router.get("/upgrade-request")
async def get_my_upgrade_request(request: Request):
    """查询当前用户的升级申请状态"""
    from backend.routes.auth import get_current_user
    user = await get_current_user(request)
    return {"request": db.get_latest_plan_request(user["id"])}


# === 认证依赖（供其他路由使用） ===

async def get_current_user(request: Request) -> dict:
    """FastAPI 依赖：从 Authorization header 解析当前用户。

    单机模式（``SINGLE_USER_MODE=1``）跳过令牌校验，直接返回固定的本地用户，
    使开源自托管版「打开即用」；此时所有依赖认证的接口照常工作。
    """
    if config.SINGLE_USER_MODE:
        user = db.ensure_local_user()
        if user:
            request.state.user_id = user["id"]
            return user
        # 兜底：用户行创建失败也不阻断请求
        request.state.user_id = config.SINGLE_USER_ID
        return {
            "id": config.SINGLE_USER_ID,
            "username": config.SINGLE_USER_NAME,
            "display_name": config.SINGLE_USER_NAME,
            "plan": "pro",
            "is_admin": 1,
        }

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise api_error(request, 401, "未提供认证令牌", "No authentication token provided")

    token = auth_header[7:]
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise api_error(request, 401, "令牌无效或已过期，请重新登录", "Invalid or expired token, please log in again")

    user_id = payload.get("sub")
    user = db.get_user_by_id(user_id)
    if not user:
        raise api_error(request, 401, "用户不存在", "User does not exist")
    if not user.get("is_active", 1):
        raise api_error(request, 403, "账号已被禁用", "Account has been disabled")

    # 将 user_id 挂到 request.state 供后续使用
    request.state.user_id = user_id
    return user
