// ColliScope - SVC cuckoo tables: buckets of several slots, two candidate
// buckets per key, and a small overflow stash. Two relocation policies:
//   SVC_CYCLIC  cyclic kick   (algorithm "svc")
//   SVC_BFS     bounded breadth-first search for a relocation path ("svc_bfs")
// "SVC" is the project's name for this table family; the project brief does
// not define an expansion of the acronym, so none is given here.
#ifndef COLLISCOPE_SVC_HPP
#define COLLISCOPE_SVC_HPP

#include <utility>

#include "../common/table.hpp"

namespace colliscope {

enum SvcPolicy { SVC_CYCLIC = 0, SVC_BFS = 1 };

class SvcTable : public HashTable {
    std::vector<Entry> t_;      // nb_ * S_ slots, bucket b owns [b*S_, b*S_+S_)
    std::vector<Entry> stash_;
    uint64_t nb_, live_, cursor_;
    int S_, stash_cap_, mode_, max_kicks_, bfs_depth_, bfs_queue_, policy_;

    struct Node { uint64_t bucket; int parent; int slot; int depth; };

    uint64_t b1(uint64_t h1) const { return h1 % nb_; }
    uint64_t b2(uint64_t h1) const { return mix(h1) % nb_; }
    uint64_t other(const Entry& e, uint64_t b) const {
        uint64_t x = b1(e.h1), y = b2(e.h1);
        return x == b ? y : x;
    }
    int free_slot(uint64_t b) const {
        for (int s = 0; s < S_; ++s)
            if (!t_[b * S_ + s].used) return s;
        return -1;
    }
    Entry* locate(const std::string& name, uint32_t scope, uint64_t h, bool count) {
        uint64_t cand[2] = {b1(h), b2(h)};
        for (int k = 0; k < 2; ++k) {
            if (k == 1 && cand[1] == cand[0]) break;
            for (int s = 0; s < S_; ++s) {
                Entry& e = t_[cand[k] * S_ + s];
                if (!e.used) continue;
                if (count) ++c.probes;
                if (e.is(name, scope)) return &e;
            }
        }
        for (size_t i = 0; i < stash_.size(); ++i) {
            if (count) ++c.probes;
            if (stash_[i].is(name, scope)) return &stash_[i];
        }
        return 0;
    }
    bool to_stash(const Entry& e) {
        if (static_cast<int>(stash_.size()) >= stash_cap_) return false;
        stash_.push_back(e);
        ++c.stash_inserts;
        if (stash_.size() > c.stash_peak) c.stash_peak = stash_.size();
        return true;
    }

    // Cyclic kick: the victim slot index advances by one on every kick
    // (cursor_ mod S). All swaps are undone if neither a free slot nor a
    // stash place is found.
    int insert_cyclic(const Entry& incoming, uint64_t first) {
        std::vector<uint64_t> log, seen;
        Entry cur = incoming;
        uint64_t b = first, saved = cursor_;
        seen.push_back(b);
        for (int k = 0; k < max_kicks_; ++k) {
            int s = static_cast<int>(cursor_ % S_);
            ++cursor_;
            uint64_t idx = b * S_ + s;
            std::swap(cur, t_[idx]);
            log.push_back(idx);
            ++c.kicks;
            uint64_t alt = other(cur, b);
            int fs = free_slot(alt);
            if (fs >= 0) {
                t_[alt * S_ + fs] = cur;
                ++live_;
                return INS_OK;
            }
            bool revisit = false;
            for (size_t i = 0; i < seen.size(); ++i)
                if (seen[i] == alt) revisit = true;
            if (revisit) ++c.cycles;
            else seen.push_back(alt);
            b = alt;
        }
        ++c.fallbacks;
        if (to_stash(cur)) { ++live_; return INS_OK; }
        for (size_t k = log.size(); k-- > 0;) std::swap(cur, t_[log[k]]);
        cursor_ = saved;
        ++c.rollbacks;
        ++c.insert_fail;
        return INS_FAIL;
    }

