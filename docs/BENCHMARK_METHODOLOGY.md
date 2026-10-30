# Benchmark Methodology

## Research questions

* **A – collision-resolution techniques.** How do five table designs behave on symbol-table workloads
  with respect to correctness, insertion success, collisions, relocation work, latency, throughput,
  memory, and scope structure?
* **B – hash-function isolation.** With table and workload fixed, what does hashing the scope id
  together with the identifier change?

No outcome is assumed. Complexity bounds are stated in `ALGORITHMS.md`; this document is about what is
measured and how.

## Experiments (`benchmarks/experiments.json`)

| Name | Tables | Hash | Datasets | Table size | Rebuild |
|---|---|---|---|---|---|
| `A_architecture` | all five | scope-aware | all 17 | peak live symbols / 0.5 | on |
| `A_high_load` | all five | scope-aware | 4 | peak live symbols / 0.9 | off |
| `B_hash_function` | chaining | standard, scope-aware | all 17 | peak live symbols / 0.5 | on |

139 configurations in total.

**Held fixed in A:** trace, key, equality, hash function, scope layer, requested slot count, compiler
and flags, repetitions. **Varied:** the table.

**Held fixed in B:** table (chaining), bucket count, trace, key, equality, benchmark settings.
**Varied:** the hash calculation only. `test_experiment_expansion_and_validation` asserts that the B
configurations differ in nothing but hash and dataset; `test_hash_experiment_changes_only_the_hash`
asserts that both hashes give identical results for every operation and differ only in placement.

Experiment A uses the scope-aware hash for all tables so that the table is the only variable. With
the standard hash a one-slot cuckoo table cannot store more than two scopes of one identifier at any
size, which would turn A into a test of the hash.

### Table sizing

The benchmark first replays the trace on the reference model to find the peak number of live symbols
*P*. Every table is asked for `floor(P / load) + 1` main slots (at least 16). SVC rounds up to whole
buckets; hopscotch needs at least H slots. The stash (8 entries) and chain nodes are extra storage on
top of the main slots and are included in the memory estimate.

### Rebuild policy

With rebuilds on, a failed insertion makes the scope layer build a table with twice the main slots,
re-insert all live declarations and retry. Rebuilds are counted, and their time is inside the measured
interval. With rebuilds off, a failed insertion is recorded and the run continues.

## Procedure for one configuration

1. Load the trace (not timed).
2. Reference pass: peak live symbols.
3. **Checked pass** (not timed): replay on the table and on the reference model together. Gives the
   counters, failed declarations, lookup mismatches, a hash of every operation's result, the bucket
   occupancy histogram at the peak, and the final memory estimate.
4. Clock cost: median of 2001 back-to-back `steady_clock` reads.
5. Warm-up repetitions (default 2), discarded.
6. Measured repetitions (default 10). Each one does:
   * **(a) throughput:** replay the trace on a fresh table inside one timer; repeat on fresh tables
     until 50 ms of replay time is accumulated. Table construction and destruction are outside the timer.
   * **(b) latency:** replay once more on a fresh table with one timer around every `DECLARE` and
     every `LOOKUP`.

## Metric definitions

| Metric | Unit | Definition |
|---|---|---|
| Throughput | operations / s | trace operations × replays ÷ summed replay time. Every trace line is one operation, scope operations included. |
| Insert latency | ns | time of one `declare` call: duplicate check, placement, relocation, and rebuild if one happens |
| Lookup latency | ns | time of one `lookup` call: one table probe per open scope until the name is found |
| mean / p50 / p95 / p99 | ns | over all samples of that kind in one replay; the percentile is the sorted sample at index `floor(p·(N−1))` |
| Collisions | insertions | first-choice position could not take the key (bucket non-empty / first slot occupied / first bucket full / home slot occupied) |
| Relocations (kicks) | entry moves | evictions, moves along a BFS path, hopscotch displacements; swaps that are later rolled back still count |
| Cycles | events | a position revisited within one cuckoo or cyclic-kick insertion |
| BFS searches / found / exhausted / nodes | counts | searches started, searches that reached a free bucket, searches out of budget, buckets queued |
| Fallbacks | insertions | relocation gave up and the stash was tried |
| Stash inserts / peak | entries | entries placed in the stash; largest stash occupancy |
| Probes per find | entries / probe | entries compared in `find` ÷ `find` calls |
| Peak load factor | ratio | peak live symbols ÷ main slots of the final table |
| Estimated table bytes | bytes | arrays, nodes, masks, stash capacity, and heap bytes of identifiers longer than 15 characters, at the end of the trace |
| Peak RSS | kB | `VmHWM` of the whole benchmark process |
| Failed declarations | count | `DECLARE` not stored (after a rebuild attempt if enabled) |
| Lookup mismatches | count | lookups whose resolved scope differs from the reference model |
| Rebuilds | count | times the table was replaced by a larger one |

Counters come from the checked pass and are deterministic. The Python engine reproduces them exactly.

## Aggregation

For each timing metric the runner stores all per-repetition values (`results/raw/<run>/…json`, field
`raw`) and writes to the summary CSV: median, minimum, maximum, interquartile range (linear-interpolation
quartiles) and coefficient of variation (sample standard deviation ÷ mean). Charts show the median with
min–max whiskers. A configuration with fewer than 10 repetitions is marked `preliminary`.

## Environment of the stored run

Recorded in `results/raw/<run>/run_meta.json`: compiler and flags (`-std=c++14 -O2`), runner, CPU,
kernel, pinning (`taskset -c 2`), the git commit of the code, and every command line.

## Threats to validity

* **One machine, one compiler.** A laptop under WSL 2. Absolute numbers will differ elsewhere.
* **Noise.** In the stored run the coefficient of variation of throughput across the 10 repetitions has
  a median of 7.8% over the 139 configurations and reaches 32% in the worst one, even with pinning. Differences smaller than the min–max whiskers should not be read as real.
* **Per-operation timing.** One clock read costs about as much as a fast lookup. Latency values include
  it; they are suitable for comparing tables measured the same way, not as absolute costs.
* **Collision counts are not comparable across designs** because the definition depends on the design.
* **Memory.** The estimate is computed, not allocator-measured, and is taken at the end of the trace when
  most scopes are closed. Peak RSS is dominated by the harness (trace and sample buffers).
* **Scope layer.** Lookups probe once per open scope; a different scope design would change absolute
  lookup costs for all tables.
* **Implementations.** These are straightforward implementations written for this project, not tuned
  library code (no SIMD, no fingerprints, `std::string` keys). Results describe them, not the
  algorithms in general.
* **Workloads.** Synthetic traces are random; the real-source trace is one small C library, statically
  walked.
* **Failed insertions.** A table that failed to store declarations did less work; its timings are not
  comparable with the others. The dashboard flags these rows.

## Reproduce

```bash
./build.sh
python benchmarks/run_benchmarks.py                 # all experiments (add --runner wsl on Windows)
python benchmarks/run_benchmarks.py --experiment B_hash_function --reps 20 --label hash20
```
