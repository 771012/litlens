#!/usr/bin/env bash
# AI/ML 论文分析平台 - nginx 域名 + HTTPS 配置脚本
# 用法（在项目根目录）: sudo bash deploy/setup-nginx.sh 你的域名
# 说明：自动完成「临时 HTTP 配置 -> 签发证书 -> 安装正式 HTTPS 配置」
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "用法: sudo bash deploy/setup-nginx.sh 你的域名（例如 your-domain.com）"
  exit 1
fi

DOMAIN="$1"
cd "$(dirname "$0")/.."
mkdir -p /var/www/certbot

echo "==> 1/3 安装临时 HTTP 配置（用于 ACME 签发）"
cat > /etc/nginx/conf.d/ai-literature-acme.conf <<EOF
server {
    listen 80;
    server_name $DOMAIN www.$DOMAIN;
    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }
    location / {
        return 301 https://\$host\$request_uri;
    }
}
EOF
rm -f /etc/nginx/conf.d/ai-literature.conf
nginx -t
systemctl reload nginx

echo "==> 2/3 申请证书（certbot webroot，包含 www 子域；证书未到期且无需扩展时自动跳过）"
if ! certbot certonly --webroot -w /var/www/certbot -d "$DOMAIN" -d "www.$DOMAIN" --expand --non-interactive --agree-tos --email admin@"$DOMAIN" --deploy-hook "systemctl reload nginx"; then
  echo "  www 子域签发失败（常见原因：www 未解析到本机），回退为仅主域"
  certbot certonly --webroot -w /var/www/certbot -d "$DOMAIN" --deploy-hook "systemctl reload nginx"
fi

echo "==> 3/3 安装正式 HTTPS 配置并替换域名"
sed "s/your-domain.com/$DOMAIN/g" deploy/nginx.conf > /etc/nginx/conf.d/ai-literature.conf
rm -f /etc/nginx/conf.d/ai-literature-acme.conf
echo "==> 安装维护页（升级窗口/故障时兜底显示）"
mkdir -p /var/www/ai-literature
cp deploy/maintenance.html /var/www/ai-literature/maintenance.html
nginx -t
systemctl reload nginx

echo "完成。站点: https://$DOMAIN"
