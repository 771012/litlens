# -*- coding: utf-8 -*-
"""全局配置模块"""
import os
import sys
import logging
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# === 路径配置 ===
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PDF_DIR = DATA_DIR / "pdfs"
CHROMA_DIR = DATA_DIR / "chroma_db"
DB_PATH = DATA_DIR / "db" / "literature.db"

for _dir in [PDF_DIR, CHROMA_DIR, DB_PATH.parent]:
    _dir.mkdir(parents=True, exist_ok=True)

# === 运行环境（development=本地开发 / production=生产） ===
# 本地开发可直接使用内置临时 JWT（无需在 .env 生成密钥）；生产环境必须配置随机 JWT_SECRET_KEY
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"

# === LLM API 配置 ===
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen3.7-flash")
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.7"))
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "8192"))

# === 对比缓存总开关 ===
# 关闭后所有对比相关缓存机制全部失效（结果集合缓存、论文档案、检索片段、论文列、对比相关 LLM 响应缓存）
# 用于排查对比异常：COMPARISON_CACHE_ENABLED=0 时对比每次走完整流水线
COMPARISON_CACHE_ENABLED = os.getenv("COMPARISON_CACHE_ENABLED", "1").strip().lower() in ("1", "true", "yes")


def _comparison_cache_flag(env_name: str, default: str = "1") -> bool:
    """对比缓存子开关：总开关关闭时强制为 False"""
    if not COMPARISON_CACHE_ENABLED:
        return False
    return os.getenv(env_name, default).strip().lower() in ("1", "true", "yes")


# === LLM 响应缓存 ===
# 对相同请求（内容哈希）缓存 LLM 输出，命中直接复用，节省 token 费用
LLM_CACHE_ENABLED = os.getenv("LLM_CACHE_ENABLED", "1").strip().lower() in ("1", "true", "yes")
LLM_CACHE_TTL_SECONDS = int(os.getenv("LLM_CACHE_TTL_SECONDS", "2592000"))  # 默认 30 天
# 允许缓存的流程白名单；对比总开关关闭时剔除对比相关 flow（保留抽取）
_LLM_CACHE_FLOWS_ALL = ("extraction", "comparison", "comparison_column", "profile")
if COMPARISON_CACHE_ENABLED:
    LLM_CACHE_FLOWS = frozenset(_LLM_CACHE_FLOWS_ALL)
else:
    LLM_CACHE_FLOWS = frozenset(
        f for f in _LLM_CACHE_FLOWS_ALL if f not in ("comparison", "comparison_column", "profile")
    )

# === 上下文瘦身（省 token）===
# 聊天历史只保留最近 N 条；单篇检索 chunk 上限；拼接上下文字符上限
CHAT_MAX_HISTORY_MESSAGES = int(os.getenv("CHAT_MAX_HISTORY_MESSAGES", "12"))
CHAT_MAX_CHUNKS_PER_PAPER = int(os.getenv("CHAT_MAX_CHUNKS_PER_PAPER", "5"))
CHAT_CONTEXT_MAX_CHARS = int(os.getenv("CHAT_CONTEXT_MAX_CHARS", "8000"))
# 单会话对话轮数上限：超过后自动删除最早对话并提醒用户（默认 30 轮 = 60 条消息）
CHAT_MAX_ROUNDS_PER_SESSION = int(os.getenv("CHAT_MAX_ROUNDS_PER_SESSION", "30"))
# 对比检索每篇论文唯一 chunk 上限
COMPARISON_MAX_CHUNKS_PER_PAPER = int(os.getenv("COMPARISON_MAX_CHUNKS_PER_PAPER", "10"))
# === 对比耗时控制 ===
# 论文列未命中缓存时并行生成（每篇一次 LLM 调用，互不依赖），缩短整体耗时
COMPARISON_COLUMN_MAX_WORKERS = int(os.getenv("COMPARISON_COLUMN_MAX_WORKERS", "3"))
# 对比整体超时（秒）：超过后返回明确错误，避免请求挂到前端/nginx 超时被掐断
COMPARISON_TOTAL_TIMEOUT_SECONDS = int(os.getenv("COMPARISON_TOTAL_TIMEOUT_SECONDS", "780"))


# === 对比结果集合级缓存（方案 A）===
# 相同论文集合（内容未变）再次对比时直接复用整份结果，跳过整个流水线
COMPARISON_RESULT_CACHE_ENABLED = _comparison_cache_flag("COMPARISON_RESULT_CACHE_ENABLED")
COMPARISON_RESULT_CACHE_TTL_SECONDS = int(os.getenv("COMPARISON_RESULT_CACHE_TTL_SECONDS", "2592000"))  # 默认 30 天

