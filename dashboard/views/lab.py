"""Interactive Symbol Table Lab: step through a trace on any of the five tables."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from dashboard import data_loader, scenarios
from dashboard.components import scope_view, table_view
from dashboard.components.theme import badge
from dashboard.symbol_table_engine import (ALGORITHMS, HASHES, TraceError, default_config, format_trace,
                                           parse_trace, run_trace, validate_config)
from workloads.generators import c_extract

MAX_OPS = 1500
EXAMPLE_TRACE = """# one operation per line
DECLARE total int
DECLARE limit int
ENTER_SCOPE
DECLARE total float
LOOKUP total
LOOKUP limit
ENTER_SCOPE
DECLARE i int
LOOKUP i
LOOKUP total
EXIT_SCOPE
LOOKUP i
EXIT_SCOPE
LOOKUP total
"""
RESULT_TEXT = {0: "stored", 1: "redeclared (updated)", 2: "FAILED"}


@st.cache_resource
def _scenarios():
    return scenarios.build()


def _result_text(step):
    k, r = step["op"]["kind"], step["result"]
    if k == "DECLARE":
        return RESULT_TEXT[r]
    if k == "LOOKUP":
        return "scope %d" % r if r >= 0 else "not found"
    if k == "ENTER_SCOPE":
        return "scope %d opened" % r
    return "closed" if r else "ignored"


def _inputs():
    """Returns (ops, base_cfg, c_lines, key, claim) or None when the input is not usable."""
    source = st.radio("Input", ["Prebuilt scenario", "Custom trace", "C code"], horizontal=True, key="lab_source")
    c_lines, claim = None, None
    if source == "Prebuilt scenario":
        scs = _scenarios()
        sc = st.selectbox("Scenario", scs, format_func=lambda s: s["title"] if isinstance(s, dict) else str(s), key="lab_scenario")
        ops, warnings = scenarios.scenario_ops(sc)
        cfg, key, claim = dict(sc["cfg"]), "sc-" + sc["id"], sc
        if "c_source" in sc:
            c_lines = sc["c_source"].split("\n")
    elif source == "Custom trace":
        text = st.text_area("Operation trace (DECLARE name [type], LOOKUP name, ENTER_SCOPE, EXIT_SCOPE)",
                            EXAMPLE_TRACE, height=220, key="lab_trace_text")
        try:
            ops = parse_trace(text)
        except TraceError as exc:
            st.error("Invalid trace: %s" % exc)
            return None
        cfg, key, warnings = default_config(algo="svc", slots=16), "trace", []
    else:
        text = st.text_area("C code (parsed with pycparser; no preprocessor)", scenarios.NESTED_C, height=260,
                            key="lab_c_text")
        with st.expander("Supported and unsupported C"):
            st.markdown("**Supported**\n" + "\n".join("- " + s for s in c_extract.SUPPORTED))
            st.markdown("**Not supported / not extracted**\n" + "\n".join("- " + s for s in c_extract.UNSUPPORTED))
        try:
            ops, _, warnings = c_extract.extract_from_text(text)
        except c_extract.ExtractError as exc:
            st.error(str(exc))
            st.info("Nothing was executed. The parser accepts C99 without preprocessor directives or compiler extensions.")
            return None
        cfg, key, c_lines = default_config(algo="svc", slots=16), "c", text.split("\n")
    for w in warnings:
        st.warning(w)
    if not ops:
        st.info("The input contains no operations.")
        return None
    if len(ops) > MAX_OPS:
        st.error("The lab records a full snapshot per step and accepts at most %d operations (this input has %d). "
                 "Use the Benchmark Workbench for large traces." % (MAX_OPS, len(ops)))
        return None
    if source != "Prebuilt scenario" or c_lines:
        with st.expander("Generated operation trace (%d operations) - inspect before execution" % len(ops),
                         expanded=source == "C code"):
            st.code(format_trace(ops), language="text")
    return ops, cfg, c_lines, key, claim


def _config(base, key):
    c1, c2, c3 = st.columns([1.4, 1, 1])
    algos = list(ALGORITHMS)
    algo = c1.selectbox("Algorithm", algos, index=algos.index(base["algo"]), format_func=ALGORITHMS.get,
                        key="lab_algo_" + key)
    slots = c2.number_input("Main slots", 1, 4096, int(base["slots"]), key="lab_slots_" + key)
    hashes = list(HASHES)
    hmode = c3.selectbox("Hash", hashes, index=hashes.index(base["hash"]), format_func=HASHES.get, key="lab_hash_" + key)
    with st.expander("Table parameters"):
        p = st.columns(6)
        cfg = dict(base, algo=algo, slots=int(slots), hash=hmode)
        cfg["slots_per_bucket"] = int(p[0].number_input("Slots per bucket (SVC)", 1, 16, int(base["slots_per_bucket"]), key="lab_spb_" + key))
        cfg["stash_cap"] = int(p[1].number_input("Stash capacity (SVC)", 0, 64, int(base["stash_cap"]), key="lab_stash_" + key))
        cfg["max_kicks"] = int(p[2].number_input("Max kicks", 1, 500, int(base["max_kicks"]), key="lab_kicks_" + key))
        cfg["bfs_depth"] = int(p[3].number_input("BFS depth", 1, 16, int(base["bfs_depth"]), key="lab_bfsd_" + key))
        cfg["bfs_queue"] = int(p[4].number_input("BFS queue", 2, 256, int(base["bfs_queue"]), key="lab_bfsq_" + key))
        cfg["hop"] = int(p[5].number_input("Hopscotch H", 1, 32, int(base["hop"]), key="lab_hop_" + key))
        grow = st.checkbox("Rebuild at double size when an insertion fails", False, key="lab_grow_" + key)
    return cfg, grow


def _nav(n):
    ss = st.session_state

    def move(d):
        ss.lab_pos = max(0, min(n, ss.lab_pos + d))

    def to(v):
        ss.lab_pos = v

    b = st.columns([1, 1.25, 1.5, 1.1, 3])
    b[0].button("Reset", on_click=to, args=(0,), width="stretch")
    b[1].button("Step back", on_click=move, args=(-1,), disabled=ss.lab_pos <= 0, width="stretch")
    b[2].button("Step forward", on_click=move, args=(1,), disabled=ss.lab_pos >= n, type="primary", width="stretch")
    b[3].button("Run all", on_click=to, args=(n,), width="stretch")
    b[4].slider("Operations executed", 0, n, key="lab_pos", label_visibility="collapsed")


def _inspector(step, prev):
    op = step["op"]
    st.markdown("**Operation %d** &nbsp; `%s`" % (step["i"] + 1, format_trace([op]).strip()), unsafe_allow_html=True)
    rows = [("Type", op["kind"]), ("Identifier", op["name"] or "-"), ("Declared type", op.get("type") or "-"),
            ("Active scope before", str(step["scope"])), ("Result", _result_text(step))]
    if op["kind"] == "LOOKUP":
        exp = step["expected"]
        rows.append(("Reference model", ("scope %d" % exp if exp >= 0 else "not found")
                     + ("  (agrees)" if exp == step["result"] else "  (DIFFERS)")))
    hashes = [e for e in step["events"] if e["e"] == "hash"]
    if hashes:
        h = hashes[0]
        rows.append(("h1", "0x%016x" % h["h1"]))
        if "h2" in h:
            rows.append(("h2 = mix(h1)", "0x%016x" % h["h2"]))
        rows.append(("Candidates", ", ".join(table_view.loc_text(c) for c in h["cands"])))
    st.dataframe(pd.DataFrame(rows, columns=["field", "value"]), hide_index=True, width="stretch")
    st.markdown("**Explanation** &nbsp; " + step["explain"], unsafe_allow_html=True)
    st.markdown("**Actions performed** (%d events)" % len(step["events"]))
    if step["events"]:
        st.markdown("".join('<div class="cs-ev">%d. %s</div>' % (i + 1, table_view.describe(e))
                            for i, e in enumerate(step["events"])), unsafe_allow_html=True)
    else:
        st.caption("No table access: this operation only changes the scope stack.")
    delta = {k: v - prev.get(k, 0) for k, v in step["counters"].items() if v - prev.get(k, 0)}
    st.markdown("**Telemetry of this operation**")
    st.dataframe(pd.DataFrame([(k, v, step["counters"][k]) for k, v in delta.items()] or [("-", 0, 0)],
                              columns=["counter", "this operation", "total so far"]),
                 hide_index=True, width="stretch")
    with st.expander("Table before this operation"):
        st.markdown(table_view.render(step["before"], (), "before", legend=False), unsafe_allow_html=True)


def render():
    st.header("Interactive Symbol Table Lab")
    st.markdown(badge("Execution mode: Python engine", "info") +
                "The steps below are produced by `dashboard/symbol_table_engine.py`, a Python counterpart of the "
                "C++ tables. It is not a pre-drawn animation, and it is not the native code. Use "
                "**Compare with native C++** at the bottom to replay the same trace in the compiled engine.",
                unsafe_allow_html=True)
    got = _inputs()
    if got is None:
        return
    ops, base, c_lines, key, sc = got
    cfg, grow = _config(base, key)
    problems = validate_config(cfg)
    if problems:
        st.error("Configuration problem: " + "; ".join(problems))
        return
    if sc:
        own = cfg == sc["cfg"] and not grow
        st.markdown(badge("scenario", "info") + sc["claim"] +
                    ("" if own else "  *(Settings changed: the scenario's claim is only checked for its own settings.)*"),
                    unsafe_allow_html=True)

    ss = st.session_state
    run_key = json.dumps([format_trace(ops), cfg, grow], sort_keys=True)
    if ss.get("lab_key") != run_key:
        ss.lab_key = run_key
        ss.lab_run = run_trace(ops, cfg, grow=grow, record=True)
        ss.lab_pos = 0
    run = ss.lab_run
    steps = run["steps"]
    n = len(steps)
    if sc and cfg == sc["cfg"] and not grow:
        ok = sc["verify"](run)
        st.markdown(badge("claim verified on this run" if ok else "claim NOT reproduced", "ok" if ok else "bad"),
                    unsafe_allow_html=True)

    _nav(n)
    pos = ss.lab_pos
    step = steps[pos - 1] if pos else None
    left, center, right = st.columns([1.05, 1.7, 1.25])

    with left:
        st.markdown("##### Source and scope")
        if c_lines is not None:
            st.markdown(scope_view.source_listing(c_lines, current_line=step["op"].get("line", 0) if step else 0),
                        unsafe_allow_html=True)
        else:
            st.markdown(scope_view.source_listing(format_trace(ops).strip().split("\n"),
                                                  current_index=pos - 1 if pos else None), unsafe_allow_html=True)
        tree_step = step or {"parents": {0: None}, "stack": [0], "symbols": []}
        st.markdown(scope_view.scope_tree(tree_step), unsafe_allow_html=True)

    with center:
        st.markdown("##### %s" % ALGORITHMS[cfg["algo"]])
        if step:
            snap, events, title = step["after"], step["events"], "after operation %d of %d" % (pos, n)
            m = st.columns(5)
            m[0].metric("Live symbols", step["live"])
            m[1].metric("Load factor", "%.2f" % (step["live"] / step["slots"]))
            m[2].metric("Collisions", step["counters"]["collisions"])
            m[3].metric("Relocations", step["counters"]["kicks"])
            m[4].metric("Stash" if snap["kind"] == "svc" else "Failed inserts",
                        step["stash"] if snap["kind"] == "svc" else step["counters"]["insert_fail"])
        else:
            snap, events, title = steps[0]["before"], (), "empty table - press Step forward"
        st.markdown(table_view.render(snap, events, title), unsafe_allow_html=True)

    with right:
        st.markdown("##### Operation inspector")
        if step:
            _inspector(step, steps[pos - 2]["counters"] if pos > 1 else {})
        else:
            st.caption("No operation executed yet.")

    st.markdown("##### Operation timeline")
    rows = [{"": "current" if s["i"] == pos - 1 else ("done" if s["i"] < pos else ""), "#": s["i"] + 1,
             "operation": s["op"]["kind"], "identifier": s["op"]["name"], "scope": s["scope"],
             "result": _result_text(s) if s["i"] < pos else "",
             "events": ", ".join(sorted({e["e"] for e in s["events"]} - {"hash", "probe"})) if s["i"] < pos else ""}
            for s in steps]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=240)

    if step and step.get("symbols"):
        with st.expander("Live Symbol Records (Scope Hierarchy & State)", expanded=False):
            hidden = scope_view.shadowed_syms(step)
            sym_rows = []
            for s in step["symbols"]:
                if s.get("dup"):
                    continue
                sym_rows.append({
                    "Symbol ID": s["sym"],
                    "Identifier": s["name"],
                    "Type": s.get("type") or "-",
                    "Scope ID": s["scope"],
                    "Parent Scope": "-" if s.get("parent") is None else s["parent"],
                    "Line": s.get("line", "-"),
                    "State": "Erased" if not s["active"] else ("Shadowed" if s["sym"] in hidden else "Active / Visible"),
                })
            st.dataframe(pd.DataFrame(sym_rows), hide_index=True, width="stretch")
            st.caption("Tracked identifier records and lexical visibility at the current simulation step.")

    d1, d2, d3 = st.columns([1, 1, 2])
    d1.download_button("Export trace (.trace)", format_trace(ops), "colliscope_lab.trace", width="stretch")
    log = [{"i": s["i"], "op": s["op"], "scope": s["scope"], "result": s["result"], "events": s["events"]} for s in steps]
    d2.download_button("Export event log (.json)", json.dumps({"config": cfg, "steps": log}, default=list, indent=1),
                       "colliscope_lab_events.json", width="stretch")
    if d3.button("Compare with native C++", width="stretch", disabled=grow,
                 help="Replays this trace in build/colliscope_bench with the same settings (rebuilds off)."):
        native, why = data_loader.native_check(ops, cfg)
        if native is None:
            st.warning("Native check not available: " + why)
        else:
            same_layout = native["layout"] == run["layout"]
            same_counters = all(native["counters"][k] == v for k, v in run["counters"].items())
            same_results = native["result_hash"] == run["result_hash"]
            ok = same_layout and same_counters and same_results
            st.markdown(badge("native C++ (%s) agrees with the Python engine" % native["runner"], "ok") if ok
                        else badge("native C++ and Python engine differ", "bad"), unsafe_allow_html=True)
            st.dataframe(pd.DataFrame([("final table layout", same_layout), ("all 18 counters", same_counters),
                                       ("per-operation results (hash)", same_results)],
                                      columns=["compared", "identical"]), hide_index=True)
