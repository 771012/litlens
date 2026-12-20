#!/usr/bin/env bash
# AI/ML 论文分析平台 - 百度普通收录主动推送
# 用途：把公开页 URL（默认取 sitemap）批量推送给百度，缩短收录周期。
#      注意：主动推送只加快「被发现」，不改变排名，排名仍取决于内容与外链。
# 用法（项目根目录，服务器上）:
#   sudo bash deploy/baidu-push.sh                 # 推送 sitemap 里的全部 URL
#   sudo bash deploy/baidu-push.sh --dry-run       # 只打印将要推送的 URL
#   sudo bash deploy/baidu-push.sh --url https://litlens.cn/blog/xxx/
#   sudo bash deploy/baidu-push.sh --sitemap frontend/dist/sitemap.xml
# Token 获取：百度搜索资源平台 -> 普通收录 -> API 提交 -> 准入密钥
# 配置（任选其一，环境变量优先）:
#   1) 环境变量 BAIDU_PUSH_TOKEN=xxx
#   2) 服务器 .env 中写入 BAIDU_PUSH_TOKEN=xxx（脚本自动读取，无需 export）
set -euo pipefail

cd "$(dirname "$0")/.."

ENDPOINT="${BAIDU_PUSH_ENDPOINT:-https://data.zz.baidu.com/urls}"
BATCH="${BAIDU_PUSH_BATCH:-100}"
SITEMAP_FILE="${BAIDU_PUSH_SITEMAP:-}"
SINGLE_URLS=""
DRY_RUN=0

usage() {
  cat <<'USAGE'
用法: bash deploy/baidu-push.sh [选项]

  --url <url>       只推送指定 URL，可用逗号分隔或重复指定
  --sitemap <file>  指定本地 sitemap 文件（默认 auto：本地 dist -> 线上抓取）
  --batch <n>       每个请求推送的 URL 条数，1-2000，默认 100
  --dry-run         只打印将要推送的 URL，不发请求
  -h, --help        显示本帮助

环境变量:
  BAIDU_PUSH_TOKEN     百度普通收录准入密钥（必填）
  BAIDU_PUSH_SITE      推送站点，默认从 frontend/scripts/seo/site.mjs 读取
  BAIDU_PUSH_ENDPOINT  推送接口，默认 https://data.zz.baidu.com/urls
  BAIDU_PUSH_BATCH     每批条数，默认 100

退出码: 0 成功 / 1 参数或缺配置 / 2 推送失败或 token 无效 / 3 当日配额已用尽
USAGE
}

need_value() {
  [ $# -ge 2 ] && [ -n "${2:-}" ] || { echo "==> 参数缺少取值: $1"; exit 1; }
}

while [ $# -gt 0 ]; do
  case "$1" in
    --url)      need_value "$@"; SINGLE_URLS="${SINGLE_URLS}${SINGLE_URLS:+,}$2"; shift 2 ;;
    --sitemap)  need_value "$@"; SITEMAP_FILE="$2"; shift 2 ;;
    --batch)    need_value "$@"; BATCH="$2"; shift 2 ;;
    --dry-run)  DRY_RUN=1; shift ;;
    -h|--help)  usage; exit 0 ;;
    *) echo "==> 未知参数: $1"; usage; exit 1 ;;
  esac
done

case "$BATCH" in
  ''|*[!0-9]*) echo "==> --batch 必须是数字，当前: $BATCH"; exit 1 ;;
esac
if [ "$BATCH" -lt 1 ] || [ "$BATCH" -gt 2000 ]; then
  echo "==> --batch 需在 1-2000 之间，当前: $BATCH"; exit 1
fi

# 从 .env 读取配置（只做 KEY=VALUE 解析，不 source，避免执行任意内容）
read_env_var() {
  local key="$1"
  [ -f .env ] || return 0
  grep -E "^${key}=" .env 2>/dev/null | tail -n 1 | cut -d= -f2- | tr -d '\r' \
    | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' \
    | sed -e "s/^'//" -e "s/'$//" || true
}

[ -n "${BAIDU_PUSH_TOKEN:-}" ] || BAIDU_PUSH_TOKEN="$(read_env_var BAIDU_PUSH_TOKEN)"
[ -n "${BAIDU_PUSH_SITE:-}" ]  || BAIDU_PUSH_SITE="$(read_env_var BAIDU_PUSH_SITE)"

