"""Hash Function Experiment (Experiment B): standard versus scope-aware FNV-1a on one table."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data_loader
from dashboard.components import charts
from dashboard.components.theme import badge
from dashboard.symbol_table_engine import ReferenceModel, fnv1a

HASH_LABEL = {"standard": "Standard FNV-1a", "scope": "Scope-aware FNV-1a"}
HASH_COLOR = {"standard": "#d97706", "scope": "#0284c7"}


@st.cache_data(show_spinner=False)
def _keys_at_peak(name, sha):
    """Live (identifier, scope) keys at the operation where the number of live symbols is largest."""
    ops = data_loader.load_ops(name)
    ref = ReferenceModel()
    best, keys = -1, []
    for op in ops:
        k = op["kind"]
        if k == "ENTER_SCOPE":
            ref.enter()
        elif k == "EXIT_SCOPE":
            ref.exit()
        elif k == "DECLARE":
            ref.declare(op["name"])
            if ref.live > best:
                best = ref.live
                keys = [(n, s) for n, scopes in ref.m.items() for s in scopes]
    return keys


def _distribution(keys, buckets, mode):
    counts = {}
    for name, scope in keys:
        b = fnv1a(name, scope, mode) % buckets
        counts[b] = counts.get(b, 0) + 1
    hist = {}
    for v in counts.values():
        hist[v] = hist.get(v, 0) + 1
    hist[0] = buckets - len(counts)
    return counts, hist


def render():
    st.header("Hash Function Experiment")
    st.caption("Experiment B. One table implementation, two hash calculations.")
    st.markdown(
        badge("held fixed", "ok") + "table = separate chaining &middot; bucket count &middot; workload &middot; key = "
        "(identifier, scope id) &middot; equality = same identifier and same scope id &middot; benchmark settings<br>" +
        badge("changed", "warn") + "only the bytes fed to 64-bit FNV-1a", unsafe_allow_html=True)
    with st.expander("Exact encoding"):
        st.markdown(
            "- **Standard:** `h = 14695981039346656037`; for each byte `b` of the UTF-8 identifier: `h ^= b; h *= 1099511628211` (mod 2^64).\n"
            "- **Scope-aware:** the same loop over the identifier, continued over the 4 bytes of the unsigned 32-bit scope id, least significant byte first.\n"
            "- **Seed:** none; both functions are deterministic and unkeyed.\n"
            "- **Bucket index:** `h mod number_of_buckets`.\n"
            "- In both modes the stored key and the equality test include the scope id, so both modes give the same lookup results. "
            "Scope-aware hashing spreads declarations of one identifier over buckets; it does not remove collisions between different keys.")

    ds = data_loader.datasets()
    c = st.columns([2, 1])
    name = c[0].selectbox("Dataset", list(ds), index=list(ds).index("shadow_heavy") if "shadow_heavy" in ds else 0, key="hx_ds")
    keys = _keys_at_peak(name, ds[name]["sha256"])
    default_buckets = max(16, int(len(keys) / 0.5) + 1)
    buckets = int(c[1].number_input("Buckets", 1, 10_000_000, default_buckets, key="hx_buckets_" + name))
    st.caption("%d live keys at the peak of the trace; default bucket count = keys / 0.5 + 1, as in the benchmark." % len(keys))

    st.subheader("Sample identifiers")
    multi = {}
    for n, s in keys:
        multi.setdefault(n, []).append(s)
    sample = sorted(multi.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:6]
    rows = []
    for n, scopes in sample:
        for s in sorted(scopes)[:4]:
            hs, hc = fnv1a(n, s, "standard"), fnv1a(n, s, "scope")
            rows.append({"identifier": n, "scope id": s, "standard hash": "0x%016x" % hs, "bucket (standard)": hs % buckets,
                         "scope-aware hash": "0x%016x" % hc, "bucket (scope-aware)": hc % buckets})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("The identifiers with the most live declarations at the peak (up to four scopes each). With the standard "
               "hash every scope of one identifier lands in the same bucket.")

    st.subheader("Bucket distribution at the peak (computed now from the trace)")
    res = {m: _distribution(keys, buckets, m) for m in ("standard", "scope")}
    fig = go.Figure()
    top = max(max(h) for _, h in res.values())
    for m in ("standard", "scope"):
        hist = res[m][1]
        fig.add_bar(name=HASH_LABEL[m], x=list(range(top + 1)), y=[hist.get(k, 0) for k in range(top + 1)],
                    marker_color=HASH_COLOR[m])
    fig.update_layout(title="Buckets by chain length (%s, %d buckets, %d keys)" % (name, buckets, len(keys)),
                      xaxis_title="entries in bucket (chain length)", yaxis_title="number of buckets",
                      barmode="group", **charts.LAYOUT)
    st.plotly_chart(fig, width="stretch")
    stat = []
    for m in ("standard", "scope"):
        counts, hist = res[m]
        colliding = sum(v - 1 for v in counts.values())
        stat.append({"hash": HASH_LABEL[m], "non-empty buckets": len(counts), "longest chain": max(counts.values()) if counts else 0,
                     "keys sharing a bucket with an earlier key": colliding,
                     "mean chain length of non-empty buckets": round(len(keys) / len(counts), 3) if counts else 0})
    st.dataframe(pd.DataFrame(stat), hide_index=True, width="stretch")

    st.subheader("Benchmark results (native C++, from files)")
    rid = data_loader.latest_run_id()
    if not rid:
        st.info("No stored benchmark run.")
        return
    df = data_loader.summary(rid)
    b = df[df["experiment"] == "B_hash_function"]
    if b.empty:
        st.info("The latest run (%s) does not contain Experiment B." % rid)
        return
    meta = data_loader.run_meta(rid)
    picks = st.multiselect("Datasets", sorted(b["dataset"].unique()), sorted(b["dataset"].unique()), key="hx_sets")
    b = b[b["dataset"].isin(picks)]
    if b.empty:
        return
    kw = dict(group="hash", colors=HASH_COLOR, labels=HASH_LABEL)
    g = st.columns(2)
    g[0].plotly_chart(charts.grouped_bar(b, "collisions", "Insertions into a non-empty bucket", "insertions", spread=False, **kw), width="stretch")
    g[1].plotly_chart(charts.grouped_bar(b, "max_bucket_occupancy_at_peak", "Longest chain at the peak", "entries", spread=False, **kw), width="stretch")
    g = st.columns(2)
    g[0].plotly_chart(charts.grouped_bar(b, "lookup_p50_ns", "Lookup latency, p50", "ns per LOOKUP", **kw), width="stretch")
    g[1].plotly_chart(charts.grouped_bar(b, "insert_p50_ns", "Insert latency, p50", "ns per DECLARE", **kw), width="stretch")
    g = st.columns(2)
    g[0].plotly_chart(charts.grouped_bar(b, "throughput_ops_s", "Throughput", "million operations / s", scale=1e-6, **kw), width="stretch")
    g[1].plotly_chart(charts.grouped_bar(b, "est_table_bytes_final", "Estimated table bytes at end of trace", "bytes", spread=False, **kw), width="stretch")
    st.caption(charts.caption(meta, b, "Experiment B, separate chaining, target load 0.5"))
    cols = ["dataset", "hash", "collisions", "max_bucket_occupancy_at_peak", "probes_per_find", "insert_p50_ns_median",
            "lookup_p50_ns_median", "lookup_p99_ns_median", "throughput_ops_s_median", "throughput_ops_s_cv_percent",
            "est_table_bytes_final", "lookup_mismatches"]
    st.dataframe(b[cols].round(3), hide_index=True, width="stretch")
    st.download_button("Download Experiment B rows (CSV)", b.to_csv(index=False), "colliscope_experiment_B.csv")
