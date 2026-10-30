// ColliScope C++ unit tests. No framework: each CHECK prints a line on failure
// and the process exits non-zero if any check failed.
#include <cstdio>
#include <iostream>
#include <sstream>

#include "../../src/common/scoped_table.hpp"

using namespace colliscope;

static int g_checks = 0, g_failed = 0;
#define CHECK(cond)                                                              \
    do {                                                                         \
        ++g_checks;                                                              \
        if (!(cond)) {                                                           \
            ++g_failed;                                                          \
            std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond);          \
        }                                                                        \
    } while (0)

static const char* ALGOS[] = {"chaining", "cuckoo", "svc", "svc_bfs", "hopscotch"};

static std::string key(int i) {
    std::ostringstream s;
    s << "id" << i;
    return s.str();
}
static std::string layout(const HashTable& t) {
    std::ostringstream s;
    t.dump(s);
    return s.str();
}
static Config conf(const std::string& algo, uint64_t slots) {
    Config c;
    c.algo = algo;
    c.slots = slots;
    return c;
}

static void test_hash() {
    CHECK(fnv1a("", 0, HASH_STANDARD) == 0xcbf29ce484222325ULL);
    CHECK(fnv1a("a", 0, HASH_STANDARD) == 0xaf63dc4c8601ec8cULL);
    CHECK(fnv1a("foobar", 0, HASH_STANDARD) == 0x85944171f73967e8ULL);
    // standard mode ignores the scope; scope mode does not
    CHECK(fnv1a("count", 1, HASH_STANDARD) == fnv1a("count", 7, HASH_STANDARD));
    CHECK(fnv1a("count", 1, HASH_SCOPE) != fnv1a("count", 7, HASH_SCOPE));
    // scope mode = standard hash continued over the 4 scope bytes
    uint64_t h = fnv1a("x", 0, HASH_STANDARD);
    uint32_t scope = 0x01020304u;
    for (int i = 0; i < 4; ++i) { h ^= (scope >> (8 * i)) & 0xFFu; h *= FNV_PRIME; }
    CHECK(h == fnv1a("x", scope, HASH_SCOPE));
}

static void test_basic() {
    for (int a = 0; a < 5; ++a) {
        std::unique_ptr<HashTable> t(make_table(conf(ALGOS[a], 64)));
        CHECK(t->insert("alpha", 0, 10) == INS_OK);
        CHECK(t->insert("beta", 0, 11) == INS_OK);
        CHECK(t->insert("alpha", 1, 12) == INS_OK);   // same name, other scope: distinct key
        CHECK(t->find("alpha", 0) == 10);
        CHECK(t->find("alpha", 1) == 12);
        CHECK(t->find("beta", 0) == 11);
        CHECK(t->find("gamma", 0) == -1);             // missing key
        CHECK(t->find("beta", 1) == -1);
        CHECK(t->insert("alpha", 0, 99) == INS_DUP);  // redeclaration updates
        CHECK(t->find("alpha", 0) == 99);
        CHECK(t->size() == 3);
        CHECK(t->erase("alpha", 0));
        CHECK(!t->erase("alpha", 0));
        CHECK(t->find("alpha", 0) == -1);
        CHECK(t->find("alpha", 1) == 12);
        CHECK(t->size() == 2);
        CHECK(t->c.duplicates == 1 && t->c.erases == 1 && t->c.inserts == 3);
    }
    CHECK(make_table(conf("nope", 8)) == 0);
}

static void test_chaining_collisions() {
    ChainingTable t(conf("chaining", 1));  // one bucket: everything collides
    for (int i = 0; i < 5; ++i) CHECK(t.insert(key(i), 0, i) == INS_OK);
    CHECK(t.c.collisions == 4);
    std::vector<uint64_t> h = t.occupancy_hist();
    CHECK(h.size() == 6 && h[5] == 1);
    CHECK(layout(t) == "b0: id4@0 id3@0 id2@0 id1@0 id0@0\n");  // newest first
    uint64_t before = t.c.probes;
    CHECK(t.find("id0", 0) == 0);
    CHECK(t.c.probes - before == 5);  // last node of the chain
}

