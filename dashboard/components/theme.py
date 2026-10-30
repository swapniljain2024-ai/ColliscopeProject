"""Shared look: CSS for the table visualisations, sidebar navigation and UI styling."""
import streamlit as st

CSS = """
<style>
:root {
    --cs-bg: #f8fafc;
    --cs-panel: #ffffff;
    --cs-panel-alt: #f1f5f9;
    --cs-line: #e2e8f0;
    --cs-line-strong: #cbd5e1;
    --cs-text: #0f172a;
    --cs-text-secondary: #334155;
    --cs-dim: #64748b;
    --cs-blue: #0284c7;
    --cs-blue-light: #f0f9ff;
    --cs-blue-border: #bae6fd;
    --cs-green: #16a34a;
    --cs-green-light: #f0fdf4;
    --cs-green-border: #bbf7d0;
    --cs-amber: #d97706;
    --cs-amber-light: #fffbeb;
    --cs-amber-border: #fde68a;
    --cs-red: #dc2626;
    --cs-red-light: #fef2f2;
    --cs-red-border: #fecaca;
    --cs-violet: #9333ea;
    --cs-violet-light: #faf5ff;
    --cs-violet-border: #e9d5ff;
    --cs-sidebar-bg: #0f172a;
    --cs-sidebar-text: #f8fafc;
    --cs-sidebar-dim: #94a3b8;
    --cs-sidebar-active: #1e293b;
    --cs-sidebar-accent: #38bdf8;
}

/* Page container layout */
.block-container {
    padding-top: 1.8rem;
    padding-bottom: 3rem;
    max-width: 1540px;
}

/* Typography */
.cs-mono, .cs-slot, .cs-chip, .cs-idx, .cs-code {
    font-family: "JetBrains Mono", "SF Mono", "Fira Code", Consolas, Menlo, monospace;
}

/* Main content headers */
h1, h2, h3, h4, h5, h6 {
    color: var(--cs-text) !important;
    font-weight: 700 !important;
    letter-spacing: -0.015em !important;
}

/* Sidebar styling */
[data-testid="stSidebar"] {
    background-color: var(--cs-sidebar-bg) !important;
    border-right: 1px solid #1e293b !important;
}

/* Make Streamlit native collapse button visible on dark sidebar */
[data-testid="stSidebarCollapseButton"] button {
    color: #f8fafc !important;
    background-color: #1e293b !important;
    border: 1px solid #334155 !important;
    border-radius: 6px !important;
    padding: 3px 8px !important;
    transition: all 0.2s ease-in-out !important;
}
[data-testid="stSidebarCollapseButton"] button:hover {
    background-color: #38bdf8 !important;
    color: #0f172a !important;
    border-color: #38bdf8 !important;
}
[data-testid="stSidebarCollapseButton"] svg {
    fill: #f8fafc !important;
    stroke: #f8fafc !important;
}
[data-testid="stSidebarCollapseButton"] button:hover svg {
    fill: #0f172a !important;
    stroke: #0f172a !important;
}

/* Make Streamlit native expand button prominent when collapsed */
[data-testid="collapsedControl"] {
    display: block !important;
    visibility: visible !important;
    z-index: 1000 !important;
}
[data-testid="collapsedControl"] button {
    background-color: #0284c7 !important;
    color: #ffffff !important;
    border: 1px solid #0284c7 !important;
    border-radius: 6px !important;
    padding: 6px 12px !important;
    box-shadow: 0 2px 8px rgba(2, 132, 199, 0.4) !important;
    transition: all 0.2s ease-in-out !important;
}
[data-testid="collapsedControl"] button:hover {
    background-color: #0369a1 !important;
    transform: scale(1.05);
}
[data-testid="collapsedControl"] svg {
    fill: #ffffff !important;
    stroke: #ffffff !important;
}

[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] span {
    color: var(--cs-sidebar-text);
}

[data-testid="stSidebar"] hr {
    border-color: #1e293b !important;
    margin: 14px 0 !important;
}

/* Sidebar brand block */
.cs-sidebar-brand {
    padding: 6px 0 14px 0;
    margin-bottom: 6px;
    border-bottom: 1px solid #1e293b;
}
.cs-sidebar-brand .cs-brand-title {
    font-size: 1.35rem;
    font-weight: 800;
    color: #ffffff;
    letter-spacing: -0.02em;
    display: flex;
    align-items: center;
    gap: 8px;
}
.cs-sidebar-brand .cs-brand-subtitle {
    font-size: 0.76rem;
    color: #94a3b8;
    font-weight: 500;
    margin-top: 2px;
    line-height: 1.3;
}
.cs-sidebar-brand .cs-brand-badge {
    display: inline-block;
    background: #0284c7;
    color: #ffffff;
    font-size: 0.65rem;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 4px;
    letter-spacing: 0.05em;
    text-transform: uppercase;
}

/* Grouped navigation styling in Sidebar Radio */
[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] {
    display: flex;
    flex-direction: column;
    gap: 3px;
}

[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] > label {
    margin: 0 !important;
    padding: 7px 12px !important;
    border-radius: 6px !important;
    background: transparent;
    transition: all 0.15s ease-in-out;
    cursor: pointer;
    display: flex !important;
    align-items: center !important;
    width: 100% !important;
}

[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] > label:hover {
    background: #1e293b !important;
}

/* Hide default circle radio input in sidebar for sleek nav pills */
[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] > label > div:first-child {
    display: none !important;
}

[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] > label div[data-testid="stMarkdownContainer"] p {
    font-size: 0.85rem !important;
    font-weight: 500 !important;
    color: #cbd5e1 !important;
    margin: 0 !important;
    line-height: 1.4 !important;
}

[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] > label:hover div[data-testid="stMarkdownContainer"] p {
    color: #ffffff !important;
}

/* Active navigation item */
[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) {
    background: #1e293b !important;
    border-left: 3.5px solid #38bdf8 !important;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3) !important;
}

[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) div[data-testid="stMarkdownContainer"] p {
    color: #38bdf8 !important;
    font-weight: 700 !important;
}

/* Navigation styling in Sidebar */
[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] > label {
    margin-bottom: 4px !important;
}

/* Sidebar footer info */
.cs-sidebar-footer {
    padding-top: 14px;
    border-top: 1px solid #1e293b;
    margin-top: 14px;
    font-size: 0.72rem;
    color: #94a3b8;
    line-height: 1.45;
}

/* Metric Cards */
div[data-testid="stMetric"] {
    background-color: var(--cs-panel);
    border: 1px solid var(--cs-line);
    border-radius: 8px;
    padding: 12px 16px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
}
div[data-testid="stMetric"] label[data-testid="stMetricLabel"] p {
    color: var(--cs-dim) !important;
    font-size: 0.78rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.04em !important;
    text-transform: uppercase !important;
}
div[data-testid="stMetric"] div[data-testid="stMetricValue"] {
    color: var(--cs-text) !important;
    font-weight: 700 !important;
    font-size: 1.55rem !important;
}
div[data-testid="stMetric"] div[data-testid="stMetricDelta"] {
    font-size: 0.78rem !important;
    font-weight: 500 !important;
}

/* Table Visualizer & Surfaces */
.cs-wrap {
    background: var(--cs-panel);
    border: 1px solid var(--cs-line);
    border-radius: 8px;
    padding: 14px 16px;
    overflow-x: auto;
    margin-bottom: 14px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
}
.cs-title {
    color: var(--cs-dim);
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: .08em;
    text-transform: uppercase;
    margin: 2px 0 8px;
}
.cs-row {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 4px 0;
    flex-wrap: nowrap;
}
.cs-idx {
    color: var(--cs-dim);
    font-size: 0.74rem;
    font-weight: 600;
    min-width: 36px;
    text-align: right;
}
.cs-grid {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
}
.cs-slot {
    border: 1px solid var(--cs-line-strong);
    border-radius: 6px;
    min-width: 76px;
    min-height: 42px;
    padding: 4px 6px;
    font-size: 0.80rem;
    color: var(--cs-text);
    background: var(--cs-panel);
    position: relative;
    transition: all 0.15s ease;
}
.cs-slot .n {
    display: block;
    font-weight: 600;
    white-space: nowrap;
    color: var(--cs-text);
}
.cs-slot .m {
    display: block;
    color: var(--cs-dim);
    font-size: 0.68rem;
    font-weight: 500;
    white-space: nowrap;
}
.cs-slot.empty {
    color: #94a3b8;
    background: var(--cs-bg);
    border-style: dashed;
    border-color: var(--cs-line-strong);
}
.cs-chip {
    border: 1px solid var(--cs-line);
    border-radius: 12px;
    padding: 2px 8px;
    font-size: 0.76rem;
    background: var(--cs-panel-alt);
    color: var(--cs-text);
    white-space: nowrap;
}
.cs-arrow {
    color: var(--cs-dim);
    font-size: 0.75rem;
}
.cs-bucket {
    border: 1px solid var(--cs-line-strong);
    border-radius: 8px;
    padding: 5px;
    display: flex;
    gap: 5px;
    background: var(--cs-panel-alt);
}

/* Clear, high-contrast algorithm states */
.cand {
    border: 2px solid var(--cs-blue) !important;
    background: var(--cs-blue-light) !important;
    box-shadow: 0 0 0 1px var(--cs-blue) inset !important;
}
.hood {
    background: #e0f2fe !important;
    border-color: #38bdf8 !important;
}
.probe {
    border: 2px solid var(--cs-amber) !important;
    background: var(--cs-amber-light) !important;
}
.hit {
    border: 2px solid var(--cs-green) !important;
    background: var(--cs-green-light) !important;
    box-shadow: 0 0 0 1px var(--cs-green) inset !important;
    font-weight: 700 !important;
}
.placed {
    background: #dcfce7 !important;
    border: 2px solid var(--cs-green) !important;
    color: #14532d !important;
    font-weight: 700 !important;
}
.moved {
    background: #fef3c7 !important;
    border: 2px solid var(--cs-amber) !important;
    color: #78350f !important;
    font-weight: 700 !important;
}
.vacated {
    border: 2px dashed var(--cs-amber) !important;
    background: var(--cs-amber-light) !important;
    color: #92400e !important;
}
.collide {
    border: 2px solid var(--cs-red) !important;
    background: var(--cs-red-light) !important;
    box-shadow: 0 0 0 1px var(--cs-red) inset !important;
}
.bfs {
    border: 2px solid var(--cs-violet) !important;
    background: var(--cs-violet-light) !important;
}
.path {
    background: #f3e8ff !important;
    border: 2px solid var(--cs-violet) !important;
    color: #581c87 !important;
    font-weight: 700 !important;
}

/* Legend */
.cs-legend {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 0.74rem;
    color: var(--cs-dim);
    margin-top: 8px;
    padding-top: 8px;
    border-top: 1px solid var(--cs-line);
}
.cs-legend span.k {
    display: inline-block;
    width: 12px;
    height: 12px;
    border-radius: 3px;
    border: 1.5px solid var(--cs-line-strong);
    vertical-align: -2px;
    margin-right: 5px;
}

/* Code viewer */
.cs-code {
    background: #f8fafc;
    border: 1px solid var(--cs-line-strong);
    border-radius: 8px;
    padding: 10px 0;
    font-size: 0.80rem;
    max-height: 340px;
    overflow: auto;
    color: var(--cs-text);
}
.cs-code div {
    padding: 0 12px;
    white-space: pre;
    color: var(--cs-text);
}
.cs-code div.cur {
    background: #e0f2fe;
    border-left: 3.5px solid var(--cs-blue);
    padding-left: 8.5px;
    color: #0369a1;
    font-weight: 600;
}
.cs-code span.ln {
    color: var(--cs-dim);
    display: inline-block;
    width: 2.5em;
    text-align: right;
    margin-right: 12px;
}

/* Input Controls, Selectboxes & Dropdowns - Clean Light Theme */
div[data-baseweb="select"] > div {
    background-color: #ffffff !important;
    border: 1px solid var(--cs-line-strong) !important;
    border-radius: 6px !important;
    color: var(--cs-text) !important;
    min-height: 38px !important;
}

div[data-baseweb="select"] > div:hover {
    border-color: #94a3b8 !important;
}

div[data-baseweb="select"] > div:focus-within {
    border-color: var(--cs-blue) !important;
    box-shadow: 0 0 0 1px var(--cs-blue) !important;
}

div[data-baseweb="select"] * {
    color: var(--cs-text) !important;
}

div[data-baseweb="select"] svg {
    fill: #475569 !important;
}

/* Dropdown popover menu list */
div[data-baseweb="popover"],
div[data-baseweb="menu"],
ul[data-testid="stSelectboxVirtualDropdown"],
ul[role="listbox"] {
    background-color: #ffffff !important;
    border: 1px solid var(--cs-line-strong) !important;
    border-radius: 6px !important;
    box-shadow: 0 4px 14px rgba(15, 23, 42, 0.1) !important;
}

li[role="option"] {
    color: var(--cs-text) !important;
    background-color: #ffffff !important;
    font-size: 0.88rem !important;
    padding: 8px 12px !important;
}

li[role="option"]:hover,
li[role="option"][aria-selected="true"] {
    background-color: #f1f5f9 !important;
    color: var(--cs-blue) !important;
}

/* Number Inputs, Text Inputs, Textarea */
div[data-baseweb="input"],
div[data-baseweb="base-input"],
div[data-baseweb="textarea"] {
    background-color: #ffffff !important;
    border: 1px solid var(--cs-line-strong) !important;
    border-radius: 6px !important;
    color: var(--cs-text) !important;
}

div[data-baseweb="input"]:focus-within,
div[data-baseweb="base-input"]:focus-within,
div[data-baseweb="textarea"]:focus-within {
    border-color: var(--cs-blue) !important;
    box-shadow: 0 0 0 1px var(--cs-blue) !important;
}

div[data-baseweb="input"] input,
div[data-baseweb="base-input"] input,
div[data-baseweb="base-input"] textarea,
textarea {
    background-color: #ffffff !important;
    color: var(--cs-text) !important;
    font-size: 0.88rem !important;
}

div[data-baseweb="input"] button {
    background-color: #f8fafc !important;
    color: var(--cs-text-secondary) !important;
    border-left: 1px solid var(--cs-line) !important;
}

div[data-baseweb="input"] button:hover {
    background-color: #e2e8f0 !important;
    color: var(--cs-text) !important;
}

/* Multiselect Tags */
div[data-baseweb="tag"] {
    background-color: var(--cs-blue-light) !important;
    border: 1px solid var(--cs-blue-border) !important;
    border-radius: 4px !important;
}

div[data-baseweb="tag"] span,
div[data-baseweb="tag"] div {
    color: #0369a1 !important;
    font-weight: 500 !important;
}

div[data-baseweb="tag"] svg {
    fill: #0369a1 !important;
}

/* Expanders */
div[data-testid="stExpander"] {
    background-color: #ffffff !important;
    border: 1px solid var(--cs-line) !important;
    border-radius: 8px !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03) !important;
}

div[data-testid="stExpander"] details {
    background-color: #ffffff !important;
    border-radius: 8px !important;
}

div[data-testid="stExpander"] summary {
    background-color: #ffffff !important;
    color: var(--cs-text) !important;
    font-weight: 600 !important;
    border-radius: 8px !important;
}

div[data-testid="stExpander"] summary:hover {
    color: var(--cs-blue) !important;
}

div[data-testid="stExpander"] summary svg {
    fill: #475569 !important;
}

/* Buttons */
div[data-testid="stButton"] button,
div[data-testid="stDownloadButton"] button {
    background-color: #ffffff !important;
    color: var(--cs-text) !important;
    border: 1px solid var(--cs-line-strong) !important;
    border-radius: 6px !important;
    font-weight: 500 !important;
    transition: all 0.15s ease;
}

div[data-testid="stButton"] button:hover,
div[data-testid="stDownloadButton"] button:hover {
    border-color: var(--cs-blue) !important;
    color: var(--cs-blue) !important;
    background-color: var(--cs-blue-light) !important;
}

div[data-testid="stButton"] button[kind="primary"] {
    background-color: var(--cs-blue) !important;
    color: #ffffff !important;
    border: 1px solid var(--cs-blue) !important;
}

div[data-testid="stButton"] button[kind="primary"]:hover {
    background-color: #0369a1 !important;
    border-color: #0369a1 !important;
}

/* Streamlit code blocks */
div[data-testid="stCode"] {
    background-color: #f8fafc !important;
    border: 1px solid var(--cs-line) !important;
    border-radius: 8px !important;
}
div[data-testid="stCode"] code {
    color: var(--cs-text) !important;
}


/* Lexical Scope Tree */
.cs-tree {
    font-size: 0.82rem;
    line-height: 1.6;
    background: var(--cs-panel);
    border: 1px solid var(--cs-line);
    border-radius: 8px;
    padding: 12px;
    box-shadow: 0 1px 2px rgba(15,23,42,0.04);
}
.cs-tree ul {
    list-style: none;
    margin: 0 0 0 14px;
    padding-left: 12px;
    border-left: 1.5px solid var(--cs-line-strong);
}
.cs-tree .sc {
    font-weight: 700;
    color: var(--cs-text);
}
.cs-tree .closed {
    color: var(--cs-dim);
}
.cs-tree .active {
    color: var(--cs-blue);
    font-weight: 700;
}
.cs-tree .sym {
    color: var(--cs-text);
    font-weight: 500;
}
.cs-tree .shadowed {
    color: #b45309;
    text-decoration: line-through;
    font-weight: 600;
    background: #fef3c7;
    padding: 0 4px;
    border-radius: 3px;
}
.cs-tree .gone {
    color: #94a3b8;
    text-decoration: line-through;
}

/* Status Badges */
.cs-badge {
    display: inline-flex;
    align-items: center;
    border-radius: 9999px;
    padding: 2px 10px;
    font-size: 0.74rem;
    font-weight: 600;
    border: 1px solid transparent;
    margin-right: 6px;
    letter-spacing: 0.02em;
}
.cs-badge.ok {
    color: #15803d;
    border-color: #bbf7d0;
    background: #f0fdf4;
}
.cs-badge.warn {
    color: #b45309;
    border-color: #fde68a;
    background: #fffbeb;
}
.cs-badge.bad {
    color: #b91c1c;
    border-color: #fecaca;
    background: #fef2f2;
}
.cs-badge.info {
    color: #0369a1;
    border-color: #bae6fd;
    background: #f0f9ff;
}

.cs-ev {
    font-size: 0.82rem;
    margin: 3px 0;
    color: var(--cs-text);
}
.cs-ev code {
    font-size: 0.78rem;
    background: var(--cs-panel-alt);
    padding: 1px 5px;
    border-radius: 4px;
    border: 1px solid var(--cs-line);
}

/* Hero Section */
.cs-hero {
    background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
    border: 1px solid var(--cs-line);
    border-radius: 10px;
    padding: 20px 24px;
    margin-bottom: 20px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
}
.cs-hero h1 {
    margin-bottom: 4px;
    font-size: 2.1rem;
    font-weight: 800;
    color: var(--cs-text);
}
.cs-hero p.tag {
    color: var(--cs-blue);
    font-size: 1.05rem;
    font-weight: 600;
    margin-top: 0;
    margin-bottom: 6px;
}
.cs-hero p.sub {
    color: var(--cs-dim);
    font-size: 0.85rem;
    margin: 0;
}
</style>
"""


def apply():
    st.markdown(CSS, unsafe_allow_html=True)


def badge(text, kind="info"):
    return '<span class="cs-badge %s">%s</span>' % (kind, text)


def note(text):
    st.caption(text)


LEGEND = """<div class="cs-legend">
<span><span class="k cand"></span>candidate</span>
<span><span class="k probe"></span>examined</span>
<span><span class="k hit"></span>found</span>
<span><span class="k placed"></span>stored</span>
<span><span class="k moved"></span>relocated</span>
<span><span class="k vacated"></span>vacated</span>
<span><span class="k collide"></span>collision</span>
<span><span class="k bfs"></span>frontier</span>
<span><span class="k path"></span>BFS path</span>
</div>"""
