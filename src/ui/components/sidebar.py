"""侧边栏导航组件"""
import streamlit as st


def render_sidebar():
    """渲染侧边栏导航菜单"""
    with st.sidebar:
        st.title("📚 AI文献对比Agent")
        st.caption("专注本地AI论文精读与分析")
        st.divider()

        nav_options = {
            "📂 文献库管理": "library",
            "🔍 结构化抽取": "extraction",
            "📊 多篇对比": "comparison",
            "💬 Agent对话": "chat",
        }

        selected = st.radio(
            "功能导航",
            options=list(nav_options.keys()),
            label_visibility="collapsed",
        )

        st.divider()
        st.caption("💡 提示：先上传论文到文献库，再执行抽取和对比")

        return nav_options[selected]
