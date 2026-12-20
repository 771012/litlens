"""多篇文献横向对比页面"""
import streamlit as st
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from src.services.database import get_all_papers, get_extraction
from src.services.comparison import compare_papers, generate_comparison_table


def render_comparison_page():
    st.header("📊 多篇文献横向对比")
    st.caption("自由勾选论文 · 生成结构化对比表 · 自动挖掘Research Gap")

    papers = get_all_papers()
    if not papers:
        st.warning("📭 文献库为空，请先上传论文。")
        return

    # 检查哪些论文已有抽取结果
    papers_with_extraction = []
    papers_without_extraction = []
    for paper in papers:
        if get_extraction(paper["id"]):
            papers_with_extraction.append(paper)
        else:
            papers_without_extraction.append(paper)

    if not papers_with_extraction:
        st.warning("⚠️ 暂无已抽取的论文，请先在「结构化抽取」页面对论文执行抽取。")
        return

    if papers_without_extraction:
        with st.expander(f"⚠️ 以下 {len(papers_without_extraction)} 篇论文尚未抽取"):
            for p in papers_without_extraction:
                st.caption(f"- {p['title']}")

    st.divider()

    # === 勾选论文 ===
    st.subheader("选择对比论文")
    st.caption("勾选至少2篇已有抽取结果的论文")

    selected_ids = []
    selected_titles = {}
    cols = st.columns(2)
    for idx, paper in enumerate(papers_with_extraction):
        with cols[idx % 2]:
            if st.checkbox(
                paper["title"],
                key=f"cmp_{paper['id']}",
                help=paper["filename"],
            ):
                selected_ids.append(paper["id"])
                selected_titles[paper["id"]] = paper["title"]

    st.divider()

    # === 执行对比 ===
    if len(selected_ids) < 2:
        st.info(f"已选 {len(selected_ids)} 篇，请至少选择 2 篇论文进行对比。")
        return

    st.subheader(f"对比分析（{len(selected_ids)} 篇）")

    col1, col2 = st.columns(2)
    with col1:
        run_comparison = st.button("🚀 生成完整对比报告", type="primary", use_container_width=True)
    with col2:
        run_table = st.button("📋 仅生成对比表格", use_container_width=True)

    # 预加载抽取数据
    extractions = {pid: get_extraction(pid) for pid in selected_ids}

    if run_table:
        with st.spinner("正在生成对比表格..."):
            try:
                table = generate_comparison_table(selected_ids, extractions)
                st.session_state["comparison_table"] = table
            except Exception as e:
                st.error(f"生成失败: {e}")

    if run_comparison:
        with st.spinner("正在生成完整对比报告（约60秒）..."):
            try:
                report = compare_papers(
                    selected_ids, paper_titles=selected_titles
                )
                report_text = report.get("report", report) if isinstance(report, dict) else report
                st.session_state["comparison_report"] = report_text
            except Exception as e:
                st.error(f"对比分析失败: {e}")
                st.info("请检查 LLM API 配置")

    # === 展示结果 ===
    if "comparison_table" in st.session_state:
        st.divider()
        st.subheader("📋 对比表格")
        st.markdown(st.session_state["comparison_table"])

    if "comparison_report" in st.session_state:
        st.divider()
        st.subheader("📄 对比分析报告")
        st.markdown(st.session_state["comparison_report"])

        # 导出
        st.divider()
        col1, col2 = st.columns(2)
        with col1:
            if st.button("📋 复制报告", use_container_width=True):
                st.code(st.session_state["comparison_report"], language="markdown")
        with col2:
            st.download_button(
                "💾 下载报告",
                data=st.session_state["comparison_report"].encode("utf-8"),
                file_name="literature_comparison_report.md",
                mime="text/markdown",
                use_container_width=True,
            )
