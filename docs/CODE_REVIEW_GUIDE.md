# Code Review Guide: from a number on screen to the line that produced it

The dashboard page **Code & Metric Trace** shows this mapping live, with line numbers looked up in the
current files. `tests/python/test_metrics.py::test_every_source_reference_resolves` fails if a
reference in `dashboard/metric_catalog.py` no longer matches the source.

## Path of a measured number

```
table counter / timer         src/...hpp, benchmarks/bench_main.cpp
        │  JSON on stdout
benchmarks/run_benchmarks.py  run(): stores the JSON unchanged in results/raw/<run>/
        │
benchmarks/aggregate.py       summarize(), summary_row(): median, min, max, IQR, CV → CSV row
        │
dashboard/data_loader.py      summary(run_id), raw_result(...)
        │
dashboard/views/results.py    charts.grouped_bar(...): bar = *_median, whiskers = *_min, *_max
```

## Path of a step shown in the lab

```
dashboard/symbol_table_engine.py   table.insert/find/erase → self.emit(...) events
                                   run_trace(): per operation {before, after, events, counters}
dashboard/components/table_view.py highlights(events) → CSS classes; describe(event) → text
dashboard/views/lab.py             renders steps[pos-1]
```

`tests/python/test_scenarios.py::test_events_agree_with_counters_and_snapshots` checks, for every step
of every scenario, that the number of drawn events of each kind equals the change of the corresponding
counter and that a "stored" highlight points at the slot that really holds the key.

## Metric → source

| Metric | Computed in | Function / statement |
|---|---|---|
| Throughput | `benchmarks/bench_main.cpp` | block `(a) throughput` in `main` |
| Insert / lookup latency samples | `benchmarks/bench_main.cpp` | block `(b) latency` in `main` |
| Percentiles | `benchmarks/bench_main.cpp` | `pct()` |
| Median, IQR, CV across repetitions | `benchmarks/aggregate.py` | `summarize()`, `quantile()` |
| Collisions | each table header | `++c.collisions` in `insert` |
| Relocations | `cuckoo.hpp`, `svc.hpp`, `hopscotch.hpp` | `++c.kicks` |
| Cycles, rollbacks | `cuckoo.hpp`, `svc.hpp` | `++c.cycles`, `++c.rollbacks` |
| BFS counters | `src/svc_hash/svc.hpp` | `insert_bfs()` |
| Fallbacks, stash | `src/svc_hash/svc.hpp` | `insert_cyclic()`, `insert_bfs()`, `to_stash()` |
| Probes, finds | each table header | `find()` / `locate()` |
| Peak live symbols, rebuilds | `src/common/scoped_table.hpp` | `ScopedTable::declare()`, `rebuild()` |
| Peak load factor | `benchmarks/bench_main.cpp` | `peak_load_factor` in the JSON output |
| Estimated table bytes | each table header | `est_bytes()`; `string_heap()` in `table.hpp` |
| Peak RSS | `benchmarks/bench_main.cpp` | `peak_rss_kb()` |
| Failed declarations, lookup mismatches | `benchmarks/bench_main.cpp` | `run_checked()` |
| Reference results | `src/common/scoped_table.hpp` | `class ReferenceModel` |
| Occupancy histogram | each table header | `occupancy_hist()`, called in `run_checked()` at the peak |
| Dataset profile | `dashboard/symbol_table_engine.py` | `trace_profile()` |

## Algorithm → source

| Algorithm | C++ | Python |
|---|---|---|
| Separate chaining | `src/chaining/chaining.hpp` `ChainingTable` | `ChainingTable` |
| Standard cuckoo | `src/cuckoo/cuckoo.hpp` `CuckooTable` | `CuckooTable` |
| SVC cyclic kick + stash | `src/svc_hash/svc.hpp` `SvcTable::insert_cyclic` | `SvcTable._insert_cyclic` |
| SVC bounded BFS | `src/svc_hash/svc.hpp` `SvcTable::insert_bfs` | `SvcTable._insert_bfs` |
| Hopscotch | `src/hopscotch/hopscotch.hpp` `HopscotchTable` | `HopscotchTable` |
| Hash functions | `src/common/table.hpp` `fnv1a`, `mix` | `fnv1a`, `mix` |
| Scope layer | `src/common/scoped_table.hpp` `ScopedTable` | `ScopedTable` |

Python classes are in `dashboard/symbol_table_engine.py`.

## Suggested review order

1. `src/common/table.hpp` – key, hash, counters (100 lines).
2. One table header, for example `src/svc_hash/svc.hpp`, next to its test in `tests/cpp/test_main.cpp`.
3. `src/common/scoped_table.hpp` – how scopes become table calls.
4. `benchmarks/bench_main.cpp` – what is inside and outside each timer.
5. `benchmarks/aggregate.py` – 60 lines; all the statistics.
6. `tests/python/test_parity.py` – why the lab can be trusted to show what the C++ code does.

## Questions a reviewer may ask

* *Is the BFS real?* `insert_bfs` builds a queue of buckets with parent links and applies the found path
  backwards. `test_svc_bfs` (C++) and `test_bfs_path_is_found_and_used` (Python) assert that a path was
  found and that exactly its relocations happened; with `bfs_queue = 2` the search can never succeed and
  the tests assert the fallback instead.
* *Can a failed insertion corrupt the table?* Cuckoo and cyclic-kick insertions keep a log and undo it;
  BFS does not modify before success; hopscotch moves preserve neighbourhoods. The tests compare the
  full table layout before and after a failed insertion.
* *Are the timings and the counters from the same code?* Yes: one binary, counters always compiled in.
* *Does the dashboard contain hard-coded results?* No measured value is written in the dashboard code.
  Remove `results/` and the result pages say that no run is stored.
