#!/usr/bin/env bash
# AI/ML 论文分析平台 - 上线冒烟检查
# 用法（服务器上，项目根目录）:
#   sudo bash deploy/verify.sh                # 检查本地后端 127.0.0.1:8000
#   sudo bash deploy/verify.sh https://你的域名  # 检查公网入口（nginx + HTTPS）
set -euo pipefail

BASE="${1:-http://127.0.0.1:8000}"
code() { curl -s -o /dev/null -w "%{http_code}" "$1" || echo 000; }

echo "==> 健康检查  $BASE/api/health"
c=$(code "$BASE/api/health")
echo "  -> $c"
[ "$c" = "200" ] || echo "  [警告] 健康检查异常"

echo "==> 首页/登录页  $BASE/"
c=$(code "$BASE/")
echo "  -> $c"
[ "$c" = "200" ] && echo "  [OK] SPA 可访问" || echo "  [警告] 首页异常"

echo "==> 支付套餐列表接口可达性  $BASE/api/payment/plans"
c=$(code "$BASE/api/payment/plans")
echo "  -> $c（未登录返回 401/403 属正常，确认非 5xx）"
case "$c" in 401|403) echo "  [OK] 接口可达且鉴权生效" ;; 5*) echo "  [警告] 接口 5xx" ;; *) echo "  [?] 返回值 $c，请人工确认" ;; esac

echo "==> 公开页（SEO）状态码"
PUBLIC_URLS=(
  "/" "/features" "/pricing" "/blog/" "/blog/rag-paper-reading-method/"
  "/robots.txt" "/sitemap.xml" "/library" "/login"
)
for u in "${PUBLIC_URLS[@]}"; do
  c=$(code "$BASE$u")
  if [ "$c" = "200" ]; then echo "  [OK]   200  $u"; else echo "  [警告] $c  $u"; fi
done

echo "==> 不存在的路径应返回 404  $BASE/no-such-page"
c=$(code "$BASE/no-such-page")
echo "  -> $c"
[ "$c" = "404" ] && echo "  [OK] 404 生效（未被 SPA 兜底为 200）" || echo "  [警告] 期望 404"

echo "==> 爬虫视角：首页不能是空壳"
body=$(curl -s "$BASE/" || true)
if printf '%s' "$body" | grep -q 'id="app"'; then
  echo "  [警告] / 返回 SPA 空壳，公开页未生效（检查镜像内是否含 frontend/content 构建产物）"
else
  echo "  [OK] / 为服务端渲染正文"
fi
printf '%s' "$body" | grep -qi '<h1' && echo "  [OK] / 含 h1" || echo "  [警告] / 缺少 h1"

echo "==> sitemap 条目数"
sm=$(curl -s "$BASE/sitemap.xml" || true)
n=$(printf '%s' "$sm" | grep -c '<loc>' || true)
echo "  -> $n 条"
[ "$n" -ge 7 ] && echo "  [OK] sitemap 含公开页" || echo "  [警告] 条目偏少（期望 >= 7）"

echo "==> 完成。若有 5xx 请查看: docker compose logs -f app"