# 站点域名取自 SEO 生成器的单一来源，避免和 canonical 不一致
if [ -z "${BAIDU_PUSH_SITE:-}" ] && [ -f frontend/scripts/seo/site.mjs ]; then
  BAIDU_PUSH_SITE="$(grep -oE "SITE_URL = '[^']+'" frontend/scripts/seo/site.mjs | head -n 1 | sed -E "s/.*'([^']+)'.*/\1/" || true)"
fi
BAIDU_PUSH_SITE="${BAIDU_PUSH_SITE:-https://litlens.cn}"

case "$BAIDU_PUSH_SITE" in
  http://*|https://*) ;;
  *) echo "==> 站点地址需带协议，当前: $BAIDU_PUSH_SITE"; exit 1 ;;
esac

urls_file="$(mktemp)"
tmp_dir="$(mktemp -d)"
cleanup() { rm -f "$urls_file"; rm -rf "$tmp_dir"; }
trap cleanup EXIT

# 1. 收集 URL
collect_urls() {
  if [ -n "$SINGLE_URLS" ]; then
    printf '%s\n' "$SINGLE_URLS" | tr ',' '\n' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' | sed '/^$/d'
    return 0
  fi
  if [ -n "$SITEMAP_FILE" ]; then
    [ -f "$SITEMAP_FILE" ] || { echo "==> 找不到 sitemap 文件: $SITEMAP_FILE"; exit 1; }
    grep -o '<loc>[^<]*</loc>' "$SITEMAP_FILE" | sed -e 's|<loc>||' -e 's|</loc>||'
    return 0
  fi
  if [ -f frontend/dist/sitemap.xml ]; then
    echo "==> 来源: 本地 frontend/dist/sitemap.xml" >&2
    grep -o '<loc>[^<]*</loc>' frontend/dist/sitemap.xml | sed -e 's|<loc>||' -e 's|</loc>||'
    return 0
  fi
  echo "==> 来源: 线上 ${BAIDU_PUSH_SITE}/sitemap.xml" >&2
  curl -fsS --max-time 30 "${BAIDU_PUSH_SITE}/sitemap.xml" \
    | grep -o '<loc>[^<]*</loc>' | sed -e 's|<loc>||' -e 's|</loc>||'
}

collect_urls > "$urls_file" 2>/dev/null || true
if [ ! -s "$urls_file" ]; then
  echo "==> 没有取到任何 URL"
  echo "    本地可先执行: cd frontend && npm run build"
  exit 1
fi

# 按站点过滤 + 去重（保持 sitemap 顺序，首页优先），剔除跨站 URL
awk -v site="$BAIDU_PUSH_SITE" 'index($0, site) == 1 && !seen[$0]++' "$urls_file" > "$tmp_dir/urls.txt"
skipped=$(( $(wc -l < "$urls_file") - $(wc -l < "$tmp_dir/urls.txt") ))
mv "$tmp_dir/urls.txt" "$urls_file"
total="$(wc -l < "$urls_file" | tr -d ' ')"
if [ "$total" = 0 ]; then
  echo "==> 过滤后没有属于 ${BAIDU_PUSH_SITE} 的 URL"; exit 1
fi

echo "==> 站点: ${BAIDU_PUSH_SITE}"
echo "==> 接口: ${ENDPOINT}"
echo "==> 待推送: ${total} 条（每批 ${BATCH} 条，已跳过 ${skipped} 条跨站 URL）"

if [ "$DRY_RUN" = 1 ]; then
  echo "==> 以下为将要推送的 URL（--dry-run，未发请求）:"
  sed -e 's/^/    /' "$urls_file"
  exit 0
fi

if [ -z "${BAIDU_PUSH_TOKEN:-}" ]; then
  echo "==> 缺少 BAIDU_PUSH_TOKEN"
  echo "    获取: 百度搜索资源平台 -> 普通收录 -> API 提交 -> 准入密钥"
  echo "    配置: export BAIDU_PUSH_TOKEN=xxx，或写入服务器 .env 后重试"
  exit 1
fi

split -l "$BATCH" "$urls_file" "$tmp_dir/batch-"

pushed=0
rejected=0
remain=""
exit_code=0

for f in "$tmp_dir"/batch-*; do
  n="$(wc -l < "$f" | tr -d ' ')"
  echo "==> 推送 $(basename "$f")：${n} 条"
  resp_file="${f}.resp"
  if ! http_code="$(curl -sS -o "$resp_file" -w '%{http_code}' --max-time 30 -X POST \
    -H 'Content-Type:text/plain' \
    --data-binary @"$f" \
    "${ENDPOINT}?site=${BAIDU_PUSH_SITE}&token=${BAIDU_PUSH_TOKEN}")"; then
    http_code="000"
  fi
  body="$(cat "$resp_file" 2>/dev/null || true)"
  echo "    HTTP ${http_code}  ${body}"

  case "$http_code" in
    200)
      ok="$(printf '%s' "$body" | grep -o '"success":[0-9]*' | head -n 1 | cut -d: -f2 || true)"
      cur_remain="$(printf '%s' "$body" | grep -o '"remain":[0-9]*' | head -n 1 | cut -d: -f2 || true)"
      ok="${ok:-0}"
      [ -n "$cur_remain" ] && remain="$cur_remain"
      pushed=$((pushed + ok))
      if [ "$ok" -lt "$n" ]; then
        rejected=$((rejected + n - ok))
        echo "    [警告] 本批 ${n} 条中仅 ${ok} 条被接收（可能是配额或 URL 校验），其余已跳过"
      fi
      ;;
    400)
      echo "    [警告] 当日配额已用尽（over quota），本批未推送"
      rejected=$((rejected + n)); exit_code=3; break ;;
    401|403)
      echo "    [错误] token 无效或站点未通过验证，请核对准入密钥与站点地址"
      rejected=$((rejected + n)); exit_code=2; break ;;
    *)
      echo "    [错误] 请求失败（HTTP ${http_code}），请检查网络与接口地址"
      rejected=$((rejected + n)); exit_code=2; break ;;
  esac
done

echo "==> 结果：推送成功 ${pushed} 条，未推送 ${rejected} 条"
[ -n "$remain" ] && echo "==> 百度返回当日剩余配额: ${remain}"
if [ "$exit_code" = 0 ]; then
  echo "==> 完成。建议 24-48 小时后到百度资源平台查看「普通收录 -> 提交记录」与索引量变化"
elif [ "$exit_code" = 3 ]; then
  echo "==> 配额用尽是正常现象，明天再跑一次即可；新站每日额度通常很小"
fi
exit "$exit_code"
