# -*- coding: utf-8 -*-
"""AI领域文献对比Agent工具 - Streamlit 主入口

⚠️ 注意: Streamlit UI 为可选/开发模式界面
生产环境推荐使用 Vue.js + FastAPI 前端 (frontend/ 目录)
启动方式: streamlit run app.py
"""
import streamlit as st
import sys
from pathlib import Path

# 确保项目根目录在 Python 路径中
ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR))

from src.services.database import init_db
from src.ui.components.sidebar import render_sidebar
from src.ui.pages.library_page import render_library_page
from src.ui.pages.extraction_page import render_extraction_page
from src.ui.pages.comparison_page import render_comparison_page
from src.ui.pages.chat_page import render_chat_page

# === 页面配置 ===
st.set_page_config(
    page_title="AI文献对比Agent",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
)

# === 初始化数据库 ===
init_db()

# === 渲染侧边栏 ===
current_page = render_sidebar()

# === 路由页面 ===
page_renderers = {
    "library": render_library_page,
    "extraction": render_extraction_page,
    "comparison": render_comparison_page,
    "chat": render_chat_page,
}

renderer = page_renderers.get(current_page, render_library_page)
renderer()
