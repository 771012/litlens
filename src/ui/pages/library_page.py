"""文献库管理页面"""
import uuid
import streamlit as st
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from src.config import PDF_DIR
from src.services.database import get_all_papers, add_paper, delete_paper, update_paper_category
from src.services.pdf_parser import extract_pdf_metadata, save_uploaded_pdf, get_page_count
from src.services.vector_store import add_paper_to_vector, delete_paper_from_vector


def render_library_page():
    st.header("📂 私有文献库")
    st.caption("本地PDF批量上传 · 持久化存储 · 增量导入 · 无数量限制")

    # === 上传区域 ===
    with st.expander("📤 上传新论文", expanded=True):
        uploaded_files = st.file_uploader(
            "选择PDF文件（支持多选）",
            type=["pdf"],
            accept_multiple_files=True,
            key="pdf_uploader",
        )

        if uploaded_files and st.button("✅ 确认上传并入库", type="primary"):
            progress_bar = st.progress(0)
            status_text = st.empty()

            for idx, uploaded_file in enumerate(uploaded_files):
                status_text.text(f"正在处理: {uploaded_file.name} ({idx+1}/{len(uploaded_files)})")

                # 1. 保存文件
                filepath = save_uploaded_pdf(uploaded_file, str(PDF_DIR))

                # 2. 提取元数据
                metadata = extract_pdf_metadata(filepath)
                file_size = uploaded_file.size

                # 3. 入库
                paper_id = str(uuid.uuid4())
                add_paper(
                    paper_id=paper_id,
                    title=metadata["title"] or uploaded_file.name,
                    filename=Path(filepath).name,
                    filepath=filepath,
                    authors=metadata.get("author", ""),
                    file_size=file_size,
                )

                # 4. 向量化（静默处理）
                try:
                    from src.services.pdf_parser import extract_text_from_pdf
                    text = extract_text_from_pdf(filepath)
                    add_paper_to_vector(
                        paper_id=paper_id,
                        text=text,
                        metadata={"title": metadata["title"], "filename": Path(filepath).name},
                    )
                except Exception as e:
                    st.warning(f"向量化跳过: {uploaded_file.name} - {e}")

                progress_bar.progress((idx + 1) / len(uploaded_files))

            status_text.text(f"✅ 成功上传 {len(uploaded_files)} 篇论文！")
            st.rerun()

    st.divider()

    # === 文献列表 ===
    papers = get_all_papers()

    if not papers:
        st.info("📭 文献库为空，请上传PDF论文开始使用。")
        return

    st.subheader(f"已收录论文（{len(papers)} 篇）")

    # 搜索和筛选
    col1, col2 = st.columns([3, 1])
    with col1:
        search_query = st.text_input("🔍 搜索论文", placeholder="输入标题关键词...")
    with col2:
        category_filter = st.selectbox("分类筛选", ["全部", "未分类", "注意力机制", "大模型", "计算机视觉", "自然语言处理", "强化学习"])

    filtered_papers = papers
    if search_query:
        filtered_papers = [p for p in papers if search_query.lower() in p["title"].lower()]
    if category_filter != "全部":
        if category_filter == "未分类":
            filtered_papers = [p for p in filtered_papers if not p.get("category")]
        else:
            filtered_papers = [p for p in filtered_papers if p.get("category") == category_filter]

    # 展示论文列表
    for paper in filtered_papers:
        with st.container():
            col1, col2, col3 = st.columns([4, 1, 1])
            with col1:
                st.markdown(f"**{paper['title']}**")
                meta_parts = []
                if paper.get("authors"):
                    meta_parts.append(f"👤 {paper['authors']}")
                if paper.get("year"):
                    meta_parts.append(f"📅 {paper['year']}")
                meta_parts.append(f"📄 {paper['filename']}")
                size_mb = round(paper.get("file_size", 0) / 1024 / 1024, 1)
                meta_parts.append(f"💾 {size_mb}MB")
                st.caption(" | ".join(meta_parts))
            with col2:
                new_cat = st.selectbox(
                    "分类",
                    ["未分类", "注意力机制", "大模型", "计算机视觉", "自然语言处理", "强化学习"],
                    key=f"cat_{paper['id']}",
                )
                if new_cat != (paper.get("category") or "未分类"):
                    update_paper_category(paper["id"], new_cat)
            with col3:
                if st.button("🗑️ 删除", key=f"del_{paper['id']}"):
                    delete_paper(paper["id"])
                    delete_paper_from_vector(paper["id"])
                    st.rerun()
