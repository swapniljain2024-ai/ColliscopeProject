"""Scope and SVC Explorer: scope hierarchy, symbol records and where the SVC table puts each key."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import scenarios
from dashboard.components import scope_view, table_view
from dashboard.components.theme import badge
from dashboard.symbol_table_engine import default_config, fnv1a, mix, run_trace
from workloads.generators import c_extract

EXAMPLES = {"Shadowing example (count)": scenarios.SHADOW_C, "Nested blocks (sum)": scenarios.NESTED_C}


def render():
    st.header("Scope and SVC Explorer")
    st.markdown(badge("Execution mode: Python engine", "info") + "Same engine as the lab, fixed to the SVC tables.",
                unsafe_allow_html=True)
    c = st.columns([2, 1, 1, 1, 1])
    pick = c[0].selectbox("Example", list(EXAMPLES) + ["Custom C code"], key="sx_pick")
    policy = c[1].selectbox("Relocation policy", ["svc", "svc_bfs"], key="sx_policy",
                            format_func={"svc": "cyclic kick", "svc_bfs": "bounded BFS"}.get)
    slots = int(c[2].number_input("Main slots", 4, 256, 8, key="sx_slots"))
    spb = int(c[3].number_input("Slots per bucket", 1, 8, 2, key="sx_spb"))
    hmode = c[4].selectbox("Hash", ["scope", "standard"], key="sx_hash")
    code = EXAMPLES.get(pick) or st.text_area("C code", scenarios.SHADOW_C, height=220, key="sx_code")
    try:
        ops, _, warnings = c_extract.extract_from_text(code)
    except c_extract.ExtractError as exc:
        st.error(str(exc))
        return
    for w in warnings:
        st.warning(w)
    if not ops or len(ops) > 800:
        st.error("The explorer needs between 1 and 800 operations (this input has %d)." % len(ops))
        return
    cfg = default_config(algo=policy, slots=slots, slots_per_bucket=spb, stash_cap=4, hash=hmode)
    run = run_trace(ops, cfg, record=True)
    steps = run["steps"]
    pos = st.slider("Operation", 1, len(steps), len(steps) if len(steps) < 3 else min(len(steps), 8), key="sx_pos_%s" % pick)
    step = steps[pos - 1]
    st.markdown("`%s` &nbsp; %s" % (step["op"]["kind"] + (" " + step["op"]["name"] if step["op"]["name"] else ""), step["explain"]),
                unsafe_allow_html=True)

    left, right = st.columns([1, 1.5])
    with left:
        st.markdown(scope_view.source_listing(code.split("\n"), current_line=step["op"].get("line", 0)), unsafe_allow_html=True)
        st.markdown(scope_view.scope_tree(step), unsafe_allow_html=True)
    with right:
        st.markdown(table_view.render(step["after"], step["events"], "SVC table after operation %d" % pos), unsafe_allow_html=True)
        if step["events"]:
            st.markdown("".join('<div class="cs-ev">%s</div>' % table_view.describe(e) for e in step["events"]
                                if e["e"] != "probe"), unsafe_allow_html=True)

    hidden = scope_view.shadowed_syms(step)
    nb = max(2, (slots + spb - 1) // spb)
    st.subheader("Symbol records at this point")
    rows = []
    for s in step["symbols"]:
        if s.get("dup"):
            continue
        h = fnv1a(s["name"], s["scope"], hmode)
        rows.append({"symbol id": s["sym"], "identifier": s["name"], "type": s["type"], "scope id": s["scope"],
                     "parent scope": "-" if s["parent"] is None else s["parent"], "declared at line": s["line"],
                     "state": "erased / not stored" if not s["active"] else ("shadowed" if s["sym"] in hidden else "visible"),
                     "h1": "0x%016x" % h, "bucket 1 (h1 mod %d)" % nb: h % nb, "bucket 2 (mix(h1) mod %d)" % nb: mix(h) % nb})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    st.subheader("Same identifier in several scopes")
    groups = {}
    for r in rows:
        groups.setdefault(r["identifier"], []).append(r)
    multi = {k: v for k, v in groups.items() if len(v) > 1}
    if not multi:
        st.caption("No identifier has been declared in more than one scope so far.")
    for ident, recs in multi.items():
        b1 = {r["bucket 1 (h1 mod %d)" % nb] for r in recs}
        st.markdown("**%s** - %d declarations in scopes %s; first candidate bucket%s: %s" % (
            ident, len(recs), ", ".join(str(r["scope id"]) for r in recs), "" if len(b1) == 1 else "s",
            ", ".join("b%d" % b for b in sorted(b1))))
    if hmode == "standard" and multi:
        st.caption("Standard hash: every scope of one identifier has the same two candidate buckets, so shadowing "
                   "declarations compete for the same slots. They are still different keys and are resolved by scope id.")
    st.caption("Scope entry and exit: move the slider across an EXIT_SCOPE to see its declarations erased and the "
               "outer declaration become visible again.")