    // Bounded BFS: nodes are buckets; an edge leads from a bucket to the
    // alternate bucket of one of its entries. The search stops at the first
    // bucket with a free slot, at depth bfs_depth_, or after bfs_queue_ nodes.
    // Nothing is modified until a path has been found.
    int insert_bfs(const Entry& incoming, uint64_t r1, uint64_t r2) {
        ++c.bfs_searches;
        std::vector<Node> nodes;
        Node root1 = {r1, -1, -1, 0};
        nodes.push_back(root1);
        if (r2 != r1) { Node root2 = {r2, -1, -1, 0}; nodes.push_back(root2); }
        c.bfs_nodes += nodes.size();
        int found = -1;
        for (size_t head = 0; head < nodes.size() && found < 0; ++head) {
            Node nd = nodes[head];
            if (nd.depth >= bfs_depth_) continue;
            for (int s = 0; s < S_ && found < 0; ++s) {
                uint64_t alt = other(t_[nd.bucket * S_ + s], nd.bucket);
                if (alt == nd.bucket) continue;
                bool visited = false;
                for (size_t i = 0; i < nodes.size(); ++i)
                    if (nodes[i].bucket == alt) visited = true;
                if (visited) continue;
                if (static_cast<int>(nodes.size()) >= bfs_queue_) break;
                Node child = {alt, static_cast<int>(head), s, nd.depth + 1};
                nodes.push_back(child);
                ++c.bfs_nodes;
                if (free_slot(alt) >= 0) found = static_cast<int>(nodes.size()) - 1;
            }
        }
        if (found >= 0) {
            ++c.bfs_found;
            int n = found;
            while (nodes[n].parent >= 0) {
                int p = nodes[n].parent;
                int fs = free_slot(nodes[n].bucket);
                uint64_t src = nodes[p].bucket * S_ + nodes[n].slot;
                t_[nodes[n].bucket * S_ + fs] = t_[src];
                t_[src] = Entry();
                ++c.kicks;
                n = p;
            }
            t_[nodes[n].bucket * S_ + free_slot(nodes[n].bucket)] = incoming;
            ++live_;
            return INS_OK;
        }
        ++c.bfs_exhausted;
        ++c.fallbacks;
        if (to_stash(incoming)) { ++live_; return INS_OK; }
        ++c.insert_fail;
        return INS_FAIL;
    }

public:
    SvcTable(const Config& cfg, int policy)
        : live_(0), cursor_(0), S_(cfg.slots_per_bucket < 1 ? 1 : cfg.slots_per_bucket),
          stash_cap_(cfg.stash_cap < 0 ? 0 : cfg.stash_cap), mode_(cfg.hash_mode),
          max_kicks_(cfg.max_kicks), bfs_depth_(cfg.bfs_depth),
          bfs_queue_(cfg.bfs_queue), policy_(policy) {
        nb_ = (cfg.slots + S_ - 1) / S_;
        if (nb_ < 2) nb_ = 2;
        t_.resize(nb_ * S_);
    }

    int insert(const std::string& name, uint32_t scope, int32_t sym) {
        uint64_t h = fnv1a(name, scope, mode_);
        Entry* hit = locate(name, scope, h, false);
        if (hit) { hit->sym = sym; ++c.duplicates; return INS_DUP; }
        ++c.inserts;
        uint64_t x = b1(h), y = b2(h);
        Entry e(name, scope, sym, h);
        int fs = free_slot(x);
        if (fs >= 0) { t_[x * S_ + fs] = e; ++live_; return INS_OK; }
        ++c.collisions;
        fs = free_slot(y);
        if (fs >= 0) { t_[y * S_ + fs] = e; ++live_; return INS_OK; }
        return policy_ == SVC_BFS ? insert_bfs(e, x, y) : insert_cyclic(e, x);
    }

    int32_t find(const std::string& name, uint32_t scope) {
        ++c.finds;
        Entry* e = locate(name, scope, fnv1a(name, scope, mode_), true);
        if (!e) return -1;
        ++c.find_hits;
        return e->sym;
    }

    bool erase(const std::string& name, uint32_t scope) {
        uint64_t h = fnv1a(name, scope, mode_);
        for (size_t i = 0; i < stash_.size(); ++i) {
            if (stash_[i].is(name, scope)) {
                stash_.erase(stash_.begin() + i);
                --live_;
                ++c.erases;
                return true;
            }
        }
        Entry* e = locate(name, scope, h, false);
        if (!e) return false;
        *e = Entry();
        --live_;
        ++c.erases;
        return true;
    }

    uint64_t size() const { return live_; }
    uint64_t main_slots() const { return nb_ * S_; }
    uint64_t stash_size() const { return stash_.size(); }
    uint64_t est_bytes() const {
        uint64_t bytes = (nb_ * S_ + stash_cap_) * sizeof(Entry);
        for (size_t i = 0; i < t_.size(); ++i)
            if (t_[i].used) bytes += string_heap(t_[i].name);
        for (size_t i = 0; i < stash_.size(); ++i) bytes += string_heap(stash_[i].name);
        return bytes;
    }
    void dump(std::ostream& os) const {
        for (uint64_t b = 0; b < nb_; ++b)
            for (int s = 0; s < S_; ++s) {
                const Entry& e = t_[b * S_ + s];
                if (e.used) os << "b" << b << "." << s << ": " << e.name << "@" << e.scope << "\n";
            }
        for (size_t i = 0; i < stash_.size(); ++i)
            os << "stash" << i << ": " << stash_[i].name << "@" << stash_[i].scope << "\n";
    }
    std::vector<uint64_t> occupancy_hist() const {
        std::vector<uint64_t> h(S_ + 1, 0);
        for (uint64_t b = 0; b < nb_; ++b) {
            int k = 0;
            for (int s = 0; s < S_; ++s)
                if (t_[b * S_ + s].used) ++k;
            ++h[k];
        }
        return h;
    }
};

}  // namespace colliscope
#endif
