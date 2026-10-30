"""Deterministic lab scenarios.

Each scenario states the event it demonstrates and has a ``verify`` function
that checks, on the actual run, that the event really occurs.
tests/python/test_scenarios.py runs every ``verify``.
"""
from __future__ import annotations

import copy

from dashboard.symbol_table_engine import (INS_FAIL, INS_OK, default_config, make_table, run_trace,
                                           trace_profile)
from workloads.generators import c_extract, synthetic

SHADOW_C = """int count;

void calculate() {
    float count;
    count = 10;

    {
        char count;
        count = 'A';
    }

    count = 20;
}
"""

NESTED_C = """int total;
int limit;

int sum(int n) {
    int i;
    int acc;
    acc = 0;
    for (i = 0; i < n; i++) {
        int step;
        step = i * 2;
        if (step > limit) {
            int over;
            over = step - limit;
            acc = acc + over;
        }
        acc = acc + step;
    }
    total = acc;
    return acc;
}
"""


def D(name, typ="int"):
    return {"kind": "DECLARE", "name": name, "type": typ, "line": 0}


def L(name):
    return {"kind": "LOOKUP", "name": name, "type": "", "line": 0}


def _kinds(events):
    return {e["e"] for e in events}


def declare_until(cfg, target, prefix="v", limit=400):
    """Declare prefix0, prefix1, ... in the global scope until ``target(events, result)``
    is true for a declaration. A declaration that fails before the target is left out."""
    table = make_table(cfg)
    names = []
    for i in range(limit):
        name = "%s%d" % (prefix, i)
        trial = copy.deepcopy(table)
        trial.ev = []
        r = trial.insert(name, 0, len(names))
        hit = target(trial.ev, r)
        if r == INS_FAIL and not hit:
            continue
        trial.ev = None
        table = trial
        names.append(name)
        if hit:
            return names
    raise RuntimeError("scenario target not reached within %d declarations" % limit)


def _events_of(run, kind="DECLARE"):
    return [s for s in run["steps"] if s["op"]["kind"] == kind]


def _has(run, *kinds):
    seen = set()
    for s in run["steps"]:
        seen |= _kinds(s["events"])
    return all(k in seen for k in kinds)


