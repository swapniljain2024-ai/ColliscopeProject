# Final Verification Report

Date: 11 October 2026. Everything below was executed on the development machine; where something was
not executed or not verified, it says so.

## 1. What was built

| Requirement | Status | Evidence |
|---|---|---|
| Five selectable algorithms | done | `src/`, `dashboard/symbol_table_engine.py`; all five in every test parametrisation |
| Collision handling correct for supported operations | verified | 0 lookup mismatches in all 119 benchmark configurations that run with rebuilds; randomised 20 000-operation comparison against the reference model for each table (C++ test) |
| BFS genuinely implemented | verified | `insert_bfs`; tests assert path found, relocations = path edges, reverse order, fallback when the budget makes success impossible |
| Scope and shadowing semantics | verified | the `count` example resolves to scopes 1, 2, 1, then 0 after the function, for every table (C++ and Python tests) |
| Hash experiment isolates the hash | verified | configurations differ only in hash; both hashes give identical per-operation results |
| Lab steps through deterministic examples | verified | 10 scenarios, each with a programmatic check of its claim; headless UI test steps forward, back, run all, reset |
| Visualiser shows real execution | verified | drawn events = counter changes for every step of every scenario; engine labelled "Python engine" in the UI |
| Synthetic generation reproducible | verified | all 15 traces regenerate byte-identically from stored configuration |
| Real-source provenance | verified | cJSON v1.7.18, commit `acc76239…`, file checksums stored and re-checked by a test |
| Benchmark metrics defined and reproducible | done | `BENCHMARK_METHODOLOGY.md`; raw per-repetition values stored |
| Dashboard loads actual measurements | verified | a test recomputes every stored median from the raw file |
| Main pages and controls work | verified headless; partly by eye | see section 5 |
| Tests run | done | section 2 |
| Documentation | done | `README.md`, seven files in `docs/` |

## 2. Test results

Command: `python tools/run_all_tests.py` (writes `results/test_status.json`).

| Suite | Result |
|---|---|
| C++ unit tests, Linux build (g++ 11.4, via WSL) | 414 checks, 0 failed |
| C++ unit tests, Windows build (MinGW g++ 6.3) | 414 checks, 0 failed |
| Python tests (pytest) | 131 passed, 0 failed, 0 skipped |

What the Python suite covers: engine behaviour (32), Python-versus-C++ parity (27), scenarios and
event/telemetry consistency (23), workloads, C extraction and hash isolation (31), metrics,
configuration and source references (5), dashboard pages and lab controls (13).

Defects found by the tests during development and fixed:

* The synthetic generator turned most requested lookups into declarations when few names were
  visible, so `read_heavy` was not read-heavy. Lookups now fall back to any visible name; measured mix
  is 95% lookups against 95% requested.
* The first rebuild implementation could leave a half-built table behind after a failed attempt; it now
  swaps only on success.
* The Windows build's clock made throughput divide by zero for short traces; the benchmark now
  accumulates at least 50 ms of replay time and the runner prefers the Linux build.

One expectation was wrong rather than the code: a one-slot cuckoo table with the standard hash cannot
hold three scopes of one identifier. The test now asserts the reported failure (see `ALGORITHMS.md`).

## 3. Benchmark run

Command: `python benchmarks/run_benchmarks.py --runner wsl --label full`

| | |
|---|---|
| Run id | `20261011-093400-full` |
| Outputs | `results/raw/20261011-093400-full/` (139 JSON files + `run_meta.json`), `results/summaries/20261011-093400-full.csv` |
| Configurations | 139 (A: 85, A high load: 20, B: 34) |
| Repetitions | 10 measured + 2 warm-up each |
| Build | g++ 11.4.0, `-std=c++14 -O2` |
| Machine | Intel Core Ultra 7 258V laptop, Linux 6.18 under WSL 2, pinned with `taskset -c 2` |
| Code version | commit `925c3d9` |
| Clock read cost | 21 ns (median) |
| Spread | CV of throughput across repetitions: median 7.8%, maximum 31.7% |

All values below are medians from that run. They describe these implementations on these traces on
this machine.

### Experiment A – architectures (scope-aware hash, load 0.5, rebuilds on)

Median over the 17 datasets of each dataset's median:

| Table | Throughput (M ops/s) | Lookup p50 (ns) | Insert p50 (ns) | Entries examined per probe | Rebuilds | Failed declarations |
|---|---|---|---|---|---|---|
| Chaining | 10.31 | 91 | 86 | 0.51 | 0 | 0 |
| Cuckoo | 9.62 | 112 | 81.5 | 1.78 | 7 (one on each of 7 datasets) | 0 |
| Hopscotch | 10.75 | 99 | 88 | 0.51 | 0 | 0 |
| SVC cyclic | 6.27 | 164 | 114 | 1.97 | 0 | 0 |
| SVC BFS | 6.45 | 163 | 113 | 1.97 | 0 | 0 |