# === 论文级档案缓存（方案 B）===
# 每篇论文首次对比时同步生成紧凑档案并落库，之后含该论文的对比用档案替代原始 chunks
PAPER_PROFILE_ENABLED = _comparison_cache_flag("PAPER_PROFILE_ENABLED")

# === 论文级检索片段缓存（方案 D）===
# 按论文内容签名缓存检索到的 chunks，重叠论文重复对比时跳过向量检索
PAPER_RETRIEVAL_CACHE_ENABLED = _comparison_cache_flag("PAPER_RETRIEVAL_CACHE_ENABLED")

# === 论文列缓存（方案 C）===
# 对比表格按"每篇论文一列"生成并逐篇缓存，重叠论文的列可直接复用
PAPER_COLUMN_CACHE_ENABLED = _comparison_cache_flag("PAPER_COLUMN_CACHE_ENABLED")
# 对比表格维度的唯一来源是领域包 domains/<name>/domain.json
# （由环境变量 DOMAIN_PACK 选择，默认 ai-papers）
from src.domains import get_domain as _get_domain  # noqa: E402  （需在 load_dotenv 之后）

_domain = _get_domain()

TABLE_DIMENSIONS = _domain.table_dimensions("zh")
TABLE_DIMENSIONS_EN = _domain.table_dimensions("en")





# === 抽取（qwen3.7-plus，回退 LLM_*） ===
EXTRACTION_API_KEY = os.getenv("EXTRACTION_API_KEY", "")
EXTRACTION_BASE_URL = os.getenv("EXTRACTION_BASE_URL", "")
EXTRACTION_MODEL = os.getenv("EXTRACTION_MODEL", "qwen3.7-plus")

# === 对比（qwen3.7-plus，百炼；key/base_url 回退 LLM_*） ===
COMPARISON_API_KEY = os.getenv("COMPARISON_API_KEY", "")
COMPARISON_BASE_URL = os.getenv("COMPARISON_BASE_URL", "")
COMPARISON_MODEL = os.getenv("COMPARISON_MODEL", "qwen3.7-plus")

# === Embedding 配置 ===
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", LLM_API_KEY)
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", LLM_BASE_URL)
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-v3")

# === ColaKey 密钥配置 ===
COLA_APP_KEY = os.getenv("COLA_APP_KEY", "")
COLA_UID = os.getenv("COLA_UID", "")

# === 微信支付（Native 扫码支付，APIv3）配置 ===
# 未申请商户号前可置 WECHAT_PAY_MOCK=1 走本地模拟流程，便于联调接口完整性
WECHAT_PAY_APP_ID = os.getenv("WECHAT_PAY_APP_ID", "")
WECHAT_PAY_MCH_ID = os.getenv("WECHAT_PAY_MCH_ID", "")
WECHAT_PAY_SERIAL_NO = os.getenv("WECHAT_PAY_SERIAL_NO", "")
WECHAT_PAY_API_V3_KEY = os.getenv("WECHAT_PAY_API_V3_KEY", "")
WECHAT_PAY_PRIVATE_KEY_PATH = os.getenv("WECHAT_PAY_PRIVATE_KEY_PATH", "")
WECHAT_PAY_PLATFORM_CERT_PATH = os.getenv("WECHAT_PAY_PLATFORM_CERT_PATH", "")
# 微信支付公钥模式（新申请商户号默认）：回调验签用，与平台证书二选一
# 公钥文件在商户平台「账户中心 → API 安全 → 微信支付公钥」下载
WECHAT_PAY_PUBLIC_KEY_PATH = os.getenv("WECHAT_PAY_PUBLIC_KEY_PATH", "")
# 公钥 ID（形如 PUB_KEY_ID_xxx），仅用于与回调 Wechatpay-Serial 比对告警
WECHAT_PAY_PUBLIC_KEY_ID = os.getenv("WECHAT_PAY_PUBLIC_KEY_ID", "").strip()
WECHAT_PAY_NOTIFY_URL = os.getenv("WECHAT_PAY_NOTIFY_URL", "")
WECHAT_PAY_API_BASE = os.getenv("WECHAT_PAY_API_BASE", "https://api.mch.weixin.qq.com")
WECHAT_PAY_MOCK = os.getenv("WECHAT_PAY_MOCK", "0").strip().lower() in ("1", "true", "yes")

