"""The Python engine and the native C++ engine must agree exactly: same table layout,
same counters, same per-operation results. Skipped when no native binary is built."""
import os

import pytest

from benchmarks import run_benchmarks as rb
from dashboard import data_loader, scenarios
from dashboard import symbol_table_engine as E
from workloads.generators import synthetic

RUNNERS = rb.available_runners()
pytestmark = pytest.mark.skipif(not RUNNERS, reason="native benchmark binary not built")


def native(ops, cfg, grow):
    os.makedirs(data_loader.TMP, exist_ok=True)
    with open(os.path.join(data_loader.TMP, "parity.trace"), "w", newline="\n") as f:
        f.write(E.format_trace(ops))
    args = ["--trace", "results/tmp/parity.trace", "--algo", cfg["algo"], "--hash", cfg["hash"],
            "--slots", str(cfg["slots"]), "--grow", str(int(grow)), "--reps", "1", "--warmup", "0", "--min-ms", "0",
            "--spb", str(cfg["slots_per_bucket"]), "--stash", str(cfg["stash_cap"]), "--max-kicks", str(cfg["max_kicks"]),
            "--bfs-depth", str(cfg["bfs_depth"]), "--bfs-queue", str(cfg["bfs_queue"]), "--hop", str(cfg["hop"]),
            "--dump-table", "results/tmp/parity.layout"]
    res = rb.run_exe(RUNNERS[0], args, timeout=300)
    with open(os.path.join(data_loader.TMP, "parity.layout")) as f:
        res["layout"] = f.read()
    return res


def assert_same(ops, cfg, grow=False):
    py = E.run_trace(ops, cfg, grow=grow, record=False)
    cpp = native(ops, cfg, grow)
    assert cpp["counters"] == py["counters"]
    assert cpp["layout"] == py["layout"]
    assert cpp["result_hash"] == py["result_hash"]
    for k in ("declare_ok", "declare_dup", "declare_fail", "lookup_hits", "lookup_mismatches"):
        assert cpp[k] == py["stats"][k], k
    assert (cpp["peak_live"], cpp["rebuilds"], cpp["final_slots"], cpp["invalid_ops"], cpp["max_depth"]) == (
        py["peak_live"], py["rebuilds"], py["final_slots"], py["invalid_ops"], py["max_depth"])


@pytest.mark.parametrize("sc", scenarios.build(), ids=lambda s: s["id"])
def test_scenarios_match_native(sc):
    ops, _ = scenarios.scenario_ops(sc)
    assert_same(ops, sc["cfg"])


WORKLOAD, _ = synthetic.generate(dict(n_ops=4000, n_identifiers=300, distribution="zipf", zipf_s=1.0, max_depth=6,
                                      p_scope=0.12, lookup_ratio=0.55, shadow_prob=0.5, seed=77))


@pytest.mark.parametrize("algo", list(E.ALGORITHMS))
@pytest.mark.parametrize("hash_mode", ["scope", "standard"])
def test_tight_fixed_table_matches_native(algo, hash_mode):
    # small table, no rebuilds: exercises kicks, BFS, stash, rollbacks and failed insertions
    assert_same(WORKLOAD, E.default_config(algo=algo, slots=96, hash=hash_mode, hop=8, stash_cap=4, max_kicks=8))


@pytest.mark.parametrize("algo", list(E.ALGORITHMS))
def test_rebuilding_table_matches_native(algo):
    assert_same(WORKLOAD, E.default_config(algo=algo, slots=16, hop=8), grow=True)


def test_real_trace_matches_native():
    ops = data_loader.load_ops("cjson_nested")
    for algo in E.ALGORITHMS:
        assert_same(ops, E.default_config(algo=algo, slots=345), grow=True)


def test_lab_native_check_helper_agrees():
    # the function behind the lab's "Compare with native C++" button
    sc = next(s for s in scenarios.build() if s["id"] == "bfs_success")
    ops, _ = scenarios.scenario_ops(sc)
    res, why = data_loader.native_check(ops, sc["cfg"])
    assert res is not None, why
    py = E.run_trace(ops, sc["cfg"])
    assert res["layout"] == py["layout"] and res["counters"] == py["counters"] and res["result_hash"] == py["result_hash"]