static void test_cuckoo() {
    // relocation: fill a small table until a kick is needed
    CuckooTable t(conf("cuckoo", 16));
    int n = 0;
    while (t.c.kicks == 0 && n < 16) { if (t.insert(key(n), 0, n) != INS_OK) break; ++n; }
    CHECK(t.c.kicks > 0);
    for (int i = 0; i < n; ++i) CHECK(t.find(key(i), 0) == i);

    // kick-limit exhaustion: 3 keys cannot fit in 2 slots
    CuckooTable s(conf("cuckoo", 2));
    int ok = 0, fail = 0;
    std::string before;
    for (int i = 0; i < 3; ++i) {
        before = layout(s);
        int r = s.insert(key(i), 0, i);
        if (r == INS_OK) ++ok;
        else { ++fail; CHECK(layout(s) == before); }  // rollback restored the table
    }
    CHECK(ok == 2 && fail == 1);
    CHECK(s.c.insert_fail == 1 && s.c.rollbacks == 1);
    CHECK(s.size() == 2);
}

static void test_svc_cyclic() {
    Config c = conf("svc", 8);  // 2 buckets x 4 slots
    c.stash_cap = 2;
    SvcTable t(c, SVC_CYCLIC);
    std::vector<int> in;
    int failed_at = -1;
    for (int i = 0; i < 40 && failed_at < 0; ++i) {
        std::string before = layout(t);
        int r = t.insert(key(i), 0, i);
        if (r == INS_OK) in.push_back(i);
        else { failed_at = i; CHECK(layout(t) == before); }  // stash overflow -> rollback
    }
    CHECK(failed_at >= 0);
    CHECK(t.c.stash_peak == 2 && t.stash_size() == 2);
    CHECK(t.c.kicks > 0 && t.c.fallbacks >= 3 && t.c.rollbacks == 1);
    CHECK(t.size() == in.size() && in.size() <= 10);
    for (size_t i = 0; i < in.size(); ++i) CHECK(t.find(key(in[i]), 0) == in[i]);
    CHECK(t.find(key(failed_at), 0) == -1);
}

static void test_svc_bfs() {
    // (1) a BFS path is found and used
    Config c = conf("svc_bfs", 32);  // 8 buckets x 4 slots
    SvcTable t(c, SVC_BFS);
    int n = 0;
    uint64_t kicks_before = 0;
    while (t.c.bfs_found == 0 && n < 64) {
        kicks_before = t.c.kicks;
        if (t.insert(key(n), 0, n) != INS_OK) break;
        ++n;
    }
    CHECK(t.c.bfs_found == 1);
    CHECK(t.c.bfs_searches >= 1);
    uint64_t path = t.c.kicks - kicks_before;       // relocations along the path
    CHECK(path >= 1 && path <= 4);                  // bounded by bfs_depth
    CHECK(t.stash_size() == 0 || t.c.fallbacks > 0);
    for (int i = 0; i < n; ++i) CHECK(t.find(key(i), 0) == i);

    // (2) search exhaustion -> fallback to stash -> overflow -> clean failure
    Config d = conf("svc_bfs", 8);
    d.bfs_queue = 2;   // only the two root buckets fit: no path can ever be built
    d.stash_cap = 1;
    SvcTable s(d, SVC_BFS);
    std::vector<int> in;
    int failed_at = -1;
    for (int i = 0; i < 40 && failed_at < 0; ++i) {
        std::string before = layout(s);
        int r = s.insert(key(i), 0, i);
        if (r == INS_OK) in.push_back(i);
        else { failed_at = i; CHECK(layout(s) == before); }
    }
    CHECK(failed_at >= 0);
    CHECK(s.c.bfs_found == 0 && s.c.bfs_exhausted >= 2);
    CHECK(s.c.fallbacks == s.c.bfs_exhausted);
    CHECK(s.c.stash_inserts == 1 && s.c.insert_fail == 1 && s.c.kicks == 0);
    for (size_t i = 0; i < in.size(); ++i) CHECK(s.find(key(in[i]), 0) == in[i]);
}

