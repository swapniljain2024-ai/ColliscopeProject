"""ColliScope dashboard.   streamlit run dashboard/app.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import streamlit as st  # noqa: E402

from dashboard.components import theme  # noqa: E402
from dashboard.components import theme  # noqa: E402
from dashboard.views import benchmark_comparison, lab, overview  # noqa: E402

# 3 Primary Pages: Overview, Interactive Symbol Table Lab, and Benchmark & Comparison
PAGES = {
    "Overview": overview.render,
    "Interactive Symbol Table Lab": lab.render,
    "Benchmark & Comparison": benchmark_comparison.render,
}

PAGE_ICONS = {
    "Overview": "📊",
    "Interactive Symbol Table Lab": "🔬",
    "Benchmark & Comparison": "⚖️",
}

st.set_page_config(page_title="ColliScope", page_icon="🔬", layout="wide")
theme.apply()

if "hide_sidebar" not in st.session_state:
    st.session_state.hide_sidebar = False

with st.sidebar:
    sb_col1, sb_col2 = st.columns([4, 1.2])
    with sb_col1:
        st.markdown("""
<div class="cs-sidebar-brand" style="border-bottom: none; margin-bottom: 0; padding-bottom: 0;">
  <div class="cs-brand-title">
    ColliScope <span class="cs-brand-badge">Academic</span>
  </div>
  <div class="cs-brand-subtitle">
    Compiler Symbol Table Evaluation
  </div>
</div>
""", unsafe_allow_html=True)
    with sb_col2:
        if st.button("✕", help="Close navigation bar (Full screen)", key="btn_close_sidebar"):
            st.session_state.hide_sidebar = True
            st.rerun()

    st.markdown('<div style="border-bottom: 1px solid #1e293b; margin: 4px 0 10px 0;"></div>', unsafe_allow_html=True)

    page = st.radio(
        "Page",
        list(PAGES),
        key="page",
        format_func=lambda p: "%s  %s" % (PAGE_ICONS.get(p, "•"), p),
        label_visibility="collapsed",
    )

    st.markdown("""
<div class="cs-sidebar-footer">
  <strong>ColliScope v1.0</strong><br>
  C++14 Native Engine &bull; Python Reference<br>
  Interactive Lab &bull; Benchmarks
</div>
""", unsafe_allow_html=True)

    if st.button("◀ Hide Navigation Bar", key="btn_hide_nav_bottom", use_container_width=True,
                 help="Close the navigation bar for full-screen view"):
        st.session_state.hide_sidebar = True
        st.rerun()

if st.session_state.hide_sidebar:
    st.markdown("""
<style>
[data-testid="stSidebar"] {
    display: none !important;
}
[data-testid="collapsedControl"] {
    display: none !important;
}
</style>
""", unsafe_allow_html=True)

    top_c1, top_c2, _ = st.columns([2.2, 4.5, 3.3])
    with top_c1:
        if st.button("☰ Open Navigation Bar", key="btn_open_sidebar", type="primary"):
            st.session_state.hide_sidebar = False
            st.rerun()
    with top_c2:
        st.markdown(
            f'<div style="padding-top:7px; color:#64748b; font-size:0.9rem;">'
            f'Current View: <strong style="color:#0f172a;">{page}</strong> '
            f'<span style="background:#e0f2fe; color:#0369a1; padding:2px 8px; border-radius:4px; font-size:0.75rem; font-weight:600; margin-left:6px;">Full Screen</span>'
            f'</div>',
            unsafe_allow_html=True
        )

PAGES[page]()
