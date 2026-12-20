"""AI论文结构化抽取页面"""
import json
import streamlit as st
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from src.services.database import get_all_papers
from src.services.extraction import extract_paper_structure, get_cached_extraction


FIELD_LABELS = {
    "基础信息": {
        "title": "📄 论文标题",
        "authors": "👤 作者",
        "year": "📅 年份",
        "task_direction": "🎯 研究方向",
    },
    "核心技术": {
        "model_architecture": "🏗️ 模型架构",
        "algorithm_idea": "💡 算法思路",
        "improvement": "🔧 改进方案",
    },
    "实验配置": {
        "datasets": "📊 数据集",
        "experiment_env": "🖥️ 实验环境",
        "metrics": "📏 评价指标",
    },
    "对比基准": {
        "baselines": "📐 基线算法",
        "comparison_models": "🔄 对比模型",
        "ablation_conclusion": "🔬 消融实验结论",
    },
    "论文短板": {
        "limitations": "⚠️ 局限性",
        "unsolved_problems": "❓ 未解决问题",
        "optimization_direction": "🚀 优化方向",
    },
}


def render_extraction_page():
    st.header("🔍 AI论文结构化抽取")
    st.caption("针对ML/DL论文定制 · 精准提取模型、数据集、评价指标等核心要素")

    papers = get_all_papers()
    if not papers:
        st.warning("📭 文献库为空，请先在「文献库管理」页面上传论文。")
        return

    # === 选择论文 ===
    paper_options = {p["id"]: f"{p['title']} ({p['filename']})" for p in papers}
    selected_id = st.selectbox(
        "选择要抽取的论文",
        options=list(paper_options.keys()),
        format_func=lambda x: paper_options[x],
    )

    if not selected_id:
        return

    selected_paper = next(p for p in papers if p["id"] == selected_id)

    # === 检查缓存 ===
    cached_data = get_cached_extraction(selected_id)

    col1, col2 = st.columns([1, 3])
    with col1:
        run_extract = st.button(
            "🚀 执行抽取" if not cached_data else "🔄 重新抽取",
            type="primary",
            use_container_width=True,
        )
    with col2:
        if cached_data:
            st.success("✅ 已有抽取结果，可直接查看或重新抽取")

    # === 执行抽取 ===
    if run_extract:
        with st.spinner("正在分析论文，请稍候（约30秒）..."):
            try:
                result = extract_paper_structure(
                    filepath=selected_paper["filepath"],
                    paper_id=selected_id,
                )
                cached_data = result
                st.rerun()
            except Exception as e:
                st.error(f"抽取失败: {e}")
                st.info("请检查 LLM API 配置（.env 文件中设置 LLM_API_KEY 等）")

    # === 展示结果 ===
    if cached_data:
        st.divider()
        st.subheader("📋 抽取结果")

        if cached_data.get("parse_error"):
            st.warning("JSON 解析失败，以下为原始响应：")
            st.code(cached_data.get("raw_response", "无内容"))
            return

        for section, fields in FIELD_LABELS.items():
            with st.expander(f"📑 {section}", expanded=True):
                section_data = cached_data.get(section, {})
                for field_key, label in fields.items():
                    value = section_data.get(field_key, "未提及")
                    st.markdown(f"**{label}**")
                    st.write(value if value else "未提及")
                    st.caption("")

        # 导出 JSON
        st.divider()
        st.subheader("📥 导出")
        col1, col2 = st.columns(2)
        with col1:
            if st.button("📋 复制JSON", use_container_width=True):
                json_str = json.dumps(cached_data, ensure_ascii=False, indent=2)
                st.code(json_str, language="json")
        with col2:
            st.download_button(
                "💾 下载JSON",
                data=json.dumps(cached_data, ensure_ascii=False, indent=2).encode("utf-8"),
                file_name=f"{selected_paper['title']}_extraction.json",
                mime="application/json",
                use_container_width=True,
            )
