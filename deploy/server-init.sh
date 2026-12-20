#!/usr/bin/env bash
# AI/ML 论文分析平台 - 服务器一键初始化脚本（Ubuntu 22.04/24.04）
# 用法（在服务器上，项目目录内）: sudo bash deploy/server-init.sh
set -euo pipefail

echo "==> 1/7 更新系统包"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get upgrade -y

echo "==> 2/7 配置 Swap（2G 内存防 OOM 兜底）"
# 调低 swappiness，优先使用物理内存，swap 仅作兜底
echo 'vm.swappiness=10' > /etc/sysctl.d/99-swappiness.conf
sysctl --system >/dev/null 2>&1 || true

if swapon --show | grep -q '/swapfile'; then
  echo "    /swapfile 已启用，跳过创建。"
else
  if [ ! -f /swapfile ]; then
    echo "    创建 4G swap 文件（fallocate 失败则用 dd 回退）..."
    fallocate -l 4G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=4096
  else
    echo "    /swapfile 已存在但未启用，直接启用..."
  fi
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  echo "    Swap 已启用："
  swapon --show
fi

echo "==> 3/7 安装基础工具（git/curl）"
apt-get install -y git curl

echo "==> 4/7 安装 Docker + compose 插件"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker
docker compose version

echo "==> 5/7 安装 nginx + certbot"
apt-get install -y nginx certbot

echo "==> 6/7 防火墙（只开 SSH/80/443）"
apt-get install -y ufw
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo "==> 7/7 自动安全更新"
apt-get install -y unattended-upgrades
dpkg-reconfigure -f noninteractive unattended-upgrades || true

echo "服务器初始化完成。下一步："
echo "  1) 上传/克隆代码到 /opt/ai-literature-compare"
echo "  2) sudo bash deploy/deploy.sh（首次会生成 .env 并提示填写）"
echo "  3) sudo bash deploy/setup-nginx.sh 你的域名"
