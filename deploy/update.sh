#!/usr/bin/env bash
# AI/ML 论文分析平台 - 优雅更新脚本
# 设计目标：构建阶段老容器继续服务（用户无感知），仅在容器切换时有几秒窗口，
#           该窗口由 nginx 维护页兜底（502/503/504 -> maintenance.html），健康检查失败自动回滚。
# 用法（项目根目录，如 /opt/ai-literature-compare）:
#   sudo bash deploy/update.sh                 # 备份 + 拉代码 + 构建 + 切换 + 健康检查 + 自动回滚 + 百度推送
#   sudo bash deploy/update.sh --no-backup     # 跳过备份（不推荐）
#   sudo bash deploy/update.sh --no-build      # 跳过构建（仅切换/回滚已构建好的镜像）
#   sudo bash deploy/update.sh --no-pull       # 跳过 git pull（本地已是最新时使用）
#   sudo bash deploy/update.sh --no-baidu-push # 跳过部署成功后的百度主动推送（SEO）
set -euo pipefail

cd "$(dirname "$0")/.."

APP_CONTAINER="${APP_CONTAINER:-ai-literature-compare}"
APP_IMAGE="${APP_IMAGE:-ai-literature-compare-app}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:8000/api/health}"
RETRIES="${RETRIES:-30}"
SLEEP="${SLEEP:-2}"

DO_BACKUP=1
DO_BUILD=1
DO_PULL=1
DO_BAIDU_PUSH="${BAIDU_PUSH:-1}"

for arg in "$@"; do
  case "$arg" in
    --no-backup) DO_BACKUP=0 ;;
    --no-build)  DO_BUILD=0 ;;
    --no-pull)   DO_PULL=0 ;;
    --no-baidu-push) DO_BAIDU_PUSH=0 ;;
    -h|--help)
      echo "用法: sudo bash deploy/update.sh [--no-backup] [--no-build] [--no-pull] [--no-baidu-push]"
      exit 0 ;;
    *) echo "未知参数: $arg"; exit 1 ;;
  esac
done

# 0. 前置检查
[ -f .env ] || { echo "==> 缺少 .env，请先完成首次部署（deploy.sh）"; exit 1; }
command -v docker >/dev/null 2>&1 || { echo "==> 未找到 docker"; exit 1; }

# 百度推送 token：环境变量优先，其次 .env（与 deploy/baidu-push.sh 的读取规则一致）
has_baidu_token() {
  if [ -n "${BAIDU_PUSH_TOKEN:-}" ]; then return 0; fi
  [ -f .env ] || return 1
  grep -qE '^[[:space:]]*BAIDU_PUSH_TOKEN=[^[:space:]]' .env
}

# 1. 备份
if [ "$DO_BACKUP" = 1 ]; then
  echo "==> [1/7] 备份数据到 $BACKUP_DIR"
  mkdir -p "$BACKUP_DIR"
  bash deploy/backup.sh "$BACKUP_DIR"
fi

# 2. 拉取最新代码
if [ "$DO_PULL" = 1 ] && [ -d .git ]; then
  echo "==> [2/7] 拉取最新代码（git pull --ff-only）"
  git pull --ff-only
fi

# 3. 记录当前镜像（用于失败回滚）
echo "==> [3/7] 记录当前镜像以便回滚"
CURRENT_IMG=""
if docker inspect "$APP_CONTAINER" >/dev/null 2>&1; then
  CURRENT_IMG="$(docker inspect -f '{{.Image}}' "$APP_CONTAINER")"
  docker tag "$CURRENT_IMG" "$APP_IMAGE:previous" 2>/dev/null || true
  echo "  已标记当前镜像为 $APP_IMAGE:previous"
fi

# 4. 构建新镜像（老容器继续服务，不停机）
if [ "$DO_BUILD" = 1 ]; then
  echo "==> [4/7] 构建新镜像（老容器继续服务）"
  docker compose build app
fi

# 5. 切换容器
echo "==> [5/7] 重建并启动 app 容器"
docker compose up -d --no-deps --force-recreate app

# 6. 健康检查
echo "==> [6/7] 等待健康检查（最多 $((RETRIES * SLEEP)) 秒）"
ok=0
for i in $(seq 1 "$RETRIES"); do
  if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then ok=1; break; fi
  sleep "$SLEEP"
done

if [ "$ok" = 1 ]; then
  echo "==> 更新成功，服务已恢复"

  # 7. 百度主动推送（SEO）
  if [ "$DO_BAIDU_PUSH" != 1 ]; then
    echo "==> [7/7] 跳过百度主动推送（--no-baidu-push）"
  elif ! has_baidu_token; then
    echo "==> [7/7] 跳过百度主动推送（未配置 BAIDU_PUSH_TOKEN，见 .env.example）"
  else
    echo "==> [7/7] 百度主动推送（SEO）"
    if bash deploy/baidu-push.sh; then
      echo "  推送完成"
    else
      rc=$?
      echo "  [警告] 百度推送失败（退出码 ${rc}），不影响本次部署；可稍后重试: sudo bash deploy/baidu-push.sh"
    fi
  fi

  echo "建议执行: sudo bash deploy/verify.sh"
  exit 0
fi

# 7. 失败回滚
echo "==> 健康检查失败，尝试回滚到 previous 镜像"
if [ -n "$CURRENT_IMG" ]; then
  APP_IMAGE_TAG=previous docker compose up -d --no-deps --force-recreate app
  ok=0
  for i in $(seq 1 "$RETRIES"); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then ok=1; break; fi
    sleep "$SLEEP"
  done
  if [ "$ok" = 1 ]; then
    echo "==> 已回滚并恢复服务（本次更新失败，请检查日志排查）"
    exit 1
  fi
  echo "==> 回滚也失败，请人工介入: docker compose logs -f app"
  exit 1
fi
echo "==> 无 previous 镜像可回滚，请人工检查日志"
exit 1
