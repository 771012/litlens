# ============================================
# 阶段1: 构建前端
# ============================================
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend

# 安装依赖
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --prefer-offline

# 内网管理端“返回公共站点”链接地址（构建期注入）
ARG VITE_PUBLIC_APP_URL=https://litlens.cn
ENV VITE_PUBLIC_APP_URL=${VITE_PUBLIC_APP_URL}

# 构建前端
COPY frontend/ ./
RUN npm run build


# ============================================
# 阶段2: 构建后端 + 运行
# ============================================
FROM python:3.11-slim AS production

WORKDIR /app

# 安装系统依赖 (PyMuPDF 需要)
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖（默认使用阿里云 PyPI 镜像，避免直连 files.pythonhosted.org 超时）
# 如需覆盖镜像：docker build --build-arg PIP_INDEX_URL=https://pypi.org/simple/ ...
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ENV PIP_INDEX_URL=${PIP_INDEX_URL}
COPY requirements.txt .
# 依赖体积大（streamlit/chromadb/pandas），国内网络不稳时单次构建可能读超时：
# 1. --timeout 120 --retries 10：单次读超时上限与重试次数都比 pip 默认值宽松
# 2. BuildKit 缓存挂载替代 --no-cache-dir：构建中断/重试时已下载的 wheel
#    不会丢失，重跑只补缺失部分（docker compose v2 默认启用 BuildKit）
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --prefer-binary --timeout 120 --retries 10 -r requirements.txt && \
    pip install --prefer-binary --timeout 120 --retries 10 gunicorn

# 复制后端代码
COPY backend/ backend/
COPY src/ src/
COPY domains/ domains/
COPY eval/ eval/
COPY scripts/ scripts/
COPY app.py .

# 复制前端构建产物
COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist

# 创建数据目录
RUN mkdir -p data/pdfs data/chroma_db data/db data/logs

# 环境变量
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV SKIP_CONFIG_VALIDATION=0
ENV APP_ENV=production

# 暴露端口
EXPOSE 8000

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')" || exit 1

# 启动命令
CMD ["sh", "-c", "gunicorn backend.main:app --worker-class uvicorn.workers.UvicornWorker --workers ${WEB_CONCURRENCY:-2} --bind 0.0.0.0:8000 --timeout 300 --access-logfile - --error-logfile -"]
