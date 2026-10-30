// ColliScope - hopscotch hashing with neighbourhood size H (at most 32) and a
// 32-bit hop-information mask per home slot. Indices wrap around the array.
#ifndef COLLISCOPE_HOPSCOTCH_HPP
#define COLLISCOPE_HOPSCOTCH_HPP

#include "../common/table.hpp"

namespace colliscope {

class HopscotchTable : public HashTable {
    std::vector<Entry> t_;
    std::vector<uint32_t> mask_;  // bit i of mask_[h]: slot (h+i) mod n holds a key whose home is h
    uint64_t n_, live_;
    int H_, mode_;

public:
    explicit HopscotchTable(const Config& cfg) : live_(0), mode_(cfg.hash_mode) {
        H_ = cfg.hop < 1 ? 1 : (cfg.hop > 32 ? 32 : cfg.hop);
        n_ = cfg.slots < static_cast<uint64_t>(H_) ? H_ : cfg.slots;
        t_.resize(n_);
        mask_.assign(n_, 0);
    }

    int insert(const std::string& name, uint32_t scope, int32_t sym) {
        uint64_t h = fnv1a(name, scope, mode_);
        uint64_t home = h % n_;
        for (int i = 0; i < H_; ++i) {
            if (!((mask_[home] >> i) & 1u)) continue;
            Entry& e = t_[(home + i) % n_];
            if (e.is(name, scope)) { e.sym = sym; ++c.duplicates; return INS_DUP; }
        }
        ++c.inserts;
        if (t_[home].used) ++c.collisions;

        // 1. linear probe for the nearest empty slot
        uint64_t free = 0, dist = 0;
        bool have = false;
        for (uint64_t d = 0; d < n_; ++d) {
            uint64_t i = (home + d) % n_;
            if (!t_[i].used) { free = i; dist = d; have = true; break; }
        }
        if (!have) { ++c.insert_fail; return INS_FAIL; }

        // 2. hop the empty slot back until it is inside home's neighbourhood.
        // Each move keeps the moved key inside its own neighbourhood, so the
        // table stays valid even if this loop gives up.
        while (dist >= static_cast<uint64_t>(H_)) {
            bool moved = false;
            for (int j = H_ - 1; j >= 1 && !moved; --j) {
                uint64_t ch = (free + n_ - j) % n_;
                for (int i = 0; i < j; ++i) {
                    if (!((mask_[ch] >> i) & 1u)) continue;
                    uint64_t src = (ch + i) % n_;
                    t_[free] = t_[src];
                    t_[src] = Entry();
                    mask_[ch] &= ~(1u << i);
                    mask_[ch] |= (1u << j);
                    free = src;
                    dist -= static_cast<uint64_t>(j - i);
                    ++c.kicks;
                    moved = true;
                    break;
                }
            }
            if (!moved) { ++c.insert_fail; return INS_FAIL; }
        }
        t_[free] = Entry(name, scope, sym, h);
        mask_[home] |= (1u << dist);
        ++live_;
        return INS_OK;
    }

    int32_t find(const std::string& name, uint32_t scope) {
        ++c.finds;
        uint64_t home = fnv1a(name, scope, mode_) % n_;
        uint32_t m = mask_[home];
        for (int i = 0; m; ++i, m >>= 1) {
            if (!(m & 1u)) continue;
            ++c.probes;
            const Entry& e = t_[(home + i) % n_];
            if (e.is(name, scope)) { ++c.find_hits; return e.sym; }
        }
        return -1;
    }

    bool erase(const std::string& name, uint32_t scope) {
        uint64_t home = fnv1a(name, scope, mode_) % n_;
        for (int i = 0; i < H_; ++i) {
            if (!((mask_[home] >> i) & 1u)) continue;
            uint64_t idx = (home + i) % n_;
            if (t_[idx].is(name, scope)) {
                t_[idx] = Entry();
                mask_[home] &= ~(1u << i);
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
        uint64_t bytes = n_ * (sizeof(Entry) + sizeof(uint32_t));
        for (uint64_t i = 0; i < n_; ++i)
            if (t_[i].used) bytes += string_heap(t_[i].name);
        return bytes;
    }
    void dump(std::ostream& os) const {
        for (uint64_t i = 0; i < n_; ++i) {
            if (!t_[i].used && !mask_[i]) continue;
            os << i << ":";
            if (t_[i].used) os << " " << t_[i].name << "@" << t_[i].scope;
            os << " mask=" << mask_[i] << "\n";
        }
    }
    std::vector<uint64_t> occupancy_hist() const {
        std::vector<uint64_t> h(2, 0);
        for (uint64_t i = 0; i < n_; ++i) ++h[t_[i].used ? 1 : 0];
        return h;
    }
    // Test helper: every key must be reachable through its home mask.
    bool masks_consistent() const {
        uint64_t seen = 0;
        for (uint64_t home = 0; home < n_; ++home)
            for (int i = 0; i < 32; ++i) {
                if (!((mask_[home] >> i) & 1u)) continue;
                if (i >= H_) return false;
                const Entry& e = t_[(home + i) % n_];
                if (!e.used || e.h1 % n_ != home) return false;
                ++seen;
            }
        return seen == live_;
    }
};

}  // namespace colliscope
#endif
