#!/usr/bin/env bash
# AI/ML 论文分析平台 - 一键部署/升级脚本
# 用法（在项目根目录，如 /opt/ai-literature-compare）: sudo bash deploy/deploy.sh
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "==> 首次部署：从 .env.example 生成 .env"
  cp .env.example .env
  echo "已生成 .env。请先编辑 .env 填入真实配置（参考 docs/配置核对表-2026-08-26.md）后重新运行本脚本"
  exit 1
fi

echo "==> 拉取最新代码（git 部署时生效）"
if [ -d .git ]; then
  git pull --ff-only
else
  echo "  （非 git 部署，跳过拉取）"
fi

echo "==> 构建并启动（自动构建前端 + 后端）"
docker compose up -d --build

echo "==> 等待健康检查"
for i in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    echo "健康检查通过"
    break
  fi
  sleep 2
  if [ "$i" = 30 ]; then
    echo "健康检查超时。请查看日志: docker compose logs -f app"
    exit 1
  fi
done

echo "==> 完成。建议执行: sudo bash deploy/verify.sh"
