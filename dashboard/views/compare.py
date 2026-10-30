"""Algorithm Comparison (Experiment A): same workload, same slot budget, same hash."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import data_loader, metric_catalog
from dashboard.components import charts
from dashboard.components.theme import badge
from dashboard.symbol_table_engine import ALGORITHMS, ReferenceModel, default_config, run_trace

LIVE_LIMIT = 60000


@st.cache_data(show_spinner=False)
def _live(name, sha, algos, load, hash_mode, grow):
    ops = data_loader.load_ops(name)
    ref = ReferenceModel()
    for op in ops:
        if op["kind"] == "ENTER_SCOPE":
            ref.enter()
        elif op["kind"] == "EXIT_SCOPE":
            ref.exit()
        elif op["kind"] == "DECLARE":
            ref.declare(op["name"])
    slots = max(16, int(ref.peak_live / load) + 1)
    rows = []
    for a in algos:
        r = run_trace(ops, default_config(algo=a, slots=slots, hash=hash_mode), grow=grow, record=False)
        c = r["counters"]
        rows.append({"algo": a, "requested_slots": slots, "final_slots": r["final_slots"], "peak_live": r["peak_live"],
                     "peak_load_factor": r["peak_live"] / r["final_slots"], "collisions": c["collisions"],
                     "relocations": c["kicks"], "probes_per_find": c["probes"] / c["finds"] if c["finds"] else 0,
                     "bfs_found": c["bfs_found"], "fallbacks": c["fallbacks"], "stash_peak": c["stash_peak"],
                     "rebuilds": r["rebuilds"], "failed_declarations": r["stats"]["declare_fail"],
                     "lookup_mismatches": r["stats"]["lookup_mismatches"],
                     "correct": r["stats"]["lookup_mismatches"] == 0 and r["stats"]["declare_fail"] == 0})
    return pd.DataFrame(rows)


def render():
    st.header("Algorithm Comparison")
    st.caption("Experiment A. All tables receive the same trace, the same number of main slots and the same hash "
               "function; only the collision-resolution design differs.")

    st.subheader("Structural differences")
    st.dataframe(pd.DataFrame([{"Algorithm": a["name"], "Structure": a["structure"], "Lookup": a["lookup"],
                                "Insertion": a["insert"], "Failure policy": a["failure"]}
                               for a in metric_catalog.ALGORITHMS]), hide_index=True, width="stretch")
    with st.expander("What is and is not identical across the tables"):
        st.markdown(
            "- **Same for all:** trace, key (identifier, scope id), equality rule, hash functions, scope layer "
            "(`ScopedTable`), requested number of main slots, counters compiled in.\n"
            "- **Different by design:** SVC tables add a stash (8 entries by default) on top of the main slots; "
            "chaining allocates one node per symbol outside the bucket array; hopscotch stores a 32-bit mask per slot. "
            "Slot counts are rounded up to whole buckets for SVC and to at least H for hopscotch.\n"
            "- **Collision counts are defined per design** (see Code & Metric Trace) and are not directly comparable.\n"
            "- **Complexity notes are theoretical bounds or expectations**; the numbers below and on the results "
            "page are measurements on specific traces.")

    ds = data_loader.datasets()
    c = st.columns([2, 3, 1, 1, 1])
    name = c[0].selectbox("Dataset", list(ds), index=list(ds).index("cjson_nested") if "cjson_nested" in ds else 0, key="cmp_ds")
    algos = c[1].multiselect("Algorithms", list(ALGORITHMS), list(ALGORITHMS), format_func=ALGORITHMS.get, key="cmp_algos")
    load = c[2].number_input("Target load", 0.1, 1.0, 0.5, 0.05, key="cmp_load")
    hmode = c[3].selectbox("Hash", ["scope", "standard"], key="cmp_hash")
    grow = c[4].checkbox("Rebuild on failure", True, key="cmp_grow")
    if not algos:
        st.info("Select at least one algorithm.")
        return

    tab_live, tab_native = st.tabs(["Structural run (Python engine, counters only)", "Timed results (native C++, from files)"])
    with tab_live:
        st.markdown(badge("Python engine", "info") + "Counters are exact and equal to the native engine's (parity-tested). "
                    "No timings are taken here.", unsafe_allow_html=True)
        if ds[name]["profile"]["operations"] > LIVE_LIMIT:
            st.warning("This dataset has more than %d operations; the live run is limited to smaller datasets. "
                       "See the native results tab." % LIVE_LIMIT)
        elif hmode == "standard" and grow and ds[name]["profile"]["max_scopes_for_one_name"] > 2:
            st.warning("With the standard hash, all declarations of one identifier share the same candidate positions. "
                       "This dataset declares one identifier in %d scopes, which a two-choice table cannot always hold "
                       "at any size, so rebuilding cannot help. Untick 'Rebuild on failure' to see the failures."
                       % ds[name]["profile"]["max_scopes_for_one_name"])
        else:
            with st.spinner("Replaying the trace on %d tables..." % len(algos)):
                df = _live(name, ds[name]["sha256"], tuple(algos), float(load), hmode, grow)
            show = df.copy()
            show["algo"] = show["algo"].map(data_loader.ALGO_LABEL)
            st.dataframe(show.round(3), hide_index=True, width="stretch")
            df["dataset"] = name
            g = st.columns(2)
            g[0].plotly_chart(charts.grouped_bar(df, "collisions", "Collisions (per-design definition)", "insertions", spread=False), width="stretch")
            g[1].plotly_chart(charts.grouped_bar(df, "relocations", "Relocations (kicks, path moves, displacements)", "entry moves", spread=False), width="stretch")
            g = st.columns(2)
            g[0].plotly_chart(charts.grouped_bar(df, "probes_per_find", "Entries examined per table probe", "entries / find", spread=False), width="stretch")
            g[1].plotly_chart(charts.grouped_bar(df, "peak_load_factor", "Load factor at peak (final table size)", "ratio", spread=False), width="stretch")
            if (df["failed_declarations"] > 0).any():
                st.warning("At least one table failed to store declarations. Its lookup results differ from the "
                           "reference model for those names, and its other counters describe a table holding fewer symbols.")
            st.download_button("Download this table (CSV)", df.to_csv(index=False), "colliscope_comparison_%s.csv" % name)

    with tab_native:
        rid = data_loader.latest_run_id()
        if not rid:
            st.info("No stored benchmark run. Use the Benchmark Workbench or `python benchmarks/run_benchmarks.py`.")
            return
        df = data_loader.summary(rid)
        meta = data_loader.run_meta(rid)
        d = df[(df["experiment"] == "A_architecture") & (df["dataset"] == name) & (df["algo"].isin(algos))]
        if d.empty:
            st.info("The latest run (%s) has no Experiment A result for this dataset." % rid)
            return
        cols = ["algo", "throughput_ops_s_median", "throughput_ops_s_cv_percent", "insert_p50_ns_median", "insert_p99_ns_median",
                "lookup_p50_ns_median", "lookup_p99_ns_median", "collisions", "kicks", "stash_peak", "peak_load_factor",
                "est_table_bytes_final", "rebuilds", "declare_fail", "lookup_mismatches", "correct"]
        st.dataframe(d[cols].round(2), hide_index=True, width="stretch")
        g = st.columns(2)
        g[0].plotly_chart(charts.grouped_bar(d, "throughput_ops_s", "Throughput", "million operations / s", scale=1e-6), width="stretch")
        g[1].plotly_chart(charts.grouped_bar(d, "lookup_p50_ns", "Lookup latency, p50", "ns per LOOKUP"), width="stretch")
        st.caption(charts.caption(meta, d, "Experiment A, scope-aware hash, target load 0.5, rebuild on failure"))
        if (d["rebuilds"] > 0).any():
            st.warning("Some tables were rebuilt at a larger size during this run (see 'rebuilds'); their final "
                       "size, load factor and memory differ from the other tables.")
