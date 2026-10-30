"""Where every displayed metric and every algorithm comes from in the source code.

``resolve`` finds the line of each reference at run time, so a stale reference is
visible in the dashboard and fails tests/python/test_catalog.py.
"""
from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ALGORITHMS = [
    dict(key="chaining", name="Separate Chaining",
         structure="Array of bucket heads; each bucket is a singly linked chain. New entries go to the head.",
         lookup="Walks one chain. Expected length is the load factor under a uniform hash; worst case is every key in one chain, O(n).",
         insert="O(1) after the duplicate check, which walks the chain.",
         failure="Never fails: chains grow without limit.",
         cpp=("src/chaining/chaining.hpp", "class ChainingTable"),
         py=("dashboard/symbol_table_engine.py", "class ChainingTable")),
    dict(key="cuckoo", name="Standard Cuckoo",
         structure="One array, one key per slot, two candidate slots per key (h1 mod n, mix(h1) mod n).",
         lookup="At most two slots are examined: worst-case O(1) lookups.",
         insert="Expected O(1) at low load; a chain of evictions of up to max_kicks (default 32) otherwise. Not constant-time in the worst case.",
         failure="Kick limit reached: all swaps are undone and the insert is reported as failed. With rebuilds enabled the scope layer doubles the table and re-inserts.",
         cpp=("src/cuckoo/cuckoo.hpp", "class CuckooTable"),
         py=("dashboard/symbol_table_engine.py", "class CuckooTable")),
    dict(key="svc", name="SVC Cuckoo, cyclic kick + stash",
         structure="Buckets of 4 slots (configurable), two candidate buckets per key, overflow stash of 8 entries (configurable).",
         lookup="Up to 2 x slots-per-bucket slots plus the stash entries are examined.",
         insert="Free slot in either bucket, else evict the slot at (cursor mod S) and move the evicted key to its other bucket, up to max_kicks times, else stash.",
         failure="Stash full after the kick limit: all swaps undone, failure reported.",
         cpp=("src/svc_hash/svc.hpp", "int insert_cyclic"),
         py=("dashboard/symbol_table_engine.py", "def _insert_cyclic")),
    dict(key="svc_bfs", name="SVC Cuckoo, bounded BFS",
         structure="Same buckets and stash as SVC cyclic.",
         lookup="Same as SVC cyclic.",
         insert="When both buckets are full, a breadth-first search over alternate buckets (depth <= 4, <= 16 nodes by default) looks for a bucket with a free slot; entries then move back along the path.",
         failure="No path within the budget: fallback to the stash; stash full: failure reported. The table is not modified unless a path is found.",
         cpp=("src/svc_hash/svc.hpp", "int insert_bfs"),
         py=("dashboard/symbol_table_engine.py", "def _insert_bfs")),
    dict(key="hopscotch", name="Hopscotch",
         structure="One array; every key lives within H slots (default 32) of its home slot; a 32-bit hop mask per home slot records where.",
         lookup="Only the slots flagged in the home's hop mask are examined: at most H.",
         insert="Linear probe for an empty slot, then move it back by relocating keys that stay inside their own neighbourhoods.",
         failure="No empty slot, or the empty slot cannot be moved into the neighbourhood: failure reported, table stays valid.",
         cpp=("src/hopscotch/hopscotch.hpp", "class HopscotchTable"),
         py=("dashboard/symbol_table_engine.py", "class HopscotchTable")),
]

BENCH = "benchmarks/bench_main.cpp"
AGG = "benchmarks/aggregate.py"

