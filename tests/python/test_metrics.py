"""Metric aggregation, serialisation, benchmark configuration, and source traceability."""
import csv
import io
import json
import os

import pytest

from benchmarks import aggregate, run_benchmarks as rb
from dashboard import data_loader, metric_catalog


def test_quantile_and_summary():
    v = [5.0, 1.0, 3.0, 2.0, 4.0]
    assert aggregate.quantile(v, 0.5) == 3.0
    assert aggregate.quantile(v, 0.25) == 2.0 and aggregate.quantile(v, 0.75) == 4.0
    assert aggregate.quantile([1.0, 2.0], 0.5) == 1.5
    s = aggregate.summarize(v)
    assert (s["n"], s["median"], s["min"], s["max"], s["iqr"]) == (5, 3.0, 1.0, 5.0, 2.0)
    assert abs(s["cv_percent"] - 52.7046) < 1e-3                   # sample sd 1.5811 / mean 3
    assert aggregate.summarize([7.0])["cv_percent"] == 0.0
    assert aggregate.summarize([])["n"] == 0


def fake_result(reps=10, fail=0):
    raw = {m: [float(i + 1) for i in range(reps)] for m in aggregate.RAW_METRICS}
    counters = {k: 0 for k in ["inserts", "insert_fail", "duplicates", "finds", "find_hits", "probes", "collisions",
                               "kicks", "cycles", "rollbacks", "bfs_searches", "bfs_found", "bfs_exhausted", "bfs_nodes",
                               "fallbacks", "stash_inserts", "stash_peak", "erases"]}
    counters.update(finds=200, probes=300)
    return {"algo": "svc", "hash": "scope", "ops": 100, "declares": 40, "lookups": 60, "reps": reps, "warmup": 2,
            "target_load": 0.5, "grow": 1, "requested_slots": 81, "final_slots": 84, "peak_live": 40,
            "peak_load_factor": 40 / 84, "max_depth": 3, "rebuilds": 0, "declare_fail": fail, "lookup_mismatches": fail,
            "est_table_bytes_final": 1234, "peak_rss_kb": 4000, "clock_read_ns": 30, "counters": counters,
            "occupancy_hist_at_peak": [10, 5, 3], "raw": raw}


def test_summary_row_and_csv_round_trip():
    row = aggregate.summary_row(fake_result())
    assert row["throughput_ops_s_median"] == 5.5 and row["lookup_p99_ns_min"] == 1.0 and row["lookup_p99_ns_max"] == 10.0
    assert row["probes_per_find"] == 1.5 and row["max_bucket_occupancy_at_peak"] == 2
    assert row["correct"] == 1 and row["preliminary"] == 0 and row["timing_reliable"] == 1
    assert aggregate.summary_row(fake_result(reps=3))["preliminary"] == 1
    assert aggregate.summary_row(fake_result(fail=2))["correct"] == 0
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(row))
    w.writeheader()
    w.writerow(row)
    back = next(csv.DictReader(io.StringIO(buf.getvalue())))
    assert float(back["throughput_ops_s_median"]) == 5.5 and back["algo"] == "svc"
    assert json.loads(json.dumps(fake_result()))["raw"]["insert_p50_ns"][0] == 1.0


def test_experiment_expansion_and_validation():
    with open(os.path.join(data_loader.ROOT, "benchmarks", "experiments.json")) as f:
        spec = json.load(f)
    configs = rb.expand(spec)
    ds = data_loader.datasets()
    assert len(configs) == 17 * 5 + 4 * 5 + 17 * 2
    assert all(rb.validate(c, ds) == [] for c in configs)
    b = [c for c in configs if c["experiment"] == "B_hash_function"]
    assert {c["algo"] for c in b} == {"chaining"} and {c["hash"] for c in b} == {"standard", "scope"}
    fixed = {json.dumps({k: v for k, v in c.items() if k not in ("hash", "dataset")}, sort_keys=True) for c in b}
    assert len(fixed) == 1                                          # nothing but the hash (and dataset) varies
    bad = dict(configs[0], dataset="nope", algo="x", hash="y", load=2, reps=0, hop=99, bfs_queue=1)
    assert len(rb.validate(bad, ds)) >= 6
    with pytest.raises(ValueError):
        rb.run([bad], "native")


def test_every_source_reference_resolves():
    refs = metric_catalog.all_references()
    assert len(refs) > 30
    missing = [(p, n) for p, n in refs if metric_catalog.resolve(p, n) is None]
    assert missing == []
    assert {a["key"] for a in metric_catalog.ALGORITHMS} == set(data_loader.ALGO_ORDER)


@pytest.mark.skipif(data_loader.latest_run_id() is None, reason="no stored benchmark run")
def test_stored_results_are_consistent():
    rid = data_loader.latest_run_id()
    df = data_loader.summary(rid)
    assert len(df) == 139
    for _, r in df.iterrows():
        raw = data_loader.raw_result(rid, r["experiment"], r["dataset"], r["algo"], r["hash"])
        assert raw is not None
        assert len(raw["raw"]["throughput_ops_s"]) == raw["reps"] == r["reps"]
        assert abs(aggregate.summarize(raw["raw"]["throughput_ops_s"])["median"] - r["throughput_ops_s_median"]) < 1e-6 * r["throughput_ops_s_median"]
        assert raw["trace_sha256"] == data_loader.datasets()[r["dataset"]]["sha256"]
        assert raw["peak_live"] == raw["ref_peak_live"] or raw["declare_fail"] > 0
    grown = df[df["grow"] == 1]
    assert (grown["declare_fail"] == 0).all() and (grown["lookup_mismatches"] == 0).all()
