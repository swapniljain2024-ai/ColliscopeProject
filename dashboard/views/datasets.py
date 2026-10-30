"""Dataset Explorer: every number on this page is computed from the trace or read from its metadata file."""
from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data_loader
from dashboard.components.charts import LAYOUT
from dashboard.components.theme import badge
from dashboard.symbol_table_engine import trace_profile


@st.cache_data(show_spinner=False)
def _profile(name, sha):
    return trace_profile(data_loader.load_ops(name))


def render():
    st.header("Dataset Explorer")
    ds = data_loader.datasets()
    if not ds:
        st.error("No datasets found. Run `python -m workloads.generators.build_all`.")
        return
    name = st.selectbox("Dataset", list(ds), format_func=lambda n: "%s  (%s)" % (n, ds[n]["kind"]), key="ds_name")
    m = ds[name]
    prof = _profile(name, m["sha256"])
    real = m["kind"] == "real"
    stored = m["profile"]
    consistent = prof["operations"] == stored["operations"] and prof["counts"] == stored["counts"]
    st.markdown(badge("REAL-SOURCE" if real else "SYNTHETIC", "ok" if real else "info") +
                badge("trace " + m["validation"]["status"], "ok" if m["validation"]["status"] == "valid" else "bad") +
                badge("metadata matches trace" if consistent else "metadata DIFFERS from trace", "ok" if consistent else "bad") +
                m["description"], unsafe_allow_html=True)

    c = st.columns(5)
    c[0].metric("Operations", "{:,}".format(prof["operations"]))
    c[1].metric("Distinct identifiers", "{:,}".format(prof["distinct_identifiers"]))
    c[2].metric("Scopes opened", "{:,}".format(prof["scopes_opened"]))
    c[3].metric("Maximum depth", prof["max_depth"])
    c[4].metric("Peak live symbols", "{:,}".format(prof["peak_live_symbols"]))

    left, right = st.columns(2)
    with left:
        st.subheader("Origin")
        rows = [("Classification", "real-source-derived" if real else "synthetic"), ("Trace file", m["trace_path"]),
                ("SHA-256", m["sha256"]), ("Size", "{:,} bytes".format(m["bytes"])), ("Generated (UTC)", m["generated_utc"])]
        if real:
            p = m["provenance"]
            rows += [("Repository", p["repository"]), ("Version", p["version"]), ("Commit", p.get("commit") or "not resolved"),
                     ("Licence", p["license"]), ("Translation units", ", ".join(p["translation_units"])),
                     ("Parser", p["parser"]), ("Extractor", p["extractor"]),
                     ("Preprocessing", p["preprocessing"]["command"]), ("Preprocessor", p["preprocessing"]["preprocessor"]),
                     ("Transformations", "; ".join(m.get("transformations", [])))]
        else:
            rows += [("Generator", m["generator"]), ("Seed", str(m["seed"])),
                     ("Configuration", json.dumps(m["config"])), ("Requested mix", json.dumps(m["requested_mix"]))]
        st.dataframe(pd.DataFrame(rows, columns=["field", "value"]), hide_index=True, width="stretch")
        if real:
            p = m["provenance"]
            st.markdown("**Extracted from the AST**")
            st.dataframe(pd.DataFrame(sorted(p["extraction_counts"].items()), columns=["item", "count"]),
                         hide_index=True, width="stretch")
            with st.expander("Source files and checksums"):
                st.dataframe(pd.DataFrame(sorted(p["source_files"].items()), columns=["file", "sha256"]), hide_index=True)
            with st.expander("Preprocessing notes, supported and unsupported syntax"):
                st.markdown("\n".join("- " + s for s in p["preprocessing"]["notes"]))
                st.markdown("**Supported**\n" + "\n".join("- " + s for s in p["supported"]))
                st.markdown("**Not extracted**\n" + "\n".join("- " + s for s in p["unsupported"]))
        st.subheader("Provenance limitations")
        st.markdown("\n".join("- " + s for s in m["limitations"]))

    with right:
        st.subheader("Operation mix (measured)")
        kinds = ["DECLARE", "LOOKUP", "ENTER_SCOPE", "EXIT_SCOPE"]
        fig = go.Figure(go.Bar(x=kinds, y=[prof["counts"][k] for k in kinds],
                               text=["%.1f%%" % (100 * prof["proportions"][k]) for k in kinds],
                               marker_color=["#16a34a", "#0284c7", "#9333ea", "#d97706"]))
        fig.update_layout(title="Operations by type (count)", yaxis_title="operations", **LAYOUT)
        st.plotly_chart(fig, width="stretch")
        non_scope = prof["counts"]["DECLARE"] + prof["counts"]["LOOKUP"]
        if not real and non_scope:
            st.caption("Requested lookup share among non-scope operations: %.0f%%. Measured: %.1f%%."
                       % (100 * m["requested_mix"]["lookup_ratio_among_non_scope_ops"],
                          100 * prof["counts"]["LOOKUP"] / non_scope))
        st.subheader("Identifier frequency")
        top = prof["top_identifiers"]
        fig = go.Figure(go.Bar(x=[t[0] for t in top], y=[t[1] for t in top], marker_color="#0284c7"))
        fig.update_layout(title="25 most used identifiers (DECLARE + LOOKUP operations)", yaxis_title="operations", **LAYOUT)
        st.plotly_chart(fig, width="stretch")
        st.subheader("Same-name identifiers")
        st.dataframe(pd.DataFrame([
            ("Declarations that shadow a visible outer declaration", prof["shadowing_declarations"]),
            ("Identifiers declared in more than one scope", prof["names_declared_in_multiple_scopes"]),
            ("Largest number of scopes declaring one identifier", prof["max_scopes_for_one_name"])],
            columns=["statistic", "value"]), hide_index=True, width="stretch")

    st.subheader("Trace preview")
    lines = data_loader.trace_text(name).split("\n")
    start = st.number_input("First line", 1, max(1, len(lines) - 1), 1, key="ds_start")
    st.code("\n".join("%6d  %s" % (i + 1, lines[i]) for i in range(start - 1, min(len(lines), start + 39))), language="text")
