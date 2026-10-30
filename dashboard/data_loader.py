"""File access for the dashboard: datasets, benchmark results, test status, native checks.

Nothing in the dashboard shows a measured number that does not come through this module.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from benchmarks import run_benchmarks  # noqa: E402
from dashboard.symbol_table_engine import format_trace, parse_trace  # noqa: E402

META = os.path.join(ROOT, "workloads", "metadata")
SUMMARIES = os.path.join(ROOT, "results", "summaries")
RAW = os.path.join(ROOT, "results", "raw")
TMP = os.path.join(ROOT, "results", "tmp")

ALGO_ORDER = ["chaining", "cuckoo", "svc", "svc_bfs", "hopscotch"]
ALGO_LABEL = {"chaining": "Chaining", "cuckoo": "Cuckoo", "svc": "SVC cyclic", "svc_bfs": "SVC BFS",
              "hopscotch": "Hopscotch"}
ALGO_COLOR = {"chaining": "#0284c7", "cuckoo": "#d97706", "svc": "#16a34a", "svc_bfs": "#9333ea",
              "hopscotch": "#e11d48"}


def datasets():
    out = {}
    if os.path.isdir(META):
        for fn in sorted(os.listdir(META)):
            if fn.endswith(".json"):
                with open(os.path.join(META, fn)) as f:
                    m = json.load(f)
                out[m["name"]] = m
    return out


def trace_text(name):
    with open(os.path.join(ROOT, datasets()[name]["trace_path"])) as f:
        return f.read()


def load_ops(name):
    return parse_trace(trace_text(name))


def run_ids():
    if not os.path.isdir(SUMMARIES):
        return []
    return sorted((f[:-4] for f in os.listdir(SUMMARIES) if f.endswith(".csv")), reverse=True)


def latest_run_id():
    path = os.path.join(SUMMARIES, "latest.json")
    if os.path.exists(path):
        with open(path) as f:
            rid = json.load(f)["run_id"]
        if os.path.exists(os.path.join(SUMMARIES, rid + ".csv")):
            return rid
    return None


def summary(run_id):
    return pd.read_csv(os.path.join(SUMMARIES, run_id + ".csv"))


def run_meta(run_id):
    path = os.path.join(RAW, run_id, "run_meta.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def raw_result(run_id, experiment, dataset, algo, hash_name):
    path = os.path.join(RAW, run_id, "%s__%s__%s__%s.json" % (experiment, dataset, algo, hash_name))
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def test_status():
    path = os.path.join(ROOT, "results", "test_status.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def native_check(ops, cfg):
    """Replay ops in the native C++ engine with the same configuration and return its
    counters, result hash and table layout, or (None, reason) when no binary is available."""
    runners = run_benchmarks.available_runners()
    if not runners:
        return None, "no native benchmark binary found (run ./build.sh)"
    os.makedirs(TMP, exist_ok=True)
    trace = os.path.join(TMP, "lab.trace")
    with open(trace, "w", newline="\n") as f:
        f.write(format_trace(ops))
    args = ["--trace", "results/tmp/lab.trace", "--algo", cfg["algo"], "--hash", cfg["hash"],
            "--slots", str(int(cfg["slots"])), "--grow", "0", "--reps", "1", "--warmup", "0", "--min-ms", "0",
            "--spb", str(int(cfg["slots_per_bucket"])), "--stash", str(int(cfg["stash_cap"])),
            "--max-kicks", str(int(cfg["max_kicks"])), "--bfs-depth", str(int(cfg["bfs_depth"])),
            "--bfs-queue", str(int(cfg["bfs_queue"])), "--hop", str(int(cfg["hop"])),
            "--dump-table", "results/tmp/lab.layout"]
    try:
        res = run_benchmarks.run_exe(runners[0], args, timeout=120)
    except (RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
        return None, str(exc)
    with open(os.path.join(TMP, "lab.layout")) as f:
        res["layout"] = f.read()
    res["runner"] = runners[0]
    return res, ""
