// ColliScope - separate chaining: a bucket array of singly linked chains.
#ifndef COLLISCOPE_CHAINING_HPP
#define COLLISCOPE_CHAINING_HPP

#include "../common/table.hpp"

namespace colliscope {

class ChainingTable : public HashTable {
    struct Node {
        Entry e;
        Node* next;
    };
    std::vector<Node*> buckets_;
    uint64_t n_, live_;
    int mode_;

public:
    explicit ChainingTable(const Config& cfg)
        : n_(cfg.slots < 1 ? 1 : cfg.slots), live_(0), mode_(cfg.hash_mode) {
        buckets_.assign(n_, static_cast<Node*>(0));
    }
    ~ChainingTable() {
        for (uint64_t i = 0; i < n_; ++i) {
            Node* p = buckets_[i];
            while (p) {
                Node* q = p->next;
                delete p;
                p = q;
            }
        }
    }

    // New entries go to the head of the chain.
    int insert(const std::string& name, uint32_t scope, int32_t sym) {
        uint64_t h = fnv1a(name, scope, mode_);
        uint64_t b = h % n_;
        for (Node* p = buckets_[b]; p; p = p->next) {
            if (p->e.is(name, scope)) {
                p->e.sym = sym;
                ++c.duplicates;
                return INS_DUP;
            }
        }
        ++c.inserts;
        if (buckets_[b]) ++c.collisions;
        Node* nd = new Node();
        nd->e = Entry(name, scope, sym, h);
        nd->next = buckets_[b];
        buckets_[b] = nd;
        ++live_;
        return INS_OK;
    }

    int32_t find(const std::string& name, uint32_t scope) {
        ++c.finds;
        uint64_t b = fnv1a(name, scope, mode_) % n_;
        for (Node* p = buckets_[b]; p; p = p->next) {
            ++c.probes;
            if (p->e.is(name, scope)) {
                ++c.find_hits;
                return p->e.sym;
            }
        }
        return -1;
    }

    bool erase(const std::string& name, uint32_t scope) {
        uint64_t b = fnv1a(name, scope, mode_) % n_;
        Node** link = &buckets_[b];
        while (*link) {
            if ((*link)->e.is(name, scope)) {
                Node* dead = *link;
                *link = dead->next;
                delete dead;
                --live_;
                ++c.erases;
                return true;
            }
            link = &(*link)->next;
        }
        return false;
    }

    uint64_t size() const { return live_; }
    uint64_t main_slots() const { return n_; }
    uint64_t est_bytes() const {
        uint64_t bytes = n_ * sizeof(Node*);
        for (uint64_t i = 0; i < n_; ++i)
            for (Node* p = buckets_[i]; p; p = p->next)
                bytes += sizeof(Node) + string_heap(p->e.name);
        return bytes;
    }
    void dump(std::ostream& os) const {
        for (uint64_t i = 0; i < n_; ++i) {
            if (!buckets_[i]) continue;
            os << "b" << i << ":";
            for (Node* p = buckets_[i]; p; p = p->next)
                os << " " << p->e.name << "@" << p->e.scope;
            os << "\n";
        }
    }
    std::vector<uint64_t> occupancy_hist() const {
        std::vector<uint64_t> h;
        for (uint64_t i = 0; i < n_; ++i) {
            uint64_t len = 0;
            for (Node* p = buckets_[i]; p; p = p->next) ++len;
            if (h.size() <= len) h.resize(len + 1, 0);
            ++h[len];
        }
        return h;
    }
};

}  // namespace colliscope
#endif
