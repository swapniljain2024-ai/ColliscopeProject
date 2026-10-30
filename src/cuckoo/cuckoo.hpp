// ColliScope - standard cuckoo hashing: one array, one slot per position,
// two candidate positions per key, random-walk-free deterministic kicking.
#ifndef COLLISCOPE_CUCKOO_HPP
#define COLLISCOPE_CUCKOO_HPP

#include <utility>

#include "../common/table.hpp"

namespace colliscope {

class CuckooTable : public HashTable {
    std::vector<Entry> t_;
    uint64_t n_, live_;
    int mode_, max_kicks_;

    uint64_t p1(uint64_t h1) const { return h1 % n_; }
    uint64_t p2(uint64_t h1) const { return mix(h1) % n_; }

public:
    explicit CuckooTable(const Config& cfg)
        : n_(cfg.slots < 2 ? 2 : cfg.slots), live_(0), mode_(cfg.hash_mode),
          max_kicks_(cfg.max_kicks) {
        t_.resize(n_);
    }

    // Policy: try position 1, then position 2. If both are taken, put the new
    // key in position 1 and move the evicted key to its other position; repeat
    // up to max_kicks times. If the limit is reached every swap is undone, so
    // a failed insertion leaves the table exactly as it was.
    int insert(const std::string& name, uint32_t scope, int32_t sym) {
        uint64_t h = fnv1a(name, scope, mode_);
        uint64_t i1 = p1(h), i2 = p2(h);
        if (t_[i1].is(name, scope)) { t_[i1].sym = sym; ++c.duplicates; return INS_DUP; }
        if (t_[i2].is(name, scope)) { t_[i2].sym = sym; ++c.duplicates; return INS_DUP; }
        ++c.inserts;
        if (!t_[i1].used) { t_[i1] = Entry(name, scope, sym, h); ++live_; return INS_OK; }
        ++c.collisions;
        if (!t_[i2].used) { t_[i2] = Entry(name, scope, sym, h); ++live_; return INS_OK; }

        std::vector<uint64_t> log;
        std::vector<uint64_t> seen;
        Entry cur(name, scope, sym, h);
        uint64_t pos = i1;
        seen.push_back(pos);
        for (int k = 0; k < max_kicks_; ++k) {
            std::swap(cur, t_[pos]);
            log.push_back(pos);
            ++c.kicks;
            uint64_t a = p1(cur.h1), b = p2(cur.h1);
            uint64_t alt = (a == pos) ? b : a;
            if (!t_[alt].used) {
                t_[alt] = cur;
                ++live_;
                return INS_OK;
            }
            bool revisit = false;
            for (size_t s = 0; s < seen.size(); ++s)
                if (seen[s] == alt) revisit = true;
            if (revisit) ++c.cycles;
            else seen.push_back(alt);
            pos = alt;
        }
        for (size_t k = log.size(); k-- > 0;) std::swap(cur, t_[log[k]]);
        ++c.rollbacks;
        ++c.insert_fail;
        return INS_FAIL;
    }

    int32_t find(const std::string& name, uint32_t scope) {
        ++c.finds;
        uint64_t h = fnv1a(name, scope, mode_);
        uint64_t i1 = p1(h);
        ++c.probes;
        if (t_[i1].is(name, scope)) { ++c.find_hits; return t_[i1].sym; }
        uint64_t i2 = p2(h);
        ++c.probes;
        if (t_[i2].is(name, scope)) { ++c.find_hits; return t_[i2].sym; }
        return -1;
    }

    bool erase(const std::string& name, uint32_t scope) {
        uint64_t h = fnv1a(name, scope, mode_);
        uint64_t cand[2] = {p1(h), p2(h)};
        for (int k = 0; k < 2; ++k) {
            if (t_[cand[k]].is(name, scope)) {
                t_[cand[k]] = Entry();
                --live_;
                ++c.erases;
                return true;
            }
        }
        return false;
    }

    uint64_t size() const { return live_; }
    uint64_t main_slots() const { return n_; }
    uint64_t est_bytes() const {
        uint64_t bytes = n_ * sizeof(Entry);
        for (uint64_t i = 0; i < n_; ++i)
            if (t_[i].used) bytes += string_heap(t_[i].name);
        return bytes;
    }
    void dump(std::ostream& os) const {
        for (uint64_t i = 0; i < n_; ++i)
            if (t_[i].used) os << i << ": " << t_[i].name << "@" << t_[i].scope << "\n";
    }
    std::vector<uint64_t> occupancy_hist() const {
        std::vector<uint64_t> h(2, 0);
        for (uint64_t i = 0; i < n_; ++i) ++h[t_[i].used ? 1 : 0];
        return h;
    }
};

}  // namespace colliscope
#endif
