#!/usr/bin/env bash
# AI 文献对比 - 内网管理后台一键安装（方案2）
# 用法：sudo bash deploy/setup-admin.sh
# 可选环境变量：ADMIN_PORT（默认8081）、ADMIN_USER（默认admin）、ADMIN_KEY（指定密钥，默认自动生成）
set -euo pipefail

cd "$(dirname "$0")/.."

ENV_FILE="${ENV_FILE:-.env}"
ADMIN_PORT="${ADMIN_PORT:-8081}"
ADMIN_USER="${ADMIN_USER:-admin}"

if [ ! -f "$ENV_FILE" ]; then
  echo "[错误] 缺少 $ENV_FILE，请先运行 deploy/deploy.sh 完成部署"
  exit 1
fi

echo "==> [1/5] 确保 ADMIN_API_KEY 已配置"
ADMIN_KEY="${ADMIN_KEY:-}"
if [ -z "$ADMIN_KEY" ] && grep -q '^ADMIN_API_KEY=' "$ENV_FILE" 2>/dev/null; then
  ADMIN_KEY=$(sed -n 's/^ADMIN_API_KEY=//p' "$ENV_FILE" | head -1 | tr -d '\r')
  echo "    复用 $ENV_FILE 中的 ADMIN_API_KEY"
fi
if [ -z "$ADMIN_KEY" ]; then
  ADMIN_KEY=$(openssl rand -hex 32)
  printf '\n# 内网管理端鉴权（由内网 nginx 注入 X-Admin-Key）\nADMIN_API_KEY=%s\n' "$ADMIN_KEY" >> "$ENV_FILE"
  echo "    已生成并写入 ADMIN_API_KEY 到 $ENV_FILE（应用容器稍后重启生效）"
  APP_RESTART=1
fi

echo "==> [2/5] 生成 nginx Basic Auth 口令（独立管理员口令）"
if [ -f /etc/nginx/.admin_htpasswd ]; then
  echo "    已存在 /etc/nginx/.admin_htpasswd（如需重置请删除该文件后重跑）"
else
  read -rsp "    请输入内网管理后台登录密码: " ADMIN_PASS; echo
  if [ -z "$ADMIN_PASS" ]; then
    echo "[错误] 密码不能为空"
    exit 1
  fi
  HASH=$(openssl passwd -apr1 "$ADMIN_PASS")
  echo "${ADMIN_USER}:${HASH}" > /etc/nginx/.admin_htpasswd
  # nginx worker（www-data）请求时需要读取口令文件，权限必须对 nginx 可读
  chmod 644 /etc/nginx/.admin_htpasswd
  echo "    已生成 /etc/nginx/.admin_htpasswd（用户: ${ADMIN_USER}）"
fi

echo "==> [3/5] 安装内网 nginx 配置（端口 ${ADMIN_PORT}）"
ADMIN_CONF=/etc/nginx/conf.d/ai-literature-admin.conf
sed -e "s|__ADMIN_API_KEY__|${ADMIN_KEY}|g" \
    -e "s|listen 8081;|listen ${ADMIN_PORT};|g" \
    deploy/nginx-admin.conf > "$ADMIN_CONF"
chmod 600 "$ADMIN_CONF"

echo "==> [4/5] nginx 校验并重载"
nginx -t
systemctl reload nginx

echo "==> [5/5] 让应用容器加载新的 ADMIN_API_KEY"
if [ "${APP_RESTART:-0}" = "1" ]; then
  docker compose up -d --no-deps --force-recreate app
  echo "    应用容器已重建"
else
  echo "    ADMIN_API_KEY 未变化，无需重启"
fi

echo
echo "=============================================="
echo " 内网管理后台已就绪："
echo "   地址: http://<内网IP>:${ADMIN_PORT}/admin.html"
echo "   登录: HTTP Basic Auth（用户 ${ADMIN_USER}，密码为刚才设置的口令）"
echo "   生产公共端 /admin.html 已被 nginx 屏蔽（返回 404）"
echo "   请确认防火墙已允许内网访问 ${ADMIN_PORT}（ufw allow from <内网网段> to any port ${ADMIN_PORT} proto tcp）"
echo "=============================================="
