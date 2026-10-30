"""Aggregation of repeated benchmark measurements. No timing happens here."""
from __future__ import annotations

import math

RAW_METRICS = ["throughput_ops_s", "insert_mean_ns", "insert_p50_ns", "insert_p95_ns", "insert_p99_ns",
               "lookup_mean_ns", "lookup_p50_ns", "lookup_p95_ns", "lookup_p99_ns"]


def quantile(values, q):
    """Linear-interpolation quantile (the same rule as numpy's default)."""
    v = sorted(values)
    if not v:
        return float("nan")
    pos = q * (len(v) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def summarize(values):
    """Median and spread of one metric over the measured repetitions."""
    n = len(values)
    if n == 0:
        return {"n": 0, "median": float("nan"), "min": float("nan"), "max": float("nan"),
                "q1": float("nan"), "q3": float("nan"), "iqr": float("nan"), "cv_percent": float("nan")}
    mean = sum(values) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in values) / (n - 1)) if n > 1 else 0.0
    q1, q3 = quantile(values, 0.25), quantile(values, 0.75)
    return {"n": n, "median": quantile(values, 0.5), "min": min(values), "max": max(values),
            "q1": q1, "q3": q3, "iqr": q3 - q1, "cv_percent": (100.0 * sd / mean) if mean else 0.0}


def summary_row(result):
    """Flatten one raw result (the JSON printed by colliscope_bench plus run fields) into a CSV row."""
    c = result["counters"]
    row = {
        "run_id": result.get("run_id", ""), "experiment": result.get("experiment", ""),
        "dataset": result.get("dataset", ""), "dataset_kind": result.get("dataset_kind", ""),
        "algo": result["algo"], "hash": result["hash"], "ops": result["ops"],
        "declares": result["declares"], "lookups": result["lookups"], "reps": result["reps"],
        "warmup": result["warmup"], "target_load": result["target_load"], "grow": result["grow"],
        "requested_slots": result["requested_slots"], "final_slots": result["final_slots"],
        "peak_live": result["peak_live"], "peak_load_factor": result["peak_load_factor"],
        "max_depth": result["max_depth"], "rebuilds": result["rebuilds"],
        "declare_fail": result["declare_fail"], "lookup_mismatches": result["lookup_mismatches"],
        "correct": int(result["lookup_mismatches"] == 0 and result["declare_fail"] == 0),
        "est_table_bytes_final": result["est_table_bytes_final"], "peak_rss_kb": result["peak_rss_kb"],
        "clock_read_ns": result["clock_read_ns"],
        # a steady clock that reads 0 ns apart cannot time single operations (seen with MinGW on Windows)
        "timing_reliable": int(result["clock_read_ns"] > 0),
        "probes_per_find": (c["probes"] / c["finds"]) if c["finds"] else 0.0,
        "preliminary": int(result["reps"] < 10),
    }
    for k, v in c.items():
        row[k] = v
    hist = result.get("occupancy_hist_at_peak", [])
    row["max_bucket_occupancy_at_peak"] = len(hist) - 1 if hist else 0
    for m in RAW_METRICS:
        s = summarize(result["raw"][m])
        row[m + "_median"] = s["median"]
        row[m + "_min"] = s["min"]
        row[m + "_max"] = s["max"]
        row[m + "_iqr"] = s["iqr"]
        row[m + "_cv_percent"] = s["cv_percent"]
    return row