METRICS = [
    dict(metric="Throughput", unit="operations per second",
         definition="Trace operations replayed per second of measured replay time. Every trace line (DECLARE, LOOKUP, ENTER_SCOPE, EXIT_SCOPE) counts as one operation.",
         formula="ops_in_trace x replays / sum of replay times",
         instrumentation="One steady_clock interval around each full replay on a fresh table; replays repeat until 50 ms are accumulated. Trace loading and table destruction are outside the interval.",
         aggregation="Median over the measured repetitions (default 10); min, max, IQR and CV are stored.",
         source=[(BENCH, "(a) throughput"), (AGG, "def summarize")],
         limitations="Includes rebuild cost when a table had to grow. Counter increments are compiled in. Laptop under WSL 2: the stored run has a median CV of about 8% across repetitions, up to 32%."),
    dict(metric="Insert latency (mean, p50, p95, p99)", unit="nanoseconds per DECLARE",
         definition="Time of one ScopedTable::declare call, including the duplicate check and any relocation or rebuild.",
         formula="percentile over all DECLARE samples of one replay",
         instrumentation="steady_clock read before and after each DECLARE in a separate replay (not the throughput replay).",
         aggregation="Per repetition: mean and percentiles of all samples (sorted sample at index floor(p*(N-1))). Across repetitions: median.",
         source=[(BENCH, "(b) latency"), (BENCH, "static double pct")],
         limitations="Each sample includes one clock read (clock_read_ns in the results, about 20-40 ns here), which is the same order as the operation itself. Compare tables with each other; do not read the values as absolute costs."),
    dict(metric="Lookup latency (mean, p50, p95, p99)", unit="nanoseconds per LOOKUP",
         definition="Time of one ScopedTable::lookup call. A lookup probes the table once per open scope, innermost first, until it finds the name.",
         formula="percentile over all LOOKUP samples of one replay",
         instrumentation="As insert latency.",
         aggregation="As insert latency.",
         source=[(BENCH, "(b) latency"), ("src/common/scoped_table.hpp", "int64_t lookup")],
         limitations="Grows with scope depth by design of the scope layer, for every table alike. Same clock-read caveat."),
    dict(metric="Collisions", unit="count of insertions",
         definition="Insertions whose first-choice position could not take the key. Chaining: the bucket already had an entry. Cuckoo: the first candidate slot was occupied. SVC: the first candidate bucket was full. Hopscotch: the home slot was occupied.",
         formula="counter incremented once per such insertion",
         instrumentation="Counters::collisions in each table's insert().",
         aggregation="Deterministic; taken from one untimed checked replay.",
         source=[("src/chaining/chaining.hpp", "++c.collisions"), ("src/cuckoo/cuckoo.hpp", "++c.collisions"),
                 ("src/svc_hash/svc.hpp", "++c.collisions"), ("src/hopscotch/hopscotch.hpp", "++c.collisions")],
         limitations="The definition differs by table (a 4-slot bucket absorbs three keys before it counts), so the counts are not directly comparable across architectures."),
    dict(metric="Relocations (kicks)", unit="count of entry moves",
         definition="Number of times an already stored entry was moved: cuckoo and SVC cyclic evictions, moves along a BFS path, hopscotch displacements. Swaps that are later rolled back are still counted as work done.",
         formula="counter incremented per move",
         instrumentation="Counters::kicks.",
         aggregation="Deterministic.",
         source=[("src/cuckoo/cuckoo.hpp", "++c.kicks"), ("src/svc_hash/svc.hpp", "++c.kicks"),
                 ("src/hopscotch/hopscotch.hpp", "++c.kicks")],
         limitations="Chaining never relocates, so it is always 0 there."),
    dict(metric="BFS searches / paths found / exhausted / nodes", unit="counts",
         definition="Searches started when both candidate buckets were full; searches that reached a bucket with a free slot; searches that ran out of budget; buckets put on the search queue.",
         formula="counters", instrumentation="Counters::bfs_searches, bfs_found, bfs_exhausted, bfs_nodes in SvcTable::insert_bfs.",
         aggregation="Deterministic.", source=[("src/svc_hash/svc.hpp", "++c.bfs_searches"), ("src/svc_hash/svc.hpp", "++c.bfs_found")],
         limitations="Only the svc_bfs table has non-zero values."),
    dict(metric="Fallbacks and stash use", unit="counts; entries",
         definition="Fallbacks: insertions that gave up relocating and tried the stash. Stash inserts: entries placed in the stash. Stash peak: largest stash occupancy.",
         formula="counters; maximum", instrumentation="Counters::fallbacks, stash_inserts, stash_peak in SvcTable.",
         aggregation="Deterministic.", source=[("src/svc_hash/svc.hpp", "bool to_stash"), ("src/svc_hash/svc.hpp", "++c.fallbacks")],
         limitations="SVC tables only."),
    dict(metric="Probes per find", unit="entries examined per table probe",
         definition="Entries compared during find() divided by find() calls. One LOOKUP causes one find() per open scope it has to search.",
         formula="probes / finds", instrumentation="Counters::probes and Counters::finds.",
         aggregation="Deterministic.", source=[(AGG, "probes_per_find"), ("src/svc_hash/svc.hpp", "++c.probes")],
         limitations="Cuckoo counts both candidate slots even when empty; SVC and chaining count only occupied entries."),
    dict(metric="Load factor at peak", unit="ratio",
         definition="Largest number of live symbols divided by the number of main slots of the final table (stash excluded; for chaining, buckets).",
         formula="peak_live / final_slots", instrumentation="ScopedTable::peak_live; HashTable::main_slots().",
         aggregation="Deterministic.", source=[(BENCH, "peak_load_factor"), ("src/common/scoped_table.hpp", "peak_live")],
         limitations="If the table was rebuilt, the denominator is the final (larger) size, so the value is lower than the load that triggered the rebuild."),
    dict(metric="Estimated table bytes", unit="bytes",
         definition="Storage owned by the table at the end of the trace: slot or bucket arrays, chain nodes, hop masks, stash capacity, and heap bytes of identifier strings longer than 15 characters.",
         formula="sum computed by est_bytes() of each table", instrumentation="HashTable::est_bytes().",
         aggregation="Deterministic.", source=[("src/chaining/chaining.hpp", "uint64_t est_bytes"), ("src/svc_hash/svc.hpp", "uint64_t est_bytes"),
                                               ("src/common/table.hpp", "string_heap")],
         limitations="An estimate from sizeof and string capacities, not allocator-measured. Taken at the end of the trace, when most scopes are closed; the scope layer's own vectors are not included."),
    dict(metric="Peak RSS", unit="kB",
         definition="Peak resident set size of the whole benchmark process (VmHWM).",
         formula="read from /proc/self/status", instrumentation="peak_rss_kb() at the end of the run.",
         aggregation="One value per process.", source=[(BENCH, "static long peak_rss_kb")],
         limitations="Includes the loaded trace, the latency sample vectors and every repetition, so it is dominated by the harness, not the table. Linux only (0 elsewhere)."),
    dict(metric="Failed declarations", unit="count",
         definition="DECLARE operations the table could not store (after a rebuild attempt when rebuilds are enabled).",
         formula="counter", instrumentation="RunStats::declare_fail in run_checked().",
         aggregation="Deterministic.", source=[(BENCH, "++rs.declare_fail")],
         limitations="With rebuilds disabled a failure is the table's reported outcome, not an error of the benchmark."),
    dict(metric="Lookup mismatches (correctness)", unit="count",
         definition="LOOKUP operations whose resolved scope differs from the independent reference model.",
         formula="counter", instrumentation="run_checked() compares ScopedTable::lookup with ReferenceModel::lookup.",
         aggregation="Deterministic.", source=[(BENCH, "++rs.mismatches"), ("src/common/scoped_table.hpp", "class ReferenceModel")],
         limitations="Zero whenever no declaration failed. A failed declaration makes later lookups of that name differ, by construction."),
    dict(metric="Rebuilds", unit="count",
         definition="Times the scope layer replaced the table by one with twice the slots after a failed insertion.",
         formula="counter", instrumentation="ScopedTable::rebuild().",
         aggregation="Deterministic.", source=[("src/common/scoped_table.hpp", "bool rebuild")],
         limitations="Only when the benchmark runs with --grow 1."),
    dict(metric="Bucket occupancy histogram at peak", unit="buckets per occupancy value",
         definition="For chaining: number of buckets holding 0, 1, 2 ... entries at the operation where the number of live symbols is largest.",
         formula="histogram", instrumentation="HashTable::occupancy_hist() called at the peak operation in run_checked().",
         aggregation="Deterministic.", source=[(BENCH, "occupancy_hist()"), ("src/chaining/chaining.hpp", "occupancy_hist")],
         limitations="For cuckoo and hopscotch it is only empty versus used slots."),
]


def resolve(path, needle):
    """Line number (1-based) of the first line containing needle, or None."""
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return None
    with open(full, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            if needle in line:
                return no
    return None


def snippet(path, line, before=1, after=14):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        lines = f.read().split("\n")
    lo, hi = max(0, line - 1 - before), min(len(lines), line + after)
    return "\n".join("%4d  %s" % (i + 1, lines[i]) for i in range(lo, hi))


def all_references():
    refs = []
    for a in ALGORITHMS:
        refs += [a["cpp"], a["py"]]
    for m in METRICS:
        refs += m["source"]
    return refs
