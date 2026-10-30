// ColliScope - lexical-scope layer on top of any HashTable, the trace format,
// and an independent reference model used to check lookup results.
//
// Trace format (text, one operation per line, '#' starts a comment):
//   ENTER_SCOPE
//   EXIT_SCOPE
//   DECLARE <name> [type] [line]
//   LOOKUP  <name> [line]
#ifndef COLLISCOPE_SCOPED_TABLE_HPP
#define COLLISCOPE_SCOPED_TABLE_HPP

#include <fstream>
#include <memory>
#include <sstream>
#include <unordered_map>
#include <utility>

#include "../chaining/chaining.hpp"
#include "../cuckoo/cuckoo.hpp"
#include "../hopscotch/hopscotch.hpp"
#include "../svc_hash/svc.hpp"
#include "table.hpp"

namespace colliscope {

enum OpKind { OP_ENTER = 0, OP_EXIT = 1, OP_DECLARE = 2, OP_LOOKUP = 3 };

struct Op {
    int kind;
    std::string name;
    std::string type;
    int line;
};

// Returns false and fills err on the first malformed line.
inline bool load_trace(const std::string& path, std::vector<Op>& ops, std::string& err) {
    std::ifstream in(path.c_str());
    if (!in) { err = "cannot open " + path; return false; }
    std::string line;
    int lineno = 0;
    while (std::getline(in, line)) {
        ++lineno;
        if (!line.empty() && line[line.size() - 1] == '\r') line.erase(line.size() - 1);
        std::istringstream ss(line);
        std::string tag;
        if (!(ss >> tag) || tag[0] == '#') continue;
        Op op;
        op.line = 0;
        if (tag == "ENTER_SCOPE") op.kind = OP_ENTER;
        else if (tag == "EXIT_SCOPE") op.kind = OP_EXIT;
        else if (tag == "DECLARE" || tag == "LOOKUP") {
            op.kind = tag == "DECLARE" ? OP_DECLARE : OP_LOOKUP;
            if (!(ss >> op.name)) {
                std::ostringstream e;
                e << "line " << lineno << ": " << tag << " needs an identifier";
                err = e.str();
                return false;
            }
            if (op.kind == OP_DECLARE) ss >> op.type;
        } else {
            std::ostringstream e;
            e << "line " << lineno << ": unknown operation '" << tag << "'";
            err = e.str();
            return false;
        }
        ops.push_back(op);
    }
    return true;
}

inline HashTable* make_table(const Config& cfg) {
    if (cfg.algo == "chaining") return new ChainingTable(cfg);
    if (cfg.algo == "cuckoo") return new CuckooTable(cfg);
    if (cfg.algo == "svc") return new SvcTable(cfg, SVC_CYCLIC);
    if (cfg.algo == "svc_bfs") return new SvcTable(cfg, SVC_BFS);
    if (cfg.algo == "hopscotch") return new HopscotchTable(cfg);
    return 0;
}

// The table key is (identifier, scope id). Scope 0 is the global scope; every
// ENTER_SCOPE takes the next unused id. LOOKUP searches the open scopes from
// the innermost outwards; EXIT_SCOPE erases the declarations of the closed scope.
class ScopedTable {
    struct Decl { std::string name; int32_t sym; };
    Config cfg_;
    std::unique_ptr<HashTable> t_;
    std::vector<uint32_t> stack_;
    std::vector<std::vector<Decl> > decls_;
    uint32_t next_scope_;
    int32_t next_sym_;
    bool grow_;