# === 支付宝（订单码支付 alipay.trade.precreate）配置 ===
# 未申请支付宝应用前可置 ALIPAY_MOCK=1 走本地模拟流程，便于联调接口完整性
# 待填入（前往支付宝开放平台 https://open.alipay.com - 控制台 - 沙箱应用 自行获取）：
#   ALIPAY_APP_ID            沙箱应用 ID（appId）
#   ALIPAY_APP_PRIVATE_KEY   应用私钥：非 Java 语言使用沙箱返回的 appPrivatePkcsKey（PKCS#1，不带 PEM 头尾，禁止格式转换）
#   ALIPAY_PUBLIC_KEY        支付宝公钥（alipayPublicKey，不带 PEM 头尾）
ALIPAY_APP_ID = os.getenv("ALIPAY_APP_ID", "")
ALIPAY_APP_PRIVATE_KEY = os.getenv("ALIPAY_APP_PRIVATE_KEY", "")
ALIPAY_PUBLIC_KEY = os.getenv("ALIPAY_PUBLIC_KEY", "")
# 沙箱网关：https://openapi-sandbox.dl.alipaydev.com/gateway.do
# 上线前必须切换为正式网关：https://openapi.alipay.com/gateway.do
ALIPAY_GATEWAY = os.getenv("ALIPAY_GATEWAY", "https://openapi-sandbox.dl.alipaydev.com/gateway.do")
# 异步通知回调地址（须外网可访问、无空格/HTML 标签、不能重定向）
ALIPAY_NOTIFY_URL = os.getenv("ALIPAY_NOTIFY_URL", "")
# 支付宝账号 PID（seller_id）：异步通知关键字段校验用；待填
ALIPAY_SELLER_ID = os.getenv("ALIPAY_SELLER_ID", "")
# 订单超时（支付宝 timeout_express 格式：10m / 1h / 1d，最大 2 小时）
ALIPAY_TIMEOUT_EXPRESS = os.getenv("ALIPAY_TIMEOUT_EXPRESS", "10m")
ALIPAY_MOCK = os.getenv("ALIPAY_MOCK", "0").strip().lower() in ("1", "true", "yes")
# 支付宝支付总开关：关闭后前端不展示支付宝渠道，后端拒绝创建支付宝订单（默认关闭）
ALIPAY_ENABLED = os.getenv("ALIPAY_ENABLED", "0").strip().lower() in ("1", "true", "yes")

# 企业版是否对外展示：默认隐藏（后端保留下单能力，前端放开时置 1）
EXPOSE_ENTERPRISE_PLAN = os.getenv("EXPOSE_ENTERPRISE_PLAN", "0").strip().lower() in ("1", "true", "yes")

# 在线支付总开关：0 = 关闭（商户号未下来时走「人工开通」），1 = 开启
# 关闭后：/plans 返回 enabled=false，前端隐藏「去支付」入口、改展示人工开通联系方式；
#        create-order 返回 503，避免产生永远支付不了的僵尸订单。
PAYMENT_ENABLED = os.getenv("PAYMENT_ENABLED", "0").strip().lower() in ("1", "true", "yes")

# 人工开通联系方式（PAYMENT_ENABLED=0 时展示给用户）
# CONTACT_WECHAT_ID: 客服微信号；CONTACT_QR_IMAGE: 二维码图片 URL（可选）
CONTACT_WECHAT_ID = os.getenv("CONTACT_WECHAT_ID", "").strip()
CONTACT_QR_IMAGE = os.getenv("CONTACT_QR_IMAGE", "").strip()

# === 单机自托管模式 ===
# 1 = 无登录、无套餐、无配额、无支付：打开即用，适合个人/团队本地部署（开源版默认形态）
# 0 = 完整 SaaS 模式：注册登录 + 套餐配额 + 在线/人工开通
SINGLE_USER_MODE = os.getenv("SINGLE_USER_MODE", "0").strip().lower() in ("1", "true", "yes")
# 单机模式下使用的固定本地用户（首次启动自动创建，数据库仍是 user_id 维度，
# 这样单机版和 SaaS 版可以共用一套表结构与代码）
SINGLE_USER_ID = os.getenv("SINGLE_USER_ID", "local-user").strip() or "local-user"
SINGLE_USER_NAME = os.getenv("SINGLE_USER_NAME", "local").strip() or "local"

# 付费套餐：plan → periods（计费周期）；months=0 表示一次性/永久
# 支付/退款防刷限制：单用户维度的次数上限，<=0 表示不限制
# 下单按自然日计数，退款按自然日 + 自然月双重计数
PAYMENT_ORDER_DAILY_LIMIT = int(os.getenv("PAYMENT_ORDER_DAILY_LIMIT", "20"))
PAYMENT_REFUND_DAILY_LIMIT = int(os.getenv("PAYMENT_REFUND_DAILY_LIMIT", "3"))
PAYMENT_REFUND_MONTHLY_LIMIT = int(os.getenv("PAYMENT_REFUND_MONTHLY_LIMIT", "10"))