def build():
    out = []

    # 1 ---------------------------------------------------------------
    cfg = default_config(algo="chaining", slots=8)
    ops = [D("alpha"), D("beta", "float"), D("gamma", "char"), L("beta"), L("alpha"), L("delta")]
    out.append(dict(
        id="basic", title="1. Basic insertion and lookup", cfg=cfg, ops=ops,
        claim="Three declarations succeed, two lookups hit and one lookup misses.",
        verify=lambda r: (r["stats"]["declare_ok"] == 3 and r["stats"]["lookup_hits"] == 2
                          and r["stats"]["lookups"] == 3 and r["stats"]["lookup_mismatches"] == 0)))

    # 2 ---------------------------------------------------------------
    cfg = default_config(algo="chaining", slots=4)
    names = declare_until(cfg, lambda ev, r: "collision" in _kinds(ev), prefix="var")
    ops = [D(n) for n in names] + [L(names[-1]), L(names[0])]
    out.append(dict(
        id="collision", title="2. Bucket collision", cfg=cfg, ops=ops,
        claim="The last declaration hashes to a bucket that already holds an entry, so the chain grows.",
        verify=lambda r: _has(r, "collision") and r["counters"]["collisions"] >= 1
        and max(len(b) for b in r["steps"][-1]["after"]["buckets"]) >= 2))

    # 3 ---------------------------------------------------------------
    cfg = default_config(algo="cuckoo", slots=11)
    names = declare_until(cfg, lambda ev, r: r == INS_OK and "kick" in _kinds(ev), prefix="k")
    ops = [D(n) for n in names] + [L(n) for n in names[-3:]]
    out.append(dict(
        id="cuckoo_relocation", title="3. Cuckoo relocation", cfg=cfg, ops=ops,
        claim="Both candidate slots of the last declared key are occupied; an existing key is evicted "
              "to its other slot and every key stays findable.",
        verify=lambda r: r["counters"]["kicks"] >= 1 and r["stats"]["declare_fail"] == 0
        and r["stats"]["lookup_hits"] == 3 and "kick" in _kinds(_events_of(r)[-1]["events"])))

    # 4 ---------------------------------------------------------------
    cfg = default_config(algo="svc_bfs", slots=16, slots_per_bucket=2, stash_cap=4)
    names = declare_until(cfg, lambda ev, r: r == INS_OK and "bfs_path" in _kinds(ev), prefix="s")
    ops = [D(n) for n in names] + [L(n) for n in names[-3:]]
    out.append(dict(
        id="bfs_success", title="4. Successful BFS relocation", cfg=cfg, ops=ops,
        claim="Both candidate buckets are full; the bounded BFS finds a bucket with a free slot, "
              "entries move back along the path and the new key is stored without using the stash.",
        verify=lambda r: r["counters"]["bfs_found"] >= 1 and r["counters"]["stash_inserts"] == 0
        and {"bfs_path", "move", "place"} <= _kinds(_events_of(r)[-1]["events"])
        and r["stats"]["lookup_hits"] == 3))

    # 5 ---------------------------------------------------------------
    cfg = default_config(algo="svc_bfs", slots=8, slots_per_bucket=2, stash_cap=4, bfs_depth=1, bfs_queue=3)
    names = declare_until(cfg, lambda ev, r: r == INS_OK and {"bfs_exhausted", "stash"} <= _kinds(ev), prefix="q")
    ops = [D(n) for n in names] + [L(names[-1])]
    out.append(dict(
        id="bfs_fallback", title="5. BFS search exhaustion and fallback", cfg=cfg, ops=ops,
        claim="With a very small search budget (depth 1, 3 nodes) the BFS finds no free bucket; "
              "the fallback stores the key in the stash, where the lookup finds it.",
        verify=lambda r: r["counters"]["bfs_exhausted"] >= 1 and r["counters"]["fallbacks"] >= 1
        and r["counters"]["stash_inserts"] >= 1 and r["stats"]["lookup_hits"] == 1
        and {"bfs_exhausted", "fallback", "stash"} <= _kinds(_events_of(r)[-1]["events"])))

    # 6 ---------------------------------------------------------------
    cfg = default_config(algo="svc", slots=8, slots_per_bucket=2, stash_cap=2, max_kicks=4)
    names = declare_until(cfg, lambda ev, r: r == INS_FAIL, prefix="o")
    ops = [D(n) for n in names] + [L(n) for n in names[:-1]] + [L(names[-1])]
    out.append(dict(
        id="stash_overflow", title="6. Stash insertion and overflow", cfg=cfg, ops=ops,
        claim="The stash (capacity 2) fills up; the last declaration finds no place, all its swaps are "
              "undone and it is reported as failed. Every earlier key is still found; the failed key is not.",
        verify=lambda r: r["counters"]["stash_peak"] == 2 and r["stats"]["declare_fail"] == 1
        and r["counters"]["rollbacks"] == 1 and r["stats"]["lookup_hits"] == r["stats"]["lookups"] - 1
        and _events_of(r)[-1]["before"] == _events_of(r)[-1]["after"]))

    # 7 ---------------------------------------------------------------
    cfg = default_config(algo="svc", slots=16)
    out.append(dict(
        id="shadowing", title="7. Variable shadowing", cfg=cfg, c_source=SHADOW_C,
        claim="Three declarations of 'count' in three scopes coexist; the three uses resolve to "
              "scope 1, scope 2 and scope 1 again.",
        verify=lambda r: [s["result"] for s in _events_of(r, "LOOKUP")] == [1, 2, 1]
        and r["stats"]["lookup_mismatches"] == 0))

    # 8 ---------------------------------------------------------------
    cfg = default_config(algo="hopscotch", slots=32, hop=8)
    out.append(dict(
        id="nested", title="8. Nested scope entry and exit", cfg=cfg, c_source=NESTED_C,
        claim="Scopes open to depth 4 (function, for, block, if-block); each EXIT_SCOPE erases exactly "
              "the declarations of that scope and only the three global symbols remain at the end.",
        verify=lambda r: r["max_depth"] >= 4 and r["final_live"] == 3 and _has(r, "erase")
        and r["stats"]["enters"] == r["stats"]["exits"] and r["stats"]["lookup_mismatches"] == 0))

    # 9 ---------------------------------------------------------------
    cfg = default_config(algo="chaining", slots=16)
    ops, _ = synthetic.generate(dict(n_ops=240, n_identifiers=40, distribution="zipf", zipf_s=1.4,
                                     nested=False, lookup_ratio=0.8, seed=5))
    out.append(dict(
        id="skewed", title="9. Skewed identifier distribution", cfg=cfg, ops=ops,
        claim="A Zipf(1.4) workload: the most frequent identifier is used at least five times as often "
              "as an average identifier.",
        verify=lambda r, ops=ops: (lambda p: p["top_identifiers"][0][1]
                                   >= 5 * (p["counts"]["DECLARE"] + p["counts"]["LOOKUP"]) / p["distinct_identifiers"])(
            trace_profile(ops))))

    # 10 --------------------------------------------------------------
    cfg = default_config(algo="hopscotch", slots=40, hop=8)
    ops = [D("sym%d" % i) for i in range(38)] + [L("sym%d" % i) for i in (0, 19, 37)]
    out.append(dict(
        id="stress", title="10. High-load stress", cfg=cfg, ops=ops,
        claim="38 declarations are sent to a 40-slot table (load factor 0.95 if all fit). The run ends "
              "with a load factor of at least 0.85 or with reported insertion failures.",
        verify=lambda r: r["final_live"] / r["final_slots"] >= 0.85 or r["stats"]["declare_fail"] > 0))
    return out


def scenario_ops(sc):
    """Operations of a scenario and, for C scenarios, the extraction warnings."""
    if "c_source" in sc:
        ops, _, warnings = c_extract.extract_from_text(sc["c_source"])
        return ops, warnings
    return sc["ops"], []


def run_scenario(sc, algo=None):
    cfg = dict(sc["cfg"])
    if algo:
        cfg["algo"] = algo
    ops, _ = scenario_ops(sc)
    return run_trace(ops, cfg, grow=False, record=True)
