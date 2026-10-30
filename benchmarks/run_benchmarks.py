"""Run the native benchmark over experiment configurations and store raw and summary results.

    python benchmarks/run_benchmarks.py                      # all experiments in experiments.json
    python benchmarks/run_benchmarks.py --experiment B_hash_function
    python benchmarks/run_benchmarks.py --runner wsl         # use the Linux binary through WSL (Windows hosts)
    python benchmarks/run_benchmarks.py --reps 3 --label quick

Outputs
    results/raw/<run_id>/<experiment>__<dataset>__<algo>__<hash>.json   one file per configuration
    results/raw/<run_id>/run_meta.json                                  environment and settings
    results/summaries/<run_id>.csv                                      one row per configuration
    results/summaries/latest.json                                       points to the newest full run
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import os
import platform
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from benchmarks.aggregate import summary_row  # noqa: E402

RAW = os.path.join(ROOT, "results", "raw")
SUMMARIES = os.path.join(ROOT, "results", "summaries")
META = os.path.join(ROOT, "workloads", "metadata")
PIN_CORE = "2"
MIN_MS = "50"
PARAMS = ["slots_per_bucket", "stash_cap", "max_kicks", "bfs_depth", "bfs_queue", "hop"]
FLAGS = {"slots_per_bucket": "--spb", "stash_cap": "--stash", "max_kicks": "--max-kicks",
         "bfs_depth": "--bfs-depth", "bfs_queue": "--bfs-queue", "hop": "--hop"}


def to_wsl(path):
    path = os.path.abspath(path).replace("\\", "/")
    return "/mnt/%s%s" % (path[0].lower(), path[2:]) if len(path) > 1 and path[1] == ":" else path


def available_runners():
    """Which ways of running the native benchmark exist on this machine."""
    out = []
    if os.name == "nt" and os.path.exists(os.path.join(ROOT, "build", "colliscope_bench")):
        try:
            if subprocess.run(["wsl.exe", "-e", "true"], capture_output=True, timeout=30).returncode == 0:
                out.append("wsl")   # preferred on Windows: the Linux build has a nanosecond clock
        except Exception:
            pass
    exe = os.path.join(ROOT, "build", "colliscope_bench" + (".exe" if os.name == "nt" else ""))
    if os.path.exists(exe):
        out.append("native")
    return out


def command(runner, args):
    """Full command line for the benchmark. Paths in args must be repo-relative."""
    if runner == "wsl":
        # pinned to one core so the scheduler cannot move the process between cores mid-run
        return ["wsl.exe", "--cd", ROOT, "-e", "taskset", "-c", PIN_CORE, "./build/colliscope_bench"] + args
    exe = os.path.join(ROOT, "build", "colliscope_bench" + (".exe" if os.name == "nt" else ""))
    return [exe] + args


def run_exe(runner, args, timeout=900):
    p = subprocess.run(command(runner, args), capture_output=True, text=True, cwd=ROOT, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError("benchmark failed (%d): %s" % (p.returncode, p.stderr.strip() or p.stdout.strip()))
    return json.loads(p.stdout)


def compiler_info(runner):
    try:
        cmd = ["wsl.exe", "-e", "g++", "--version"] if runner == "wsl" else ["g++", "--version"]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.splitlines()[0]
    except Exception:
        return "unknown"


def host_info(runner):
    info = {"python": platform.python_version(), "host_os": platform.platform(),
            "machine": platform.machine(), "processor": platform.processor()}
    if runner == "wsl":
        try:
            info["benchmark_os"] = subprocess.run(["wsl.exe", "-e", "uname", "-sr"], capture_output=True,
                                                  text=True, timeout=30).stdout.strip() + " (WSL 2)"
            cpu = subprocess.run(["wsl.exe", "-e", "grep", "-m1", "model name", "/proc/cpuinfo"],
                                 capture_output=True, text=True, timeout=30).stdout
            info["cpu"] = cpu.split(":", 1)[1].strip() if ":" in cpu else ""
        except Exception:
            pass
    else:
        info["benchmark_os"] = platform.platform()
    return info


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT,
                              timeout=30).stdout.strip() or None
    except Exception:
        return None


def load_datasets():
    out = {}
    for fn in sorted(os.listdir(META)):
        if fn.endswith(".json"):
            with open(os.path.join(META, fn)) as f:
                m = json.load(f)
            out[m["name"]] = m
    return out


def validate(cfg, datasets):
    """Problems with one configuration (empty list when it can run)."""
    bad = []
    if cfg["dataset"] not in datasets:
        bad.append("unknown dataset %r" % cfg["dataset"])
    if cfg["algo"] not in ("chaining", "cuckoo", "svc", "svc_bfs", "hopscotch"):
        bad.append("unknown algorithm %r" % cfg["algo"])
    if cfg["hash"] not in ("standard", "scope"):
        bad.append("unknown hash %r" % cfg["hash"])
    if not 0.05 <= float(cfg["load"]) <= 1.0:
        bad.append("load factor must be between 0.05 and 1.0")
    if not 1 <= int(cfg["reps"]) <= 200:
        bad.append("repetitions must be between 1 and 200")
    if not 0 <= int(cfg["warmup"]) <= 50:
        bad.append("warm-up runs must be between 0 and 50")
    if int(cfg["slots_per_bucket"]) < 1 or int(cfg["stash_cap"]) < 0 or int(cfg["max_kicks"]) < 1:
        bad.append("slots per bucket >= 1, stash >= 0 and max kicks >= 1 are required")
    if int(cfg["bfs_depth"]) < 1 or int(cfg["bfs_queue"]) < 2:
        bad.append("BFS depth >= 1 and BFS queue >= 2 are required")
    if not 1 <= int(cfg["hop"]) <= 32:
        bad.append("hopscotch H must be between 1 and 32")
    return bad


def expand(spec, only=None, overrides=None):
    """Turn experiments.json into a flat list of configurations."""
    datasets = load_datasets()
    configs = []
    for exp in spec["experiments"]:
        if only and exp["name"] not in only:
            continue
        names = sorted(datasets) if exp["datasets"] == "all" else exp["datasets"]
        for d in names:
            for algo in exp["algos"]:
                for h in exp["hashes"]:
                    cfg = dict(spec["defaults"])
                    cfg.update({"experiment": exp["name"], "dataset": d, "algo": algo, "hash": h,
                                "load": exp["load"], "grow": exp["grow"]})
                    cfg.update(overrides or {})
                    configs.append(cfg)
    return configs


def run(configs, runner, label="run", progress=None, set_latest=False, spec=None):
    """Execute configurations, write raw files and the summary CSV, return (run_id, rows)."""
    datasets = load_datasets()
    for cfg in configs:
        bad = validate(cfg, datasets)
        if bad:
            raise ValueError("%s/%s/%s: %s" % (cfg.get("experiment"), cfg.get("dataset"), cfg.get("algo"), "; ".join(bad)))
    stamp = datetime.datetime.now(datetime.timezone.utc)
    run_id = stamp.strftime("%Y%m%d-%H%M%S") + "-" + label
    raw_dir = os.path.join(RAW, run_id)
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(SUMMARIES, exist_ok=True)
    meta = {"run_id": run_id, "timestamp_utc": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"), "runner": runner,
            "compiler": compiler_info(runner), "build_flags": "-std=c++14 -O2",
            "cpu_pinning": ("taskset -c " + PIN_CORE) if runner == "wsl" else "none", "host": host_info(runner),
            "git_commit_at_run": git_commit(), "configurations": len(configs),
            "experiments": spec["experiments"] if spec else None, "commands": []}
    rows = []
    for k, cfg in enumerate(configs):
        d = datasets[cfg["dataset"]]
        args = ["--trace", d["trace_path"], "--algo", cfg["algo"], "--hash", cfg["hash"],
                "--load", str(cfg["load"]), "--grow", str(int(cfg["grow"])),
                "--reps", str(int(cfg["reps"])), "--warmup", str(int(cfg["warmup"])), "--min-ms", MIN_MS]
        for p in PARAMS:
            args += [FLAGS[p], str(int(cfg[p]))]
        if progress:
            progress(k, len(configs), cfg)
        result = run_exe(runner, args)
        result.update({"run_id": run_id, "experiment": cfg["experiment"], "dataset": cfg["dataset"],
                       "dataset_kind": d["kind"], "trace_sha256": d["sha256"],
                       "command": "colliscope_bench " + " ".join(args)})
        name = "%s__%s__%s__%s.json" % (cfg["experiment"], cfg["dataset"], cfg["algo"], cfg["hash"])
        with open(os.path.join(raw_dir, name), "w", newline="\n") as f:
            json.dump(result, f)
        meta["commands"].append(result["command"])
        rows.append(summary_row(result))
    if progress:
        progress(len(configs), len(configs), None)
    with open(os.path.join(raw_dir, "run_meta.json"), "w", newline="\n") as f:
        json.dump(meta, f, indent=1)
    csv_path = os.path.join(SUMMARIES, run_id + ".csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    if set_latest:
        with open(os.path.join(SUMMARIES, "latest.json"), "w", newline="\n") as f:
            json.dump({"run_id": run_id, "summary": "results/summaries/%s.csv" % run_id,
                       "raw": "results/raw/%s" % run_id}, f, indent=1)
    return run_id, rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--experiment", action="append", help="run only this experiment (repeatable)")
    ap.add_argument("--runner", choices=["native", "wsl"], help="default: native if built, else wsl")
    ap.add_argument("--reps", type=int)
    ap.add_argument("--warmup", type=int)
    ap.add_argument("--label", default="full")
    args = ap.parse_args()
    runners = available_runners()
    runner = args.runner or (runners[0] if runners else None)
    if runner not in runners:
        raise SystemExit("no benchmark binary for runner %r; run ./build.sh first (found: %s)" % (runner, runners))
    with open(os.path.join(ROOT, "benchmarks", "experiments.json")) as f:
        spec = json.load(f)
    overrides = {k: v for k, v in (("reps", args.reps), ("warmup", args.warmup)) if v is not None}
    configs = expand(spec, args.experiment, overrides)

    def progress(k, n, cfg):
        if cfg:
            print("[%3d/%d] %-16s %-18s %-10s %s" % (k + 1, n, cfg["experiment"], cfg["dataset"], cfg["algo"], cfg["hash"]), flush=True)

    full = not args.experiment and args.reps is None
    run_id, rows = run(configs, runner, args.label, progress, set_latest=full, spec=spec)
    print("run id:", run_id)
    print("raw:    results/raw/%s/" % run_id)
    print("summary: results/summaries/%s.csv (%d rows)" % (run_id, len(rows)))


if __name__ == "__main__":
    main()
