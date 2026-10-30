// ColliScope native benchmark and trace runner.
//
//   colliscope_bench --trace FILE --algo NAME [options]
//
// Options:
//   --algo chaining|cuckoo|svc|svc_bfs|hopscotch
//   --hash standard|scope        (default scope)
//   --slots N | --load F         table size: N main slots, or peak live symbols / F
//   --grow 0|1                   rebuild at double size when an insert fails (default 1)
//   --reps N --warmup N          measured and warm-up repetitions (default 10, 2)
//   --min-ms F                   minimum replay time per throughput measurement (default 20)
//   --spb N --stash N --max-kicks N --bfs-depth N --bfs-queue N --hop N
//   --dump-table FILE            write the final table layout (parity tests)
//   --json FILE                  write the result as JSON (default: stdout)
//
// Each repetition runs the trace twice on fresh tables: once timing the whole
// replay (throughput) and once timing every DECLARE and LOOKUP (latency).
// Trace loading and table destruction are outside every timed region.
#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>

#include "../src/common/scoped_table.hpp"

using namespace colliscope;
typedef std::chrono::steady_clock Clock;

static double ns_between(Clock::time_point a, Clock::time_point b) {
    return static_cast<double>(std::chrono::duration_cast<std::chrono::nanoseconds>(b - a).count());
}

static double pct(std::vector<double>& v, double p) {
    if (v.empty()) return 0.0;
    size_t k = static_cast<size_t>(p * static_cast<double>(v.size() - 1));
    std::nth_element(v.begin(), v.begin() + k, v.end());
    return v[k];
}

static double mean(const std::vector<double>& v) {
    if (v.empty()) return 0.0;
    double s = 0;
    for (size_t i = 0; i < v.size(); ++i) s += v[i];
    return s / static_cast<double>(v.size());
}

// Peak resident set size of this process in kB (Linux only, else 0).
static long peak_rss_kb() {
    std::ifstream in("/proc/self/status");
    std::string key;
    long val = 0;
    while (in >> key) {
        if (key == "VmHWM:") { in >> val; return val; }
        std::getline(in, key);
    }
    return 0;
}

struct RunStats {
    uint64_t declares, lookups, lookup_hits, declare_ok, declare_dup, declare_fail,
        mismatches, result_hash;
    RunStats() : declares(0), lookups(0), lookup_hits(0), declare_ok(0), declare_dup(0),
                 declare_fail(0), mismatches(0), result_hash(FNV_OFFSET) {}
    void fold(uint64_t x) { result_hash = (result_hash ^ x) * FNV_PRIME; }
};

// Untimed replay with the reference model: correctness and per-operation results.
static void run_checked(const std::vector<Op>& ops, ScopedTable& st, RunStats& rs,
                        size_t stop_at, std::vector<uint64_t>* hist) {
    ReferenceModel ref;
    for (size_t i = 0; i < ops.size(); ++i) {
        const Op& op = ops[i];
        if (op.kind == OP_ENTER) { st.enter(); ref.enter(); }
        else if (op.kind == OP_EXIT) { st.exit(); ref.exit(); }
        else if (op.kind == OP_DECLARE) {
            int r = st.declare(op.name);
            ref.declare(op.name);
            ++rs.declares;
            if (r == INS_OK) ++rs.declare_ok;
            else if (r == INS_DUP) ++rs.declare_dup;
            else ++rs.declare_fail;
            rs.fold(static_cast<uint64_t>(r));
        } else {
            int64_t got = st.lookup(op.name);
            ++rs.lookups;
            if (got >= 0) ++rs.lookup_hits;
            if (got != ref.lookup(op.name)) ++rs.mismatches;
            rs.fold(static_cast<uint64_t>(got + 1));
        }
        if (hist && i == stop_at) *hist = st.table().occupancy_hist();
    }
}

static void json_counters(std::ostream& os, const Counters& c) {
    os << "{\"inserts\":" << c.inserts << ",\"insert_fail\":" << c.insert_fail
       << ",\"duplicates\":" << c.duplicates << ",\"finds\":" << c.finds
       << ",\"find_hits\":" << c.find_hits << ",\"probes\":" << c.probes
       << ",\"collisions\":" << c.collisions << ",\"kicks\":" << c.kicks
       << ",\"cycles\":" << c.cycles << ",\"rollbacks\":" << c.rollbacks
       << ",\"bfs_searches\":" << c.bfs_searches << ",\"bfs_found\":" << c.bfs_found
       << ",\"bfs_exhausted\":" << c.bfs_exhausted << ",\"bfs_nodes\":" << c.bfs_nodes
       << ",\"fallbacks\":" << c.fallbacks << ",\"stash_inserts\":" << c.stash_inserts
       << ",\"stash_peak\":" << c.stash_peak << ",\"erases\":" << c.erases << "}";
}

static void json_array(std::ostream& os, const std::vector<double>& v) {
    os << "[";
    for (size_t i = 0; i < v.size(); ++i) os << (i ? "," : "") << v[i];
    os << "]";
}

