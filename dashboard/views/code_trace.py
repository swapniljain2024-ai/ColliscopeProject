"""Code & Metric Trace: every metric and algorithm mapped to the code that implements it."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import metric_catalog as mc
from dashboard.components.theme import badge

FLOW = """
digraph G {
  bgcolor="transparent"; rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#ffffff", color="#cbd5e1",
  fontcolor="#0f172a", fontname="Helvetica", fontsize=9.5, penwidth=1.4]; edge [color="#64748b", fontcolor="#475569", fontsize=8.5, penwidth=1.2];
  gen [label="workloads/generators\\nsynthetic.py, c_extract.py\\nbuild_all.py", fillcolor="#f1f5f9"];
  tr [label="workloads/traces/*.trace\\nworkloads/metadata/*.json", fillcolor="#f8fafc"];
  cpp [label="src/ (C++ tables)\\nbenchmarks/bench_main.cpp", fillcolor="#e0f2fe", color="#0284c7", fontcolor="#0369a1"];
  run [label="benchmarks/run_benchmarks.py\\naggregate.py", fillcolor="#f8fafc"];
  res [label="results/raw/<run>/*.json\\nresults/summaries/<run>.csv", fillcolor="#f1f5f9"];
  py [label="dashboard/symbol_table_engine.py\\n(Python tables + events)", fillcolor="#e0f2fe", color="#0284c7", fontcolor="#0369a1"];
  ui [label="dashboard/views/*", fillcolor="#f8fafc"];
  gen -> tr; tr -> cpp; cpp -> run [label="JSON"]; run -> res; res -> ui [label="data_loader.py"];
  tr -> py; py -> ui [label="steps, events"]; cpp -> ui [label="native check", style=dashed];
}
"""


def _ref(path, needle):
    line = mc.resolve(path, needle)
    return line, ("%s:%d" % (path, line) if line else "%s (NOT FOUND: %s)" % (path, needle))


def render():
    st.header("Code & Metric Trace")
    st.caption("Line numbers are looked up in the source files each time this page loads.")

    st.subheader("Architecture and data flow")
    st.graphviz_chart(FLOW, width="stretch")
    st.markdown(
        "1. A **generator** or the **C extractor** writes a trace (one operation per line) and a metadata file.\n"
        "2. The **native benchmark** replays a trace on one C++ table and prints one JSON document: settings, "
        "counters, correctness and every per-repetition timing.\n"
        "3. **run_benchmarks.py** stores that JSON unchanged under `results/raw/` and writes one CSV row of medians "
        "and spread per configuration.\n"
        "4. The **dashboard** reads those files. The interactive pages run the **Python engine**, which implements "
        "the same tables and records events; a test and the lab's *Compare with native C++* button check that both "
        "engines produce the same layout, counters and results.")

    st.subheader("Algorithms")
    for a in mc.ALGORITHMS:
        with st.expander(a["name"]):
            st.markdown("**Structure.** %s\n\n**Lookup.** %s\n\n**Insertion.** %s\n\n**Failure policy.** %s"
                        % (a["structure"], a["lookup"], a["insert"], a["failure"]))
            for lang, (path, needle) in (("C++", a["cpp"]), ("Python", a["py"])):
                line, text = _ref(path, needle)
                st.markdown(badge(lang, "info") + "`%s`" % text, unsafe_allow_html=True)
                if line:
                    st.code(mc.snippet(path, line, after=22), language="cpp" if lang == "C++" else "python")

    st.subheader("Metrics")
    names = [m["metric"] for m in mc.METRICS]
    pick = st.selectbox("Metric", names, key="ct_metric")
    m = mc.METRICS[names.index(pick)]
    st.dataframe(pd.DataFrame([("Definition", m["definition"]), ("Unit", m["unit"]), ("Formula", m["formula"]),
                               ("Instrumentation", m["instrumentation"]), ("Aggregation", m["aggregation"]),
                               ("Known limitations", m["limitations"])], columns=["", pick]),
                 hide_index=True, width="stretch")
    for path, needle in m["source"]:
        line, text = _ref(path, needle)
        st.markdown(badge("source", "ok" if line else "bad") + "`%s`" % text, unsafe_allow_html=True)
        if line:
            st.code(mc.snippet(path, line), language="python" if path.endswith(".py") else "cpp")

    st.subheader("All metrics at a glance")
    st.dataframe(pd.DataFrame([{"Metric": x["metric"], "Unit": x["unit"], "Formula": x["formula"],
                                "Aggregation": x["aggregation"],
                                "Source": "; ".join(_ref(p, n)[1] for p, n in x["source"])} for x in mc.METRICS]),
                 hide_index=True, width="stretch")
