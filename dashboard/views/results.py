"""Experimental Results: charts of stored benchmark runs. Nothing here is computed from constants."""
from __future__ import annotations

import streamlit as st

from dashboard import data_loader
from dashboard.components import charts
from dashboard.components.theme import badge

WORKLOAD_TYPES = ["uniform_flat", "zipf_flat", "nested_balanced", "shadow_heavy", "read_heavy", "scope_heavy",
                  "collision_stress", "cjson_flat", "cjson_nested"]


def render():
    st.header("Experimental Results")
    ids = data_loader.run_ids()
    if not ids:
        st.info("No benchmark results are stored. Run `python benchmarks/run_benchmarks.py` or use the Benchmark Workbench.")
        return
    latest = data_loader.latest_run_id()
    rid = st.selectbox("Run", ids, index=ids.index(latest) if latest in ids else 0, key="res_run")
    df = data_loader.summary(rid)
    meta = data_loader.run_meta(rid)
    host = meta.get("host", {})
    st.markdown(badge("measured", "ok") + "%s &middot; %s %s &middot; %s &middot; %s &middot; pinning: %s"
                % (meta.get("timestamp_utc", "?"), meta.get("compiler", "?"), meta.get("build_flags", ""),
                   host.get("benchmark_os", "?"), host.get("cpu", host.get("processor", "?")), meta.get("cpu_pinning", "?")),
                unsafe_allow_html=True)
    if (df["preliminary"] == 1).any():
        st.warning("This run contains configurations with fewer than 10 repetitions; treat them as preliminary.")
    if (df["timing_reliable"] == 0).any():
        st.warning("Some rows come from a build whose clock cannot time single operations; ignore their latency values.")

    exps = sorted(df["experiment"].unique())
    exp = st.selectbox("Experiment", exps, key="res_exp_" + rid)
    d = df[df["experiment"] == exp]
    note = next((e["note"] for e in (meta.get("experiments") or []) if e["name"] == exp), None)
    if note:
        st.caption(note)
    sets = st.multiselect("Datasets", sorted(d["dataset"].unique()), sorted(d["dataset"].unique()), key="res_sets_%s_%s" % (rid, exp))
    d = d[d["dataset"].isin(sets)]
    if d.empty:
        return
    group = "hash" if d["hash"].nunique() > 1 and d["algo"].nunique() == 1 else "algo"
    kw = {}
    if group == "hash":
        kw = dict(group="hash", colors={"standard": "#d97706", "scope": "#0284c7"},
                  labels={"standard": "Standard FNV-1a", "scope": "Scope-aware FNV-1a"})
    failed = d[d["declare_fail"] > 0]
    if len(failed):
        st.warning("Incompatible measurements: %d configuration(s) failed to store some declarations (%s). A table that "
                   "dropped symbols did less work and resolved some lookups differently, so its timings are not "
                   "comparable with tables that stored everything."
                   % (len(failed), ", ".join(sorted(set(failed["algo"] + " on " + failed["dataset"])))))
    if (d["rebuilds"] > 0).any():
        st.info("Tables marked with rebuilds > 0 grew during the run; their final size and memory differ from the others.")
    cap = charts.caption(meta, d, exp)

    t = st.tabs(["Throughput", "Latency", "Collisions and relocation", "BFS and stash", "Load and memory",
                 "By workload type", "By scope depth", "By workload size", "Raw data"])
    with t[0]:
        st.plotly_chart(charts.grouped_bar(d, "throughput_ops_s", "Throughput", "million operations / s", scale=1e-6, **kw), width="stretch")
        st.caption(cap + " Unit: trace operations per second; every trace line counts as one operation.")
    with t[1]:
        which = st.radio("Percentile", ["p50", "p95", "p99", "mean"], horizontal=True, key="res_pct")
        g = st.columns(2)
        g[0].plotly_chart(charts.grouped_bar(d, "insert_%s_ns" % which, "Insert latency, %s" % which, "ns per DECLARE", **kw), width="stretch")
        g[1].plotly_chart(charts.grouped_bar(d, "lookup_%s_ns" % which, "Lookup latency, %s" % which, "ns per LOOKUP", **kw), width="stretch")
        st.caption(cap + " Percentiles are taken over every DECLARE / LOOKUP of one replay, then the median across "
                   "repetitions. Each sample includes one clock read (about %.0f ns in this run)." % d["clock_read_ns"].median())
    with t[2]:
        g = st.columns(2)
        g[0].plotly_chart(charts.grouped_bar(d, "collisions", "Collisions", "insertions", spread=False, **kw), width="stretch")
        g[1].plotly_chart(charts.grouped_bar(d, "kicks", "Relocations (kicks, path moves, displacements)", "entry moves", spread=False, **kw), width="stretch")
        st.plotly_chart(charts.grouped_bar(d, "probes_per_find", "Entries examined per table probe", "entries / find", spread=False, **kw), width="stretch")
        st.caption(cap + " Counters are deterministic (one checked replay). Collisions are defined per table design and "
                   "are not directly comparable across designs.")
    with t[3]:
        b = d[d["algo"].isin(["svc", "svc_bfs"])]
        if b.empty:
            st.info("No SVC table in this selection.")
        else:
            g = st.columns(2)
            g[0].plotly_chart(charts.grouped_bar(b, "bfs_found", "BFS paths found", "searches", spread=False), width="stretch")
            g[1].plotly_chart(charts.grouped_bar(b, "fallbacks", "Fallbacks to the stash", "insertions", spread=False), width="stretch")
            g = st.columns(2)
            g[0].plotly_chart(charts.grouped_bar(b, "stash_peak", "Peak stash occupancy", "entries (capacity 8 by default)", spread=False), width="stretch")
            g[1].plotly_chart(charts.grouped_bar(b, "bfs_exhausted", "BFS searches exhausted", "searches", spread=False), width="stretch")
            st.caption(cap + " BFS counters are zero for the cyclic-kick table by construction.")
    with t[4]:
        g = st.columns(2)
        g[0].plotly_chart(charts.grouped_bar(d, "peak_load_factor", "Load factor at peak", "peak live symbols / final main slots", spread=False, **kw), width="stretch")
        g[1].plotly_chart(charts.grouped_bar(d, "est_table_bytes_final", "Estimated table storage at end of trace", "kB", spread=False, scale=1 / 1024, **kw), width="stretch")
        st.plotly_chart(charts.grouped_bar(d, "peak_rss_kb", "Peak resident set size of the benchmark process", "kB", spread=False, **kw), width="stretch")
        st.caption(cap + " 'Estimated table storage' is computed from the table's own arrays, nodes and long strings. "
                   "'Peak RSS' is the whole process (trace, sample buffers, all repetitions) and is not a table size.")
    with t[5]:
        w = d[d["dataset"].isin(WORKLOAD_TYPES)]
        if w.empty:
            st.info("None of the workload-type datasets is selected.")
        else:
            st.plotly_chart(charts.grouped_bar(w, "throughput_ops_s", "Throughput by workload type", "million operations / s", scale=1e-6, **kw), width="stretch")
            st.plotly_chart(charts.grouped_bar(w, "lookup_p50_ns", "Lookup latency (p50) by workload type", "ns per LOOKUP", **kw), width="stretch")
            st.caption(charts.caption(meta, w, exp))
    with t[6]:
        s = d[d["dataset"].str.startswith("depth_")].copy()
        if s.empty or group != "algo":
            st.info("The depth sweep (datasets depth_02 ... depth_16) is part of Experiment A.")
        else:
            s["depth"] = s["dataset"].str[-2:].astype(int)
            g = st.columns(2)
            g[0].plotly_chart(charts.lines(s, "depth", "lookup_p50_ns", "Lookup latency (p50) by maximum scope depth", "maximum scope depth", "ns per LOOKUP"), width="stretch")
            g[1].plotly_chart(charts.lines(s, "depth", "throughput_ops_s", "Throughput by maximum scope depth", "maximum scope depth", "million operations / s", scale=1e-6), width="stretch")
            st.caption(charts.caption(meta, s, exp, "median of the measured repetitions") +
                       " A lookup probes the table once per open scope until it finds the name, for every table design.")
    with t[7]:
        s = d[d["dataset"].str.startswith("size_")].copy()
        if s.empty or group != "algo":
            st.info("The size sweep (datasets size_010k ... size_100k) is part of Experiment A.")
        else:
            g = st.columns(2)
            g[0].plotly_chart(charts.lines(s, "ops", "throughput_ops_s", "Throughput by workload size", "trace operations", "million operations / s", scale=1e-6), width="stretch")
            g[1].plotly_chart(charts.lines(s, "ops", "insert_p50_ns", "Insert latency (p50) by workload size", "trace operations", "ns per DECLARE"), width="stretch")
            st.caption(charts.caption(meta, s, exp, "median of the measured repetitions") +
                       " The table is sized from each trace's own peak, so larger traces do not mean higher load.")
    with t[8]:
        st.dataframe(d, hide_index=True, width="stretch")
        st.download_button("Download these rows (CSV)", d.to_csv(index=False), "%s_%s.csv" % (rid, exp))
        pick = st.selectbox("Per-repetition values of one configuration", list(d.index),
                            format_func=lambda i: "%s / %s / %s" % (d.loc[i, "dataset"], d.loc[i, "algo"], d.loc[i, "hash"]),
                            key="res_raw_%s_%s" % (rid, exp))
        raw = data_loader.raw_result(rid, exp, d.loc[pick, "dataset"], d.loc[pick, "algo"], d.loc[pick, "hash"])
        if raw:
            st.caption("Command: `%s`" % raw["command"])
            st.json(raw["raw"], expanded=False)