Observations (measured, verified against the CSV):

* Correctness: 0 failed declarations and 0 lookup mismatches in all 85 configurations.
* Highest median throughput per dataset: chaining on 12 datasets, hopscotch on 4, cuckoo on 1. On
  several datasets the leading tables are within each other's min–max range.
* An SVC table had the lowest throughput on 16 of 17 datasets, and the SVC tables have the highest
  median lookup p50. They
  examine about two stored entries per probe, against about 0.5 for chaining and hopscotch.
* The two SVC policies differ little at load 0.5: 777 kicks (cyclic) against 657 path moves (BFS) in
  total over the 17 datasets; every one of the 657 BFS searches found a path; the stash was never used.
* Cuckoo needed a rebuild on 7 of 17 datasets at a requested load of 0.5; the other tables needed none.
* Lookup p50 rises with scope depth for every table (depth 2 → 16: chaining 64 → 144 ns, hopscotch
  85 → 155 ns, cuckoo 70 → 198 ns, SVC cyclic 81 → 336 ns).

### Experiment A – high load (load 0.9, rebuilds off, 4 datasets)

| Table | Failed declarations (collision_stress / nested_balanced / shadow_heavy / cjson_nested) |
|---|---|
| Chaining | 0 / 0 / 0 / 0 |
| Cuckoo | 5 075 / 2 646 / 3 038 / 120 |
| SVC cyclic | 0 / 0 / 0 / 0 (stash peak 5 on collision_stress) |
| SVC BFS | 85 / 0 / 0 / 0 (93 exhausted searches, stash full at 8 on collision_stress) |
| Hopscotch | 0 / 0 / 0 / 0 |

With the default budget (depth 4, 16 nodes) the BFS policy failed 85 insertions on the densest trace
where the cyclic policy (32 kicks) failed none; it used fewer relocations (3 803 against 13 075).
Timings of the tables with failures are not comparable with the others and are flagged in the dashboard.

### Experiment B – hash function (chaining, load 0.5)

* Collisions (insertions into a non-empty bucket) were lower with the scope-aware hash on all 17
  datasets; the largest difference is `shadow_heavy`: 15 716 → 4 706.
* Lookup p50 was **higher** with the scope-aware hash on all 17 datasets, by 1% to 46%
  (largest: `scope_heavy`, 93 → 136 ns). Throughput with the standard hash was 4% to 46% higher on all 17.
* Both hashes gave identical results for every operation (0 mismatches).

So in this implementation, scope-aware hashing reduced collisions but did not make the table faster.
Possible reasons – hashing four more bytes on every probe, and the standard hash keeping all scopes of
a name in one bucket, which a scope walk then revisits – were **not** tested separately and are
hypotheses only.

## 4. What is preliminary or limited

* **Single machine, noisy.** Results come from one laptop under WSL 2. Differences below roughly 10%
  are within run-to-run variation; the worst configuration varied by 32%.
* **Latency includes the timer.** A clock read (21 ns) is a large part of a 50–100 ns sample.
* **Memory.** Table bytes are an estimate at the end of the trace; no allocator-level measurement.
  Peak RSS is reported but reflects the harness.
* **Implementations are plain.** No tuning, no SIMD; conclusions do not transfer to optimised libraries.
* **Real-source data is one small library** (5 157 operations) and a static walk, not a compiler trace.

## 5. Not done, or not verified

* **Interactive stepping of the native engine.** The lab steps the Python engine. The C++ engine is
  connected through an after-the-fact comparison (layout, counters, results), not step by step.
* **DELETE operation.** Not part of the trace format; entries are erased only by `EXIT_SCOPE`.
* **Visual check of the dashboard.** All ten pages run without errors in Streamlit's headless test
  harness, and the lab's controls and inputs are exercised there. Only the Overview and the Lab were
  looked at in a real browser; chart appearance on the other pages was not inspected by eye.
* **Benchmark Workbench run button.** The page renders and validates configurations in the headless
  test; launching a run from the page was not exercised automatically (the same `run()` function
  produced the stored results from the command line).
* **CMake.** `CMakeLists.txt` is provided but CMake is not installed here; only `build.sh` was run.
* **Other platforms.** Not built or run on macOS or with Clang or MSVC.
* **Statistical tests.** Medians and spread are reported; no significance tests were computed.
* **Larger real corpora, other hash functions, concurrent tables, table deletion with tombstones**
  were out of scope.

## 6. Reproduce

```bash
pip install -r requirements.txt
./build.sh
python -m workloads.generators.build_all
python tools/run_all_tests.py
python benchmarks/run_benchmarks.py        # --runner wsl on Windows
streamlit run dashboard/app.py
```
