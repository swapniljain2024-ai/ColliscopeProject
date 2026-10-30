"""Methodology and About: the project documents, rendered from docs/."""
from __future__ import annotations

import os

import streamlit as st

from dashboard.data_loader import ROOT

DOCS = [("Benchmark methodology", "BENCHMARK_METHODOLOGY.md"), ("Algorithms", "ALGORITHMS.md"),
        ("Data provenance", "DATA_PROVENANCE.md"), ("Architecture", "ARCHITECTURE.md"),
        ("Code review guide", "CODE_REVIEW_GUIDE.md"), ("Final verification report", "FINAL_VERIFICATION_REPORT.md"),
        ("Faculty demonstration guide", "FACULTY_DEMO_GUIDE.md")]


def render():
    st.header("Methodology and About")
    st.markdown(
        "**ColliScope** is an academic project on the collision-resolution step of a compiler's symbol table. "
        "It has two engines that implement the same five tables - C++ for measurement, Python for step-by-step "
        "explanation - and it keeps two experiments apart: table architecture (A) and hash function (B).")
    st.markdown(
        "**Reproduce everything**\n"
        "```\n"
        "pip install -r requirements.txt\n"
        "./build.sh                                   # C++14, g++\n"
        "python -m workloads.generators.build_all     # traces + metadata\n"
        "python tools/run_all_tests.py                # C++ and Python tests\n"
        "python benchmarks/run_benchmarks.py          # all experiments\n"
        "streamlit run dashboard/app.py\n"
        "```")
    tabs = st.tabs([t for t, _ in DOCS])
    for tab, (_, fn) in zip(tabs, DOCS):
        with tab:
            path = os.path.join(ROOT, "docs", fn)
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    st.markdown(f.read())
            else:
                st.warning("docs/%s has not been written yet." % fn)