    // Rebuild policy (only when grow_ is set): double the slot count and
    // re-insert every live declaration, repeating if a re-insert fails.
    bool rebuild() {
        Counters saved = t_->c;
        Config bigger = cfg_;
        bigger.slots = t_->main_slots();
        for (int attempt = 0; attempt < 8; ++attempt) {
            bigger.slots *= 2;
            std::unique_ptr<HashTable> nt(make_table(bigger));
            bool ok = true;
            for (size_t s = 0; s < stack_.size() && ok; ++s)
                for (size_t d = 0; d < decls_[s].size() && ok; ++d)
                    ok = nt->insert(decls_[s][d].name, stack_[s], decls_[s][d].sym) != INS_FAIL;
            if (ok) {
                rebuild_reinserts += nt->size();
                nt->c = saved;
                t_.swap(nt);
                cfg_ = bigger;
                ++rebuilds;
                return true;
            }
        }
        return false;  // the old table is untouched
    }

public:
    uint64_t rebuilds, rebuild_reinserts, invalid_ops, peak_live, max_depth;

    ScopedTable(const Config& cfg, bool grow)
        : cfg_(cfg), t_(make_table(cfg)), next_scope_(1), next_sym_(0), grow_(grow),
          rebuilds(0), rebuild_reinserts(0), invalid_ops(0), peak_live(0), max_depth(1) {
        stack_.push_back(0);
        decls_.push_back(std::vector<Decl>());
    }

    HashTable& table() { return *t_; }
    uint32_t current_scope() const { return stack_.back(); }
    size_t depth() const { return stack_.size(); }

    void enter() {
        stack_.push_back(next_scope_++);
        decls_.push_back(std::vector<Decl>());
        if (stack_.size() > max_depth) max_depth = stack_.size();
    }

    bool exit() {
        if (stack_.size() == 1) { ++invalid_ops; return false; }
        std::vector<Decl>& d = decls_.back();
        for (size_t i = 0; i < d.size(); ++i) t_->erase(d[i].name, stack_.back());
        decls_.pop_back();
        stack_.pop_back();
        return true;
    }

    int declare(const std::string& name) {
        int32_t sym = next_sym_++;
        int r = t_->insert(name, stack_.back(), sym);
        if (r == INS_FAIL && grow_ && rebuild()) r = t_->insert(name, stack_.back(), sym);
        if (r == INS_OK) {
            Decl d = {name, sym};
            decls_.back().push_back(d);
            if (t_->size() > peak_live) peak_live = t_->size();
        }
        return r;
    }

    // Scope id of the innermost visible declaration, or -1.
    int64_t lookup(const std::string& name) {
        for (size_t i = stack_.size(); i-- > 0;)
            if (t_->find(name, stack_[i]) >= 0) return stack_[i];
        return -1;
    }
};

// Reference model: a map from identifier to the stack of scopes declaring it.
// It shares no code with the tables above.
class ReferenceModel {
    std::unordered_map<std::string, std::vector<uint32_t> > m_;
    std::vector<uint32_t> stack_;
    std::vector<std::vector<std::string> > decls_;
    uint32_t next_;

public:
    uint64_t live, peak_live;
    ReferenceModel() : next_(1), live(0), peak_live(0) {
        stack_.push_back(0);
        decls_.push_back(std::vector<std::string>());
    }
    void enter() {
        stack_.push_back(next_++);
        decls_.push_back(std::vector<std::string>());
    }
    void exit() {
        if (stack_.size() == 1) return;
        for (size_t i = 0; i < decls_.back().size(); ++i) {
            m_[decls_.back()[i]].pop_back();
            --live;
        }
        decls_.pop_back();
        stack_.pop_back();
    }
    void declare(const std::string& name) {
        std::vector<uint32_t>& v = m_[name];
        if (!v.empty() && v.back() == stack_.back()) return;  // redeclaration
        v.push_back(stack_.back());
        decls_.back().push_back(name);
        if (++live > peak_live) peak_live = live;
    }
    int64_t lookup(const std::string& name) const {
        std::unordered_map<std::string, std::vector<uint32_t> >::const_iterator it = m_.find(name);
        if (it == m_.end() || it->second.empty()) return -1;
        return it->second.back();
    }
};

}  // namespace colliscope
#endif
