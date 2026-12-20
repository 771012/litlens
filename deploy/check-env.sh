#!/usr/bin/env bash
# AI/ML 论文分析平台 - 上线前 .env 校验
# 用法（项目根目录）: sudo bash deploy/check-env.sh
set -euo pipefail

cd "$(dirname "$0")/.."
if [ ! -f .env ]; then
  echo "[错误] 缺少 .env，请先执行: cp .env.example .env 并填写"
  exit 1
fi
set -a; source .env; set +a

fail=0
check() {
  local key="$1" desc="$2"
  local val="${!key:-}"
  if [ -z "$val" ]; then
    echo "[缺失] $key  $desc"
    fail=1
  fi
}
warn() { echo "[警告] $1"; }

echo "==> 必填项检查"
check JWT_SECRET_KEY "JWT 签名密钥"
check LLM_API_KEY "LLM 密钥"
check EMBEDDING_API_KEY "Embedding 密钥"
if [ -z "${LUCKYCOLA_APP_KEY:-}" ] && [ -z "${AGENTSEND_API_KEY:-}" ]; then
  echo "[缺失] 邮件通道（LUCKYCOLA_APP_KEY 或 AGENTSEND_API_KEY 至少配置一个）"
  fail=1
fi
if [ -z "${ADMIN_API_KEY:-}" ]; then warn "ADMIN_API_KEY 未配置，内网管理后台将拒绝所有请求（需启用请运行 deploy/setup-admin.sh）"; fi

echo "==> 安全/模式检查"
if [ "${APP_ENV:-development}" != "production" ]; then warn "APP_ENV 非 production，JWT 默认密钥校验将被放行（仅限本地开发）"; fi
if [ "${JWT_SECRET_KEY:-}" = "change-me-use-openssl-rand-hex-32" ]; then warn "JWT_SECRET_KEY 仍为示例值，请换新"; fi
if [ "${WECHAT_PAY_MOCK:-0}" = "1" ]; then warn "WECHAT_PAY_MOCK=1 仍为模拟模式，上线需置 0"; fi
if [ "${ALIPAY_MOCK:-0}" = "1" ]; then warn "ALIPAY_MOCK=1 仍为模拟模式，上线需置 0"; fi
if [ -n "${ALIPAY_GATEWAY:-}" ] && [[ "$ALIPAY_GATEWAY" == *sandbox* ]]; then warn "ALIPAY_GATEWAY 仍为沙箱网关，上线需切正式"; fi

if [ "$fail" = 1 ]; then
  echo "存在缺失项，请补齐 .env 后重试"
  exit 1
fi
echo "环境校验通过"
