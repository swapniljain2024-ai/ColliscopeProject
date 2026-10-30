# ColliScope

**Performance Evaluation of Compiler's Symbol Table Implementation – Collision Resolution**

*Explore collisions. Visualize relocation. Measure performance.*

ColliScope implements five hash-table designs behind one lexical-scope layer, replays
symbol-table workloads on them, and shows what happened: step by step in an interactive
lab, and as measured numbers from a native C++ benchmark.

| Part | Where | What it is |
|---|---|---|
| C++ tables | `src/` | Chaining, standard cuckoo, SVC cuckoo (cyclic kick + stash), SVC cuckoo (bounded BFS), hopscotch. Header-only, C++14. |
| Native benchmark | `benchmarks/bench_main.cpp` | Replays a trace on one table; prints counters, correctness and per-repetition timings as JSON. |
| Benchmark runner | `benchmarks/run_benchmarks.py` | Runs the experiments in `benchmarks/experiments.json`, stores raw JSON and a summary CSV. |
| Python engine | `dashboard/symbol_table_engine.py` | The same five tables in Python, recording an event list per operation. Parity-tested against the C++ code. |
| Workloads | `workloads/` | 15 synthetic traces (seeded generator) and 2 traces extracted from cJSON v1.7.18 with pycparser. |
| Dashboard | `dashboard/` | Streamlit app with ten pages; the Interactive Symbol Table Lab is the main one. |
| Tests | `tests/` | C++ unit tests and pytest suites, including Python-versus-C++ parity and a headless run of every page. |
| Documents | `docs/` | Architecture, algorithms, data provenance, methodology, code review guide, verification report, demo guide. |

Two questions are kept apart:

* **Experiment A** – five table architectures, same workload, same slot budget, same hash.
* **Experiment B** – one table (chaining), standard FNV-1a versus scope-aware FNV-1a.

## Setup

Requirements: Python 3.10+, `g++` with C++14. On Windows, WSL with `g++` is recommended for
timing (see *Platform notes*).

```bash
pip install -r requirements.txt
./build.sh                                    # build/colliscope_bench and build/colliscope_tests
```

CMake is optional: `cmake -S . -B build && cmake --build build`.

## Use

```bash
# 1. datasets (already committed; this regenerates them identically)
python -m workloads.generators.build_all

# 2. tests: C++ unit tests + pytest; writes results/test_status.json
python tools/run_all_tests.py

# 3. benchmarks: all three experiments, 10 repetitions each
python benchmarks/run_benchmarks.py           # add --runner wsl on Windows
#    -> results/raw/<run_id>/*.json, results/summaries/<run_id>.csv, results/summaries/latest.json

# 4. dashboard
streamlit run dashboard/app.py
```

One trace on one table, by hand:

```bash
./build/colliscope_bench --trace workloads/traces/cjson_nested.trace --algo svc_bfs --hash scope --load 0.5
```

Options are listed at the top of `benchmarks/bench_main.cpp`.

## Trace format

One operation per line; `#` starts a comment.

```
DECLARE <identifier> [type] [source line]
LOOKUP  <identifier> [source line]
ENTER_SCOPE
EXIT_SCOPE
```

The table key is *(identifier, scope id)*. Scope 0 is global; each `ENTER_SCOPE` takes the
next id. `LOOKUP` searches the open scopes from the innermost outwards. `EXIT_SCOPE` erases
the declarations of the scope it closes.

## Platform notes

* The stored results were measured with the Linux build under WSL 2, pinned to one core.
* The Windows MinGW build passes all tests, but its `steady_clock` reads 0 ns between
  consecutive calls, so it cannot time single operations. The runner prefers WSL on Windows
  and marks rows from such a clock as `timing_reliable = 0`.
* Peak RSS is read from `/proc/self/status` and is 0 on non-Linux builds.

## What is not claimed

* No table is claimed to be best in general. Results are measurements of these
  implementations on these traces on one laptop; run-to-run spread is reported.
* "SVC" is the project's name for the multi-slot cuckoo table with a stash. The project brief
  gives no expansion of the acronym and none is invented here.
* The cJSON traces are a static walk of the parsed source, not a recording of a compiler.

See `docs/FINAL_VERIFICATION_REPORT.md` for what was verified, with numbers, and what remains open.
