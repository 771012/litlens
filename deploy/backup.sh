#!/usr/bin/env bash
# AI/ML 论文分析平台 - 数据备份（SQLite + PDF + Chroma）
# 用法（项目根目录）: sudo bash deploy/backup.sh [备份输出目录，默认当前目录]
set -euo pipefail

cd "$(dirname "$0")/.."
OUT="${1:-.}"
mkdir -p "$OUT"
STAMP="$(date +%F_%H%M%S)"
FILE="$OUT/backup-$STAMP.tar.gz"
tar czf "$FILE" data
echo "已备份: $FILE"
echo "大小: $(du -h "$FILE" | cut -f1)"