PAYMENT_PLANS = {
    "pro": {
        "name": "Pro 版",
        "periods": {
            "monthly":     {"name": "月费",   "price_yuan": 19.9,  "months": 1},
            "half_yearly": {"name": "半年费", "price_yuan": 99.0,  "months": 6},
            "yearly":      {"name": "年费",   "price_yuan": 168.0, "months": 12},
        },
    },
    "enterprise": {
        "name": "企业版",
        "periods": {"once": {"name": "企业版", "price_yuan": 199.0, "months": 0}},
    },
}


def get_plan_period(plan: str, period: str = "once"):
    """取套餐某周期配置；非法组合返回 None"""
    plan_cfg = PAYMENT_PLANS.get(plan)
    if not plan_cfg:
        return None
    return plan_cfg["periods"].get(period)

# === Chroma 配置 ===
CHROMA_COLLECTION_NAME = "ai_papers"
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
# Chroma 客户端模式：embedded=进程内（本地/测试），http=独立服务（生产 docker-compose）
CHROMA_CLIENT_MODE = os.getenv("CHROMA_CLIENT_MODE", "embedded").strip().lower()
CHROMA_HOST = os.getenv("CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.getenv("CHROMA_PORT", "8000"))

# === 抽取字段已废弃（现仅使用轻量级元数据提取） ===

# === 文件上传限制 ===
MAX_UPLOAD_SIZE_MB = 100
ALLOWED_EXTENSIONS = {".pdf"}

# === 内网管理端鉴权（由内网 nginx 注入 X-Admin-Key，与用户表无关） ===
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "").strip()


def validate_config():
    """启动时校验关键配置项"""
    errors = []

    # 单机模式（开源版）：用户在自己的浏览器里填 API Key（BYOK），
    # 服务端不需要任何模型密钥，因此跳过 LLM/埋点相关的强校验。
    if SINGLE_USER_MODE:
        logger.info(
            "单机模式：跳过服务端 LLM 密钥校验（请在网页「模型配置」里填入自己的 API Key）"
        )
        if not LLM_BASE_URL.startswith("http"):
            logger.warning("LLM_BASE_URL 格式异常: %s（BYOK 时以用户填写的为准）", LLM_BASE_URL)
        logger.info("✅ 配置校验通过")
        return

    # 检查 LLM API Key
    if not LLM_API_KEY or LLM_API_KEY.strip() == "":
        errors.append("LLM_API_KEY 未配置，请在 .env 文件中设置")
    elif LLM_API_KEY.startswith("sk-your-"):
        errors.append("LLM_API_KEY 仍为示例值，请替换为真实 API Key")
    
    # 检查 Embedding API Key
    if not EMBEDDING_API_KEY or EMBEDDING_API_KEY.strip() == "":
        errors.append("EMBEDDING_API_KEY 未配置，将在 LLM API Key 回退时失败")
    elif EMBEDDING_API_KEY.startswith("sk-your-"):
        errors.append("EMBEDDING_API_KEY 仍为示例值，请替换为真实 API Key")
    
    # 检查 URL 格式
    if not LLM_BASE_URL.startswith("http"):
        errors.append(f"LLM_BASE_URL 格式错误: {LLM_BASE_URL}")

    # 检查 JWT 密钥（默认值公开，可被利用伪造任意用户/管理员 Token）
    # 本地开发（非 production）允许使用临时默认密钥，无需生成；生产环境必须配置随机密钥
    jwt_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    jwt_is_default = not jwt_secret or jwt_secret in (
        "change-me-in-production-use-openssl-rand-hex-32",
        "change-me-use-openssl-rand-hex-32",
    )
    if jwt_is_default and IS_PRODUCTION:
        errors.append("JWT_SECRET_KEY 未配置或仍为默认值，请用 secrets.token_hex(32) 生成随机密钥")
    elif jwt_is_default:
        logger.warning("JWT_SECRET_KEY 未配置或为临时默认值：本地开发可直接使用；生产环境必须用 secrets.token_hex(32) 生成随机密钥")
    if errors:
        logger.error("=" * 60)
        logger.error("配置校验失败，请检查以下问题:")
        for err in errors:
            logger.error(f"  - {err}")
        logger.error("=" * 60)
        sys.exit(1)
    
    # 管理端鉴权键：未配置时内网管理后台将拒绝所有请求（fail-closed）
    if not ADMIN_API_KEY:
        logger.warning("ADMIN_API_KEY 未配置，内网管理后台将拒绝所有请求（管理端不可用）")

    if not (COMPARISON_API_KEY or LLM_API_KEY) or not (COMPARISON_BASE_URL or LLM_BASE_URL):
        logger.warning("COMPARISON_* 未配置，多篇对比功能将不可用（对话/抽取不受影响）")

    logger.info("✅ 配置校验通过")


# 模块加载时自动校验（仅在非测试环境）
if os.getenv("SKIP_CONFIG_VALIDATION") != "1":
    validate_config()
