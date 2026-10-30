# Architecture

## Layers

```
 trace file ──► scope layer ──► hash function ──► one of five tables
 (operations)   ScopedTable     FNV-1a             chaining / cuckoo / svc / svc_bfs / hopscotch
```

1. **Trace.** A text file of `DECLARE`, `LOOKUP`, `ENTER_SCOPE`, `EXIT_SCOPE` lines. It is the only
   input format, shared by the generators, both engines, the benchmark and the dashboard.
2. **Scope layer** (`ScopedTable`). Keeps the stack of open scope ids and, per open scope, the list of
   names it declared. It turns trace operations into table calls:
   * `DECLARE name` → `insert(name, current_scope, symbol_id)`
   * `LOOKUP name` → `find(name, scope)` for each open scope, innermost first, until found
   * `EXIT_SCOPE` → `erase(name, scope)` for every declaration of the closing scope
   It also owns the optional rebuild policy (double the table and re-insert when an insertion fails).
3. **Hash function.** 64-bit FNV-1a over the identifier (*standard*) or over the identifier followed by
   the 4 bytes of the scope id (*scope-aware*). The second hash of the two-choice tables is a fixed
   64-bit mixing function of the first.
4. **Tables.** Each implements `insert`, `find`, `erase`, `size`, `main_slots`, `est_bytes`, `dump`,
   `occupancy_hist` and updates one shared `Counters` structure.

Lexical name resolution lives entirely in layer 2 and collision resolution entirely in layer 4. Two
declarations with the same spelling in different scopes are different keys; whether they *collide*
depends on the hash mode and the table.

## Two engines, one behaviour

| | C++ (`src/`, `benchmarks/bench_main.cpp`) | Python (`dashboard/symbol_table_engine.py`) |
|---|---|---|
| Purpose | measurement | explanation |
| Output | counters, correctness, timings (JSON) | per-operation events and table snapshots |
| Used by | benchmark runner, workbench, results pages | lab, comparison (counters), scope explorer |

The Python engine follows the C++ code statement by statement. `tests/python/test_parity.py` replays 30
trace/configuration pairs (26 tests) in both and requires identical table layout, identical values of all 18
counters and identical per-operation results. The lab's *Compare with native C++* button performs the
same check on whatever is currently loaded.

## Data flow

```
workloads/generators/synthetic.py ─┐
workloads/generators/c_extract.py ─┼─► workloads/traces/*.trace + workloads/metadata/*.json
workloads/generators/build_all.py ─┘                 │
                                                     ├─► build/colliscope_bench ─► JSON on stdout
                                                     │        │
                                                     │   benchmarks/run_benchmarks.py + aggregate.py
                                                     │        │
                                                     │   results/raw/<run>/*.json   (unchanged benchmark output + run fields)
                                                     │   results/raw/<run>/run_meta.json
                                                     │   results/summaries/<run>.csv (medians and spread)
                                                     │        │
                                                     └─► dashboard/data_loader.py ─► dashboard/views/*
```

## Directory map

```
src/common/table.hpp          hashing, Entry, Counters, Config, HashTable interface
src/common/scoped_table.hpp   trace loader, table factory, ScopedTable, ReferenceModel
src/chaining|cuckoo|svc_hash|hopscotch/   one header per table family
benchmarks/bench_main.cpp     native benchmark and trace runner
benchmarks/run_benchmarks.py  experiment expansion, execution, storage
benchmarks/aggregate.py       medians, quartiles, CV, CSV row
benchmarks/experiments.json   the three experiments
workloads/generators/         synthetic generator, C extractor, dataset builder
workloads/sources/            pinned cJSON files used for extraction
dashboard/app.py              page router
dashboard/views/              one module per page
dashboard/components/         table rendering, scope tree, charts, CSS
dashboard/scenarios.py        ten lab scenarios with verifiable claims
dashboard/metric_catalog.py   metric and algorithm → source references
tests/cpp/test_main.cpp       C++ unit tests
tests/python/                 pytest suites
tools/run_all_tests.py        runs every suite, writes results/test_status.json
```

## Design decisions

* **Header-only C++14.** The same sources build with g++ 11 on Linux and MinGW g++ 6.3 on Windows.
* **Virtual `HashTable` interface.** All tables pay the same call overhead; the benchmark loop is one
  code path for every table.
* **Counters always on.** They cost a few increments per operation, equally for all tables, and make
  the timed binary and the checked binary the same program.
* **Correctness by an independent model.** `ReferenceModel` (a map from identifier to a stack of scope
  ids) shares no code with the tables. Every benchmark configuration is first replayed against it.
* **No hidden state in the dashboard.** Pages either run the Python engine on the visible input or read
  result files through `data_loader.py`.
