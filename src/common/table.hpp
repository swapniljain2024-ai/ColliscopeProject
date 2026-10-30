// ColliScope - common definitions shared by every table implementation.
// C++14, header only.
#ifndef COLLISCOPE_TABLE_HPP
#define COLLISCOPE_TABLE_HPP

#include <cstdint>
#include <ostream>
#include <string>
#include <vector>

namespace colliscope {

// ---------------------------------------------------------------- hashing
enum HashMode { HASH_STANDARD = 0, HASH_SCOPE = 1 };

const uint64_t FNV_OFFSET = 14695981039346656037ULL;
const uint64_t FNV_PRIME = 1099511628211ULL;

// 64-bit FNV-1a over the identifier bytes. In HASH_SCOPE mode the four bytes
// of the 32-bit scope id (little-endian) are hashed after the identifier.
inline uint64_t fnv1a(const std::string& name, uint32_t scope, int mode) {
    uint64_t h = FNV_OFFSET;
    for (size_t i = 0; i < name.size(); ++i) {
        h ^= static_cast<unsigned char>(name[i]);
        h *= FNV_PRIME;
    }
    if (mode == HASH_SCOPE) {
        for (int i = 0; i < 4; ++i) {
            h ^= (scope >> (8 * i)) & 0xFFu;
            h *= FNV_PRIME;
        }
    }
    return h;
}

// Second hash for the two-choice tables: a splitmix64-style finaliser of h1.
inline uint64_t mix(uint64_t x) {
    x ^= 0x9E3779B97F4A7C15ULL;
    x ^= x >> 30;
    x *= 0xBF58476D1CE4E5B9ULL;
    x ^= x >> 27;
    x *= 0x94D049BB133111EBULL;
    x ^= x >> 31;
    return x;
}

// ---------------------------------------------------------------- records
struct Entry {
    std::string name;
    uint32_t scope;
    int32_t sym;
    uint64_t h1;
    bool used;
    Entry() : scope(0), sym(-1), h1(0), used(false) {}
    Entry(const std::string& n, uint32_t s, int32_t id, uint64_t h)
        : name(n), scope(s), sym(id), h1(h), used(true) {}
    bool is(const std::string& n, uint32_t s) const {
        return used && scope == s && name == n;
    }
};

// Every counter is defined in docs/BENCHMARK_METHODOLOGY.md.
struct Counters {
    uint64_t inserts, insert_fail, duplicates, finds, find_hits, probes,
        collisions, kicks, cycles, rollbacks, bfs_searches, bfs_found,
        bfs_exhausted, bfs_nodes, fallbacks, stash_inserts, stash_peak, erases;
    Counters()
        : inserts(0), insert_fail(0), duplicates(0), finds(0), find_hits(0),
          probes(0), collisions(0), kicks(0), cycles(0), rollbacks(0),
          bfs_searches(0), bfs_found(0), bfs_exhausted(0), bfs_nodes(0),
          fallbacks(0), stash_inserts(0), stash_peak(0), erases(0) {}
};

struct Config {
    std::string algo;      // chaining | cuckoo | svc | svc_bfs | hopscotch
    uint64_t slots;        // requested number of main slots (same for all tables)
    int hash_mode;         // HASH_STANDARD or HASH_SCOPE
    int slots_per_bucket;  // SVC tables
    int stash_cap;         // SVC tables
    int max_kicks;         // cuckoo and SVC cyclic kick
    int bfs_depth;         // SVC BFS
    int bfs_queue;         // SVC BFS: maximum number of search nodes
    int hop;               // hopscotch neighbourhood size H (1..32)
    Config()
        : algo("chaining"), slots(64), hash_mode(HASH_SCOPE),
          slots_per_bucket(4), stash_cap(8), max_kicks(32), bfs_depth(4),
          bfs_queue(16), hop(32) {}
};

enum InsertResult { INS_OK = 0, INS_DUP = 1, INS_FAIL = 2 };

class HashTable {
public:
    Counters c;
    virtual ~HashTable() {}
    virtual int insert(const std::string& name, uint32_t scope, int32_t sym) = 0;
    virtual int32_t find(const std::string& name, uint32_t scope) = 0;  // sym or -1
    virtual bool erase(const std::string& name, uint32_t scope) = 0;
    virtual uint64_t size() const = 0;        // live entries
    virtual uint64_t main_slots() const = 0;  // denominator of the load factor
    virtual uint64_t est_bytes() const = 0;   // estimated table storage
    virtual void dump(std::ostream& os) const = 0;             // canonical layout
    virtual std::vector<uint64_t> occupancy_hist() const = 0;  // hist[k] = buckets holding k
    virtual uint64_t stash_size() const { return 0; }
};

// Heap bytes a std::string owns beyond its inline buffer (estimate).
inline uint64_t string_heap(const std::string& s) {
    return s.capacity() > 15 ? s.capacity() + 1 : 0;
}

}  // namespace colliscope
#endif