static void test_hopscotch() {
    Config c = conf("hopscotch", 32);
    c.hop = 4;
    HopscotchTable t(c);
    std::vector<int> in;
    bool failed = false;
    for (int i = 0; i < 200 && !failed; ++i) {
        int r = t.insert(key(i), 0, i);
        CHECK(t.masks_consistent());
        if (r == INS_OK) in.push_back(i);
        else failed = true;
    }
    CHECK(t.c.kicks > 0);          // displacement happened
    CHECK(failed);                 // failure is detected and reported
    CHECK(t.c.insert_fail == 1);
    CHECK(t.size() == in.size());
    for (size_t i = 0; i < in.size(); ++i) CHECK(t.find(key(in[i]), 0) == in[i]);
    for (size_t i = 0; i < in.size(); i += 2) CHECK(t.erase(key(in[i]), 0));
    CHECK(t.masks_consistent());
    for (size_t i = 0; i < in.size(); ++i) CHECK((t.find(key(in[i]), 0) == in[i]) == (i % 2 == 1));
}

// int count; void calculate(){ float count; count=10; { char count; count='A'; } count=20; }
static void test_scopes() {
    for (int a = 0; a < 5; ++a) {
        ScopedTable st(conf(ALGOS[a], 64), false);
        CHECK(st.declare("count") == INS_OK);       // scope 0
        CHECK(st.declare("calculate") == INS_OK);
        st.enter();                                 // scope 1
        CHECK(st.lookup("count") == 0);
        CHECK(st.declare("count") == INS_OK);
        CHECK(st.lookup("count") == 1);
        st.enter();                                 // scope 2
        CHECK(st.declare("count") == INS_OK);
        CHECK(st.lookup("count") == 2);
        CHECK(st.lookup("calculate") == 0);
        CHECK(st.exit());
        CHECK(st.lookup("count") == 1);             // float count restored
        CHECK(st.exit());
        CHECK(st.lookup("count") == 0);             // int count restored
        CHECK(st.lookup("missing") == -1);
        CHECK(!st.exit());                          // cannot leave the global scope
        CHECK(st.invalid_ops == 1);
        CHECK(st.table().size() == 2);
        CHECK(st.max_depth == 3);
    }
}

static void test_grow_and_reference() {
    for (int a = 0; a < 5; ++a) {
        Config c = conf(ALGOS[a], 4);
        c.hop = 4;
        ScopedTable st(c, true);
        ReferenceModel ref;
        uint64_t x = 12345, mismatches = 0, fails = 0;
        for (int i = 0; i < 20000; ++i) {
            x = x * 6364136223846793005ULL + 1442695040888963407ULL;
            unsigned r = static_cast<unsigned>(x >> 33);
            std::string name = key(static_cast<int>(r % 300));
            unsigned what = (r >> 10) % 100;
            if (what < 8 && st.depth() < 12) { st.enter(); ref.enter(); }
            else if (what < 16 && st.depth() > 1) { st.exit(); ref.exit(); }
            else if (what < 45) { if (st.declare(name) == INS_FAIL) ++fails; ref.declare(name); }
            else if (st.lookup(name) != ref.lookup(name)) ++mismatches;
        }
        CHECK(fails == 0);
        CHECK(mismatches == 0);
        CHECK(a == 0 || st.rebuilds > 0);  // chaining never fails, so it never rebuilds
        CHECK(st.table().size() == ref.live);
        CHECK(st.peak_live == ref.peak_live);
    }
}

static void test_trace_loader() {
    const char* path = "colliscope_test_trace.tmp";
    {
        std::ofstream f(path);
        f << "# comment\nDECLARE a int 1\nENTER_SCOPE\nLOOKUP a\n\nEXIT_SCOPE\n";
    }
    std::vector<Op> ops;
    std::string err;
    CHECK(load_trace(path, ops, err));
    CHECK(ops.size() == 4 && ops[0].kind == OP_DECLARE && ops[0].name == "a" && ops[0].type == "int");
    {
        std::ofstream f(path);
        f << "DECLARE a\nFROB x\n";
    }
    ops.clear();
    CHECK(!load_trace(path, ops, err));
    CHECK(err.find("line 2") != std::string::npos);
    {
        std::ofstream f(path);
        f << "LOOKUP\n";
    }
    ops.clear();
    CHECK(!load_trace(path, ops, err));
    CHECK(!load_trace("no_such_file.trace", ops, err));
    std::remove(path);
}

int main() {
    test_hash();
    test_basic();
    test_chaining_collisions();
    test_cuckoo();
    test_svc_cyclic();
    test_svc_bfs();
    test_hopscotch();
    test_scopes();
    test_grow_and_reference();
    test_trace_loader();
    std::printf("%d checks, %d failed\n", g_checks, g_failed);
    return g_failed ? 1 : 0;
}
