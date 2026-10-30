# Faculty Demonstration Guide (about 10 minutes)

Start: `streamlit run dashboard/app.py`, then use the page list on the left.

## 1. Overview (1 min)

* State the two questions: table architecture (A) and hash function (B).
* Point at the status row: datasets, stored benchmark run, test suites. These are read from files.

## 2. Interactive Symbol Table Lab (5 min) – the main part

Use **Prebuilt scenario** and **Step forward**.

| Scenario | Show |
|---|---|
| 7. Variable shadowing | The C code on the left. Step to `char count`: three `count` entries coexist in the table, two are struck through in the scope tree. Step past `EXIT_SCOPE`: the inner one is erased and `count` resolves to scope 1 again. |
| 3. Cuckoo relocation | Run all. The last declaration finds both candidate slots occupied (blue), evicts a key (amber) and the inspector lists each kick. |
| 4. Successful BFS relocation | Run all. Violet buckets are the BFS frontier, the filled violet ones the path; the inspector lists "BFS path b… → b…" and the relocations in reverse order. |
| 5. BFS exhaustion and fallback | Same table with a tiny search budget: "BFS exhausted", then "fallback", and the key appears in the stash row. |
| 6. Stash overflow | Run all. The last declaration fails; "Table before this operation" equals the table after it (rollback). |

Then:

* Switch **Algorithm** on any scenario to see the same trace on another table.
* Choose **C code**, paste a small function, and show the generated trace before it runs. Type
  `int x __attribute__((unused));` to show that unsupported syntax is an error, not silently skipped.
* Press **Compare with native C++**: the compiled engine replays the same trace and the page reports
  whether layout, counters and results are identical.

## 3. Hash Function Experiment (1.5 min)

* Dataset `shadow_heavy`. The sample table shows one identifier in several scopes: one bucket with the
  standard hash, different buckets with the scope-aware hash.
* The histogram shows the longer chains under the standard hash; the charts below show the measured
  effect on latency. Say what is fixed (table, buckets, workload) and what changed (hash only).

## 4. Experimental Results (1.5 min)

* Experiment `A_architecture`, tab **Throughput**: bars are medians of 10 repetitions, whiskers are
  min and max. Differences inside the whiskers are not meaningful.
* Tab **By scope depth**: lookup latency rises with depth for every table – a property of the scope
  layer, not of one table.
* Experiment `A_high_load`: the warning lists tables that failed to store declarations at load 0.9
  without rebuilds; those timings are flagged as not comparable.
* Tab **Raw data**: per-repetition values and the exact command.

## 5. Code & Metric Trace (1 min)

* Pick "Collisions": definition, formula, and the source lines where the counter is incremented.
* Mention the limitation shown there: the definition differs per table.

## Likely questions

* **Why is the lab in Python if the benchmark is C++?** The lab needs an event per step; the benchmark
  needs speed. Both implement the same algorithms and are checked to give identical tables and counters.
* **What does SVC stand for?** It is the project's name for the multi-slot cuckoo table with a stash;
  the brief gives no expansion, so the project does not invent one.
* **Which table is best?** The project does not claim one. See the per-dataset results and their spread,
  and the threats to validity in the methodology.
* **Is the cJSON data real?** The source files are the tagged release (checksums in the metadata). The
  trace is a static walk of the parsed code, not a compiler log; the Dataset Explorer lists what is and
  is not extracted.
