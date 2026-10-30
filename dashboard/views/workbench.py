"""Benchmark Workbench: configure and launch runs of the native benchmark from the dashboard."""
from __future__ import annotations

import streamlit as st

from benchmarks import run_benchmarks
from dashboard import data_loader
from dashboard.components.theme import badge
from dashboard.symbol_table_engine import ALGORITHMS

MAX_CONFIGS = 60


def render():
    st.header("Benchmark Workbench")
    runners = run_benchmarks.available_runners()
    if not runners:
        st.error("No native benchmark binary was found. Build it with `./build.sh` (g++, C++14) and reload this page. "
                 "The dashboard does not substitute Python timings for native ones.")
        return
    ds = data_loader.datasets()
    c = st.columns([3, 3])
    sets = c[0].multiselect("Datasets", list(ds), ["cjson_nested"] if "cjson_nested" in ds else list(ds)[:1], key="wb_sets")
    algos = c[1].multiselect("Algorithms", list(ALGORITHMS), list(ALGORITHMS), format_func=ALGORITHMS.get, key="wb_algos")
    c = st.columns(6)
    hashes = c[0].multiselect("Hash function", ["scope", "standard"], ["scope"], key="wb_hash")
    reps = int(c[1].number_input("Measured repetitions", 1, 200, 10, key="wb_reps"))
    warm = int(c[2].number_input("Warm-up runs", 0, 50, 2, key="wb_warm"))
    load = float(c[3].number_input("Target load factor", 0.05, 1.0, 0.5, 0.05, key="wb_load"))
    grow = c[4].checkbox("Rebuild on failure", True, key="wb_grow")
    runner = c[5].selectbox("Runner", runners, key="wb_runner",
                            format_func=lambda r: {"wsl": "Linux binary via WSL", "native": "Native binary"}[r])
    with st.expander("Table parameters"):
        p = st.columns(6)
        params = {
            "slots_per_bucket": int(p[0].number_input("Slots per bucket (SVC)", 1, 16, 4, key="wb_spb")),
            "stash_cap": int(p[1].number_input("Stash capacity (SVC)", 0, 1024, 8, key="wb_stash")),
            "max_kicks": int(p[2].number_input("Max kicks", 1, 5000, 32, key="wb_kicks")),
            "bfs_depth": int(p[3].number_input("BFS depth", 1, 16, 4, key="wb_bfsd")),
            "bfs_queue": int(p[4].number_input("BFS queue", 2, 4096, 16, key="wb_bfsq")),
            "hop": int(p[5].number_input("Hopscotch H", 1, 32, 32, key="wb_hop")),
        }
    if runner == "native" and __import__("os").name == "nt":
        st.warning("The Windows MinGW build's steady clock is too coarse to time single operations (it reads 0 ns "
                   "between consecutive calls). Counters and correctness are valid; latency values from this runner "
                   "are not. Prefer the WSL runner for timings.")

    configs = [dict(params, experiment="workbench", dataset=d, algo=a, hash=h, load=load, grow=int(grow),
                    reps=reps, warmup=warm) for d in sets for a in algos for h in hashes]
    problems = []
    if not configs:
        problems.append("select at least one dataset, one algorithm and one hash function")
    if len(configs) > MAX_CONFIGS:
        problems.append("%d configurations selected; the workbench runs at most %d at a time (use the command line for more)"
                        % (len(configs), MAX_CONFIGS))
    for cfg in configs[:MAX_CONFIGS]:
        for b in run_benchmarks.validate(cfg, ds):
            if b not in problems:
                problems.append(b)
    if not grow and "standard" in hashes:
        st.info("Standard hash without rebuilds: two-choice tables can report failed declarations on workloads that "
                "declare one identifier in many scopes. That is a result, and it is shown as such.")
    total_ops = sum(ds[c_["dataset"]]["profile"]["operations"] for c_ in configs)
    st.caption("%d configuration(s), about %s trace operations per repetition pair. Each repetition replays a trace "
               "for at least 50 ms (throughput) plus once more (latency)." % (len(configs), "{:,}".format(total_ops)))
    if reps < 10:
        st.markdown(badge("preliminary", "warn") + "Fewer than 10 repetitions: results will be marked preliminary.",
                    unsafe_allow_html=True)
    for p_ in problems:
        st.error(p_)

    if st.button("Run benchmark", type="primary", disabled=bool(problems)):
        bar = st.progress(0.0, text="starting")

        def progress(k, n, cfg):
            bar.progress(k / n, text="%d / %d  %s" % (k, n, "" if cfg is None else "%s on %s" % (cfg["algo"], cfg["dataset"])))

        try:
            run_id, rows = run_benchmarks.run(configs, runner, label="workbench", progress=progress)
        except Exception as exc:  # the binary's error text is shown as is
            st.error("Benchmark run failed: %s" % exc)
            return
        st.session_state["wb_last"] = run_id
        bar.progress(1.0, text="finished")

    rid = st.session_state.get("wb_last")
    if rid:
        df = data_loader.summary(rid)
        meta = data_loader.run_meta(rid)
        st.subheader("Run %s" % rid)
        st.markdown(badge("stored", "ok") + "`results/summaries/%s.csv` and `results/raw/%s/` (one JSON per configuration, "
                    "with every per-repetition value)." % (rid, rid), unsafe_allow_html=True)
        st.json({k: meta.get(k) for k in ("run_id", "timestamp_utc", "runner", "compiler", "build_flags", "cpu_pinning", "host")},
                expanded=False)
        cols = ["dataset", "algo", "hash", "reps", "throughput_ops_s_median", "throughput_ops_s_cv_percent", "insert_p50_ns_median",
                "lookup_p50_ns_median", "lookup_p99_ns_median", "collisions", "kicks", "stash_peak", "rebuilds", "declare_fail",
                "lookup_mismatches", "correct", "timing_reliable", "preliminary"]
        st.dataframe(df[cols].round(2), hide_index=True, width="stretch")
        st.download_button("Download summary (CSV)", df.to_csv(index=False), rid + ".csv")
        st.caption("Open Experimental Results and choose this run to chart it.")