int main(int argc, char** argv) {
    Config cfg;
    std::string trace, dump_path, json_path, hash = "scope";
    double load = 0.0;
    bool have_slots = false, grow = true;
    int reps = 10, warmup = 2;
    double min_ms = 20.0;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (i + 1 >= argc) { std::cerr << "missing value for " << a << "\n"; return 2; }
        std::string v = argv[++i];
        if (a == "--trace") trace = v;
        else if (a == "--algo") cfg.algo = v;
        else if (a == "--hash") hash = v;
        else if (a == "--slots") { cfg.slots = std::strtoull(v.c_str(), 0, 10); have_slots = true; }
        else if (a == "--load") load = std::atof(v.c_str());
        else if (a == "--grow") grow = v != "0";
        else if (a == "--reps") reps = std::atoi(v.c_str());
        else if (a == "--warmup") warmup = std::atoi(v.c_str());
        else if (a == "--min-ms") min_ms = std::atof(v.c_str());
        else if (a == "--spb") cfg.slots_per_bucket = std::atoi(v.c_str());
        else if (a == "--stash") cfg.stash_cap = std::atoi(v.c_str());
        else if (a == "--max-kicks") cfg.max_kicks = std::atoi(v.c_str());
        else if (a == "--bfs-depth") cfg.bfs_depth = std::atoi(v.c_str());
        else if (a == "--bfs-queue") cfg.bfs_queue = std::atoi(v.c_str());
        else if (a == "--hop") cfg.hop = std::atoi(v.c_str());
        else if (a == "--dump-table") dump_path = v;
        else if (a == "--json") json_path = v;
        else { std::cerr << "unknown option " << a << "\n"; return 2; }
    }
    if (hash != "standard" && hash != "scope") { std::cerr << "bad --hash\n"; return 2; }
    cfg.hash_mode = hash == "scope" ? HASH_SCOPE : HASH_STANDARD;
    if (trace.empty()) { std::cerr << "--trace is required\n"; return 2; }
    if (reps < 1 || warmup < 0 || cfg.slots_per_bucket < 1 || cfg.stash_cap < 0 ||
        cfg.max_kicks < 1 || cfg.bfs_depth < 1 || cfg.bfs_queue < 2 || cfg.hop < 1 || cfg.hop > 32) {
        std::cerr << "invalid numeric option\n";
        return 2;
    }

    std::vector<Op> ops;
    std::string err;
    if (!load_trace(trace, ops, err)) { std::cerr << "trace error: " << err << "\n"; return 3; }

    // Reference pass: peak number of live symbols and where it happens.
    ReferenceModel ref;
    size_t peak_at = 0;
    for (size_t i = 0; i < ops.size(); ++i) {
        uint64_t before = ref.peak_live;
        if (ops[i].kind == OP_ENTER) ref.enter();
        else if (ops[i].kind == OP_EXIT) ref.exit();
        else if (ops[i].kind == OP_DECLARE) ref.declare(ops[i].name);
        if (ref.peak_live > before) peak_at = i;
    }
    if (!have_slots) {
        if (load <= 0.0) load = 0.5;
        cfg.slots = static_cast<uint64_t>(static_cast<double>(ref.peak_live) / load) + 1;
        if (cfg.slots < 16) cfg.slots = 16;
    }
    std::unique_ptr<HashTable> probe(make_table(cfg));
    if (!probe) { std::cerr << "unknown algorithm " << cfg.algo << "\n"; return 2; }
    probe.reset();

    // Checked pass: correctness, counters, layout, occupancy at the peak.
    RunStats rs;
    std::vector<uint64_t> hist;
    ScopedTable checked(cfg, grow);
    run_checked(ops, checked, rs, peak_at, &hist);
    Counters counters = checked.table().c;
    if (!dump_path.empty()) {
        std::ofstream d(dump_path.c_str());
        checked.table().dump(d);
    }

    // Clock cost: median of back-to-back clock reads.
    std::vector<double> clk;
    for (int i = 0; i < 2001; ++i) {
        Clock::time_point a = Clock::now();
        Clock::time_point b = Clock::now();
        clk.push_back(ns_between(a, b));
    }
    double clock_ns = pct(clk, 0.5);

    std::vector<double> thr, ins_mean, ins_p50, ins_p95, ins_p99, look_mean, look_p50, look_p95, look_p99, elapsed, replay_counts;
    volatile int64_t sink = 0;
    for (int rep = -warmup; rep < reps; ++rep) {
        // (a) throughput: one timer around each whole replay. Short traces are
        // replayed on fresh tables until at least min_ms of replay time has
        // been measured; table construction and destruction are not timed.
        double total_ns = 0;
        uint64_t replays = 0;
        do {
            ScopedTable st(cfg, grow);
            Clock::time_point t0 = Clock::now();
            for (size_t i = 0; i < ops.size(); ++i) {
                const Op& op = ops[i];
                if (op.kind == OP_LOOKUP) sink += st.lookup(op.name);
                else if (op.kind == OP_DECLARE) sink += st.declare(op.name);
                else if (op.kind == OP_ENTER) st.enter();
                else st.exit();
            }
            total_ns += ns_between(t0, Clock::now());
            ++replays;
        } while (total_ns < min_ms * 1e6 && replays < 100000);
        // (b) latency: one timer per DECLARE and per LOOKUP
        std::vector<double> ins, look;
        ins.reserve(rs.declares);
        look.reserve(rs.lookups);
        {
            ScopedTable st(cfg, grow);
            for (size_t i = 0; i < ops.size(); ++i) {
                const Op& op = ops[i];
                if (op.kind == OP_LOOKUP) {
                    Clock::time_point a = Clock::now();
                    sink += st.lookup(op.name);
                    look.push_back(ns_between(a, Clock::now()));
                } else if (op.kind == OP_DECLARE) {
                    Clock::time_point a = Clock::now();
                    sink += st.declare(op.name);
                    ins.push_back(ns_between(a, Clock::now()));
                } else if (op.kind == OP_ENTER) st.enter();
                else st.exit();
            }
        }
        if (rep < 0) continue;
        elapsed.push_back(total_ns);
        replay_counts.push_back(static_cast<double>(replays));
        thr.push_back(total_ns > 0 ? static_cast<double>(ops.size()) * static_cast<double>(replays) * 1e9 / total_ns : 0.0);
        ins_mean.push_back(mean(ins));
        look_mean.push_back(mean(look));
        ins_p50.push_back(pct(ins, 0.50)); ins_p95.push_back(pct(ins, 0.95)); ins_p99.push_back(pct(ins, 0.99));
        look_p50.push_back(pct(look, 0.50)); look_p95.push_back(pct(look, 0.95)); look_p99.push_back(pct(look, 0.99));
    }

    std::ofstream jf;
    if (!json_path.empty()) jf.open(json_path.c_str());
    std::ostream& os = json_path.empty() ? std::cout : jf;
    HashTable& t = checked.table();
    os << "{\"trace\":\"" << trace << "\",\"algo\":\"" << cfg.algo << "\",\"hash\":\"" << hash
       << "\",\"ops\":" << ops.size() << ",\"declares\":" << rs.declares << ",\"lookups\":" << rs.lookups
       << ",\"requested_slots\":" << cfg.slots << ",\"final_slots\":" << t.main_slots()
       << ",\"target_load\":" << load << ",\"grow\":" << (grow ? 1 : 0)
       << ",\"slots_per_bucket\":" << cfg.slots_per_bucket << ",\"stash_cap\":" << cfg.stash_cap
       << ",\"max_kicks\":" << cfg.max_kicks << ",\"bfs_depth\":" << cfg.bfs_depth
       << ",\"bfs_queue\":" << cfg.bfs_queue << ",\"hop\":" << cfg.hop
       << ",\"reps\":" << reps << ",\"warmup\":" << warmup << ",\"min_ms\":" << min_ms
       << ",\"peak_live\":" << checked.peak_live << ",\"ref_peak_live\":" << ref.peak_live
       << ",\"max_depth\":" << checked.max_depth << ",\"final_live\":" << t.size()
       << ",\"peak_load_factor\":" << (static_cast<double>(checked.peak_live) / static_cast<double>(t.main_slots()))
       << ",\"rebuilds\":" << checked.rebuilds << ",\"rebuild_reinserts\":" << checked.rebuild_reinserts
       << ",\"invalid_ops\":" << checked.invalid_ops
       << ",\"declare_ok\":" << rs.declare_ok << ",\"declare_dup\":" << rs.declare_dup
       << ",\"declare_fail\":" << rs.declare_fail << ",\"lookup_hits\":" << rs.lookup_hits
       << ",\"lookup_mismatches\":" << rs.mismatches << ",\"result_hash\":\"" << rs.result_hash << "\""
       << ",\"est_table_bytes_final\":" << t.est_bytes() << ",\"stash_final\":" << t.stash_size()
       << ",\"peak_rss_kb\":" << peak_rss_kb() << ",\"clock_read_ns\":" << clock_ns
       << ",\"sizeof_entry\":" << sizeof(Entry) << ",\"counters\":";
    json_counters(os, counters);
    os << ",\"occupancy_hist_at_peak\":[";
    for (size_t i = 0; i < hist.size(); ++i) os << (i ? "," : "") << hist[i];
    os << "],\"raw\":{\"elapsed_ns\":"; json_array(os, elapsed);
    os << ",\"replays\":"; json_array(os, replay_counts);
    os << ",\"throughput_ops_s\":"; json_array(os, thr);
    os << ",\"insert_mean_ns\":"; json_array(os, ins_mean);
    os << ",\"insert_p50_ns\":"; json_array(os, ins_p50);
    os << ",\"insert_p95_ns\":"; json_array(os, ins_p95);
    os << ",\"insert_p99_ns\":"; json_array(os, ins_p99);
    os << ",\"lookup_mean_ns\":"; json_array(os, look_mean);
    os << ",\"lookup_p50_ns\":"; json_array(os, look_p50);
    os << ",\"lookup_p95_ns\":"; json_array(os, look_p95);
    os << ",\"lookup_p99_ns\":"; json_array(os, look_p99);
    os << "}}\n";
    return 0;
}
