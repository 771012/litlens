"""多轮Agent持续对话页面"""
import uuid
import streamlit as st
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from src.services.database import (
    get_all_papers, save_chat_message,
    get_chat_history, get_chat_sessions
)
from src.services.llm_client import chat_completion_stream
from src.agents.chat_service import build_chat_messages, CHAT_SYSTEM_PROMPT


def render_chat_page():
    st.header("💬 Agent持续对话")
    st.caption("基于已上传文献库 · 多轮深度科研交互 · 上下文持久化")

    papers = get_all_papers()

    # === 侧边栏: 论文关联 + 会话管理 ===
    with st.sidebar:
        st.subheader("对话关联论文")
        if papers:
            paper_options = {p["id"]: p["title"] for p in papers}
            context_paper_ids = st.multiselect(
                "选择本次对话关联的论文",
                options=list(paper_options.keys()),
                format_func=lambda x: paper_options[x],
                help="对话将基于这些论文的内容进行回答",
            )
        else:
            st.warning("文献库为空")
            context_paper_ids = []

        st.divider()

        # 对话会话管理
        st.subheader("对话历史")
        if "chat_session_id" not in st.session_state:
            st.session_state["chat_session_id"] = str(uuid.uuid4())

        if st.button("🆕 新建对话"):
            st.session_state["chat_session_id"] = str(uuid.uuid4())
            st.session_state["chat_messages"] = []
            st.rerun()

        st.caption(f"当前会话: {st.session_state['chat_session_id'][:8]}...")

    # === 初始化消息历史 ===
    if "chat_messages" not in st.session_state:
        history = get_chat_history(st.session_state.get("chat_session_id", ""))
        if history:
            st.session_state["chat_messages"] = history
        else:
            st.session_state["chat_messages"] = []

    # === 消息展示区 ===
    chat_container = st.container()
    with chat_container:
        for msg in st.session_state["chat_messages"]:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    # === 快捷问题模板 ===
    if not st.session_state["chat_messages"]:
        st.divider()
        st.subheader("💡 快速提问模板")
        col1, col2 = st.columns(2)
        templates = [
            "请梳理这些论文在算法演进方面的脉络",
            "对比各论文在不同数据集上的性能表现",
            "分析这些方案各自的优缺点和适用场景",
            "基于这些论文，挖掘潜在的Research Gap",
        ]
        for idx, template in enumerate(templates):
            with col1 if idx % 2 == 0 else col2:
                if st.button(template, key=f"tpl_{idx}", use_container_width=True):
                    st.session_state["pending_question"] = template
                    st.rerun()

    # === 用户输入 ===
    user_input = st.chat_input("输入你的科研问题...")

    # 处理模板点击
    if "pending_question" in st.session_state:
        user_input = st.session_state.pop("pending_question")

    if user_input:
        # 添加用户消息
        st.session_state["chat_messages"].append({
            "role": "user",
            "content": user_input,
        })
        save_chat_message(
            st.session_state["chat_session_id"], "user", user_input
        )

        # 使用 chat_service 构建完整消息列表
        messages = build_chat_messages(
            paper_ids=context_paper_ids,
            query=user_input,
            chat_history=st.session_state["chat_messages"][:-1],
        )

        # 流式生成回复
        with st.chat_message("assistant"):
            response_placeholder = st.empty()
            full_response = ""

            try:
                for chunk in chat_completion_stream(messages, flow="chat"):
                    full_response += chunk
                    response_placeholder.markdown(full_response + "▌")
                response_placeholder.markdown(full_response)
            except Exception as e:
                full_response = f"⚠️ 回复生成失败: {e}\n\n请检查 LLM API 配置（.env 文件中设置 LLM_API_KEY 等）"
                response_placeholder.error(full_response)

        # 保存助手回复
        st.session_state["chat_messages"].append({
            "role": "assistant",
            "content": full_response,
        })
        save_chat_message(
            st.session_state["chat_session_id"], "assistant", full_response
        )
        st.rerun()
