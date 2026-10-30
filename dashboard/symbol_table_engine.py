"""ColliScope Python engine.

A line-for-line Python counterpart of the C++ tables in ``src/``. It produces the
same hash values, the same table layout and the same counters as the native
code (checked by tests/python/test_parity.py) and, in addition, records an
event list for every operation so the dashboard can show what the algorithm did.

The interactive lab runs this engine. Timing results come from the native
benchmark, never from this module.
"""
from __future__ import annotations

import copy

M64 = (1 << 64) - 1
FNV_OFFSET = 14695981039346656037
FNV_PRIME = 1099511628211

ALGORITHMS = {
    "chaining": "Separate Chaining",
    "cuckoo": "Standard Cuckoo",
    "svc": "SVC Cuckoo (cyclic kick + stash)",
    "svc_bfs": "SVC Cuckoo (bounded BFS)",
    "hopscotch": "Hopscotch",
}
HASHES = {"standard": "Standard FNV-1a (identifier only)",
          "scope": "Scope-aware FNV-1a (identifier + scope id)"}
COUNTER_NAMES = ["inserts", "insert_fail", "duplicates", "finds", "find_hits", "probes",
                 "collisions", "kicks", "cycles", "rollbacks", "bfs_searches", "bfs_found",
                 "bfs_exhausted", "bfs_nodes", "fallbacks", "stash_inserts", "stash_peak",
                 "erases"]
INS_OK, INS_DUP, INS_FAIL = 0, 1, 2


class TraceError(ValueError):
    """A trace line that cannot be interpreted."""


# ------------------------------------------------------------------ hashing
def fnv1a(name: str, scope: int, mode: str) -> int:
    h = FNV_OFFSET
    for b in name.encode("utf-8"):
        h = ((h ^ b) * FNV_PRIME) & M64
    if mode == "scope":
        for i in range(4):
            h = ((h ^ ((scope >> (8 * i)) & 0xFF)) * FNV_PRIME) & M64
    return h


def mix(x: int) -> int:
    x ^= 0x9E3779B97F4A7C15
    x ^= x >> 30
    x = (x * 0xBF58476D1CE4E5B9) & M64
    x ^= x >> 27
    x = (x * 0x94D049BB133111EB) & M64
    x ^= x >> 31
    return x


class Entry:
    __slots__ = ("name", "scope", "sym", "h1")

    def __init__(self, name, scope, sym, h1):
        self.name, self.scope, self.sym, self.h1 = name, scope, sym, h1

    def is_(self, name, scope):
        return self.scope == scope and self.name == name

    def view(self):
        return {"name": self.name, "scope": self.scope, "sym": self.sym}


def default_config(**kw):
    cfg = {"algo": "chaining", "slots": 16, "hash": "scope", "slots_per_bucket": 4,
           "stash_cap": 8, "max_kicks": 32, "bfs_depth": 4, "bfs_queue": 16, "hop": 32}
    cfg.update(kw)
    return cfg


def validate_config(cfg):
    """Return a list of human-readable problems (empty when the config is usable)."""
    bad = []
    if cfg.get("algo") not in ALGORITHMS:
        bad.append("unknown algorithm %r" % cfg.get("algo"))
    if cfg.get("hash") not in HASHES:
        bad.append("hash must be 'standard' or 'scope'")
    if int(cfg.get("slots", 0)) < 1:
        bad.append("slots must be at least 1")
    if int(cfg.get("slots_per_bucket", 4)) < 1:
        bad.append("slots per bucket must be at least 1")
    if int(cfg.get("stash_cap", 8)) < 0:
        bad.append("stash capacity cannot be negative")
    if int(cfg.get("max_kicks", 32)) < 1:
        bad.append("max kicks must be at least 1")
    if int(cfg.get("bfs_depth", 4)) < 1:
        bad.append("BFS depth must be at least 1")
    if int(cfg.get("bfs_queue", 16)) < 2:
        bad.append("BFS queue must be at least 2 (the two root buckets)")
    if not 1 <= int(cfg.get("hop", 32)) <= 32:
        bad.append("hopscotch H must be between 1 and 32")
    return bad


class Table:
    kind = ""

    def __init__(self, cfg):
        self.cfg = cfg
        self.mode = cfg["hash"]
        self.c = dict.fromkeys(COUNTER_NAMES, 0)
        self.ev = None  # list while events are being recorded
        self.live = 0

    def emit(self, kind, **kw):
        if self.ev is not None:
            kw["e"] = kind
            self.ev.append(kw)

    def size(self):
        return self.live

    def stash_size(self):
        return 0


# ----------------------------------------------------------------- chaining
class ChainingTable(Table):
    kind = "chaining"

    def __init__(self, cfg):
        super().__init__(cfg)
        self.n = max(1, int(cfg["slots"]))
        self.buckets = [[] for _ in range(self.n)]

    def candidates(self, name, scope):
        h = fnv1a(name, scope, self.mode)
        return {"h1": h, "cands": [("b", h % self.n)]}

    def insert(self, name, scope, sym):
        h = fnv1a(name, scope, self.mode)
        b = h % self.n
        self.emit("hash", name=name, scope=scope, h1=h, cands=[("b", b)])
        chain = self.buckets[b]
        for e in chain:
            if e.is_(name, scope):
                e.sym = sym
                self.c["duplicates"] += 1
                self.emit("dup", loc=("b", b))
                return INS_DUP
        self.c["inserts"] += 1
        if chain:
            self.c["collisions"] += 1
            self.emit("collision", loc=("b", b), detail="bucket already holds %d entr%s"
                      % (len(chain), "y" if len(chain) == 1 else "ies"))
        chain.insert(0, Entry(name, scope, sym, h))
        self.live += 1
        self.emit("place", loc=("b", b, 0), name=name, detail="head of chain, length now %d" % len(chain))
        return INS_OK

    def find(self, name, scope):
        self.c["finds"] += 1
        h = fnv1a(name, scope, self.mode)
        b = h % self.n
        self.emit("hash", name=name, scope=scope, h1=h, cands=[("b", b)])
        for k, e in enumerate(self.buckets[b]):
            self.c["probes"] += 1
            self.emit("probe", loc=("b", b, k))
            if e.is_(name, scope):
                self.c["find_hits"] += 1
                self.emit("hit", loc=("b", b, k))
                return e.sym
        return -1

    def erase(self, name, scope):
        b = fnv1a(name, scope, self.mode) % self.n
        for k, e in enumerate(self.buckets[b]):
            if e.is_(name, scope):
                del self.buckets[b][k]
                self.live -= 1
                self.c["erases"] += 1
                self.emit("erase", loc=("b", b, k), name=name, scope=scope)
                return True
        return False

    def main_slots(self):
        return self.n

    def dump(self):
        out = []
        for i, chain in enumerate(self.buckets):
            if chain:
                out.append("b%d:" % i + "".join(" %s@%d" % (e.name, e.scope) for e in chain))
        return "".join(line + "\n" for line in out)

    def occupancy_hist(self):
        hist = []
        for chain in self.buckets:
            while len(hist) <= len(chain):
                hist.append(0)
            hist[len(chain)] += 1
        return hist

    def snapshot(self):
        return {"kind": "chaining", "buckets": [[e.view() for e in ch] for ch in self.buckets]}


# ------------------------------------------------------------------- cuckoo
class CuckooTable(Table):
    kind = "cuckoo"

    def __init__(self, cfg):
        super().__init__(cfg)
        self.n = max(2, int(cfg["slots"]))
        self.t = [None] * self.n
        self.max_kicks = int(cfg["max_kicks"])

    def p1(self, h):
        return h % self.n

    def p2(self, h):
        return mix(h) % self.n

    def candidates(self, name, scope):
        h = fnv1a(name, scope, self.mode)
        return {"h1": h, "h2": mix(h), "cands": [("s", self.p1(h)), ("s", self.p2(h))]}

    def insert(self, name, scope, sym):
        h = fnv1a(name, scope, self.mode)
        i1, i2 = self.p1(h), self.p2(h)
        self.emit("hash", name=name, scope=scope, h1=h, h2=mix(h), cands=[("s", i1), ("s", i2)])
        for i in (i1, i2):
            if self.t[i] is not None and self.t[i].is_(name, scope):
                self.t[i].sym = sym
                self.c["duplicates"] += 1
                self.emit("dup", loc=("s", i))
                return INS_DUP
        self.c["inserts"] += 1
        if self.t[i1] is None:
            self.t[i1] = Entry(name, scope, sym, h)
            self.live += 1
            self.emit("place", loc=("s", i1), name=name, detail="first candidate was empty")
            return INS_OK
        self.c["collisions"] += 1
        self.emit("collision", loc=("s", i1), detail="first candidate holds %s@%d"
                  % (self.t[i1].name, self.t[i1].scope))
        if self.t[i2] is None:
            self.t[i2] = Entry(name, scope, sym, h)
            self.live += 1
            self.emit("place", loc=("s", i2), name=name, detail="second candidate was empty")
            return INS_OK
        log, seen = [], [i1]
        cur = Entry(name, scope, sym, h)
        pos = i1
        for _ in range(self.max_kicks):
            cur, self.t[pos] = self.t[pos], cur
            log.append(pos)
            self.c["kicks"] += 1
            a, b = self.p1(cur.h1), self.p2(cur.h1)
            alt = b if a == pos else a
            self.emit("kick", loc=("s", pos), to=("s", alt), name=cur.name, scope=cur.scope,
                      by=self.t[pos].name)
            if self.t[alt] is None:
                self.t[alt] = cur
                self.live += 1
                self.emit("place", loc=("s", alt), name=cur.name, detail="evicted key lands in its other candidate")
                return INS_OK
            if alt in seen:
                self.c["cycles"] += 1
                self.emit("cycle", loc=("s", alt))
            else:
                seen.append(alt)
            pos = alt
        for p in reversed(log):
            cur, self.t[p] = self.t[p], cur
        self.c["rollbacks"] += 1
        self.c["insert_fail"] += 1
        self.emit("rollback", detail="kick limit %d reached; %d swaps undone" % (self.max_kicks, len(log)))
        self.emit("fail", name=name)
        return INS_FAIL

    def find(self, name, scope):
        self.c["finds"] += 1
        h = fnv1a(name, scope, self.mode)
        i1, i2 = self.p1(h), self.p2(h)
        self.emit("hash", name=name, scope=scope, h1=h, h2=mix(h), cands=[("s", i1), ("s", i2)])
        for i in (i1, i2):
            self.c["probes"] += 1
            self.emit("probe", loc=("s", i))
            if self.t[i] is not None and self.t[i].is_(name, scope):
                self.c["find_hits"] += 1
                self.emit("hit", loc=("s", i))
                return self.t[i].sym
        return -1

    def erase(self, name, scope):
        h = fnv1a(name, scope, self.mode)
        for i in (self.p1(h), self.p2(h)):
            if self.t[i] is not None and self.t[i].is_(name, scope):
                self.t[i] = None
                self.live -= 1
                self.c["erases"] += 1
                self.emit("erase", loc=("s", i), name=name, scope=scope)
                return True
        return False

    def main_slots(self):
        return self.n

    def dump(self):
        return "".join("%d: %s@%d\n" % (i, e.name, e.scope) for i, e in enumerate(self.t) if e)

    def occupancy_hist(self):
        used = sum(1 for e in self.t if e)
        return [self.n - used, used]

    def snapshot(self):
        return {"kind": "cuckoo", "slots": [e.view() if e else None for e in self.t]}


# ---------------------------------------------------------------------- SVC
class SvcTable(Table):
    kind = "svc"

    def __init__(self, cfg, bfs=False):
        super().__init__(cfg)
        self.S = max(1, int(cfg["slots_per_bucket"]))
        self.nb = max(2, (int(cfg["slots"]) + self.S - 1) // self.S)
        self.t = [None] * (self.nb * self.S)
        self.stash = []
        self.stash_cap = max(0, int(cfg["stash_cap"]))
        self.max_kicks = int(cfg["max_kicks"])
        self.bfs_depth = int(cfg["bfs_depth"])
        self.bfs_queue = int(cfg["bfs_queue"])
        self.bfs = bfs
        self.cursor = 0

    def b1(self, h):
        return h % self.nb

    def b2(self, h):
        return mix(h) % self.nb

    def other(self, e, b):
        x, y = self.b1(e.h1), self.b2(e.h1)
        return y if x == b else x

    def free_slot(self, b):
        for s in range(self.S):
            if self.t[b * self.S + s] is None:
                return s
        return -1

    def candidates(self, name, scope):
        h = fnv1a(name, scope, self.mode)
        return {"h1": h, "h2": mix(h), "cands": [("B", self.b1(h)), ("B", self.b2(h))]}

    def _locate(self, name, scope, h, count):
        x, y = self.b1(h), self.b2(h)
        for b in ((x,) if x == y else (x, y)):
            for s in range(self.S):
                e = self.t[b * self.S + s]
                if e is None:
                    continue
                if count:
                    self.c["probes"] += 1
                    self.emit("probe", loc=("B", b, s))
                if e.is_(name, scope):
                    return ("B", b, s)
        for k, e in enumerate(self.stash):
            if count:
                self.c["probes"] += 1
                self.emit("probe", loc=("stash", k))
            if e.is_(name, scope):
                return ("stash", k)
        return None

    def _get(self, loc):
        return self.stash[loc[1]] if loc[0] == "stash" else self.t[loc[1] * self.S + loc[2]]

    def _to_stash(self, e):
        if len(self.stash) >= self.stash_cap:
            self.emit("stash_full", detail="stash holds %d of %d" % (len(self.stash), self.stash_cap))
            return False
        self.stash.append(e)
        self.c["stash_inserts"] += 1
        self.c["stash_peak"] = max(self.c["stash_peak"], len(self.stash))
        self.emit("stash", loc=("stash", len(self.stash) - 1), name=e.name, scope=e.scope)
        return True

    def insert(self, name, scope, sym):
        h = fnv1a(name, scope, self.mode)
        x, y = self.b1(h), self.b2(h)
        self.emit("hash", name=name, scope=scope, h1=h, h2=mix(h), cands=[("B", x), ("B", y)])
        hit = self._locate(name, scope, h, False)
        if hit:
            self._get(hit).sym = sym
            self.c["duplicates"] += 1
            self.emit("dup", loc=hit)
            return INS_DUP
        self.c["inserts"] += 1
        e = Entry(name, scope, sym, h)
        fs = self.free_slot(x)
        if fs >= 0:
            self.t[x * self.S + fs] = e
            self.live += 1
            self.emit("place", loc=("B", x, fs), name=name, detail="free slot in first candidate bucket")
            return INS_OK
        self.c["collisions"] += 1
        self.emit("collision", loc=("B", x), detail="first candidate bucket is full")
        fs = self.free_slot(y)
        if fs >= 0:
            self.t[y * self.S + fs] = e
            self.live += 1
            self.emit("place", loc=("B", y, fs), name=name, detail="free slot in second candidate bucket")
            return INS_OK
        self.emit("both_full", cands=[("B", x), ("B", y)])
        return self._insert_bfs(e, x, y) if self.bfs else self._insert_cyclic(e, x)

    def _insert_cyclic(self, incoming, first):
        S = self.S
        log, seen = [], [first]
        cur, b, saved = incoming, first, self.cursor
        for _ in range(self.max_kicks):
            s = self.cursor % S
            self.cursor += 1
            idx = b * S + s
            cur, self.t[idx] = self.t[idx], cur
            log.append(idx)
            self.c["kicks"] += 1
            alt = self.other(cur, b)
            self.emit("kick", loc=("B", b, s), to=("B", alt), name=cur.name, scope=cur.scope,
                      by=self.t[idx].name)
            fs = self.free_slot(alt)
            if fs >= 0:
                self.t[alt * S + fs] = cur
                self.live += 1
                self.emit("place", loc=("B", alt, fs), name=cur.name, detail="evicted key lands in its other bucket")
                return INS_OK
            if alt in seen:
                self.c["cycles"] += 1
                self.emit("cycle", loc=("B", alt))
            else:
                seen.append(alt)
            b = alt
        self.c["fallbacks"] += 1
        self.emit("fallback", detail="kick limit %d reached; trying the stash" % self.max_kicks)
        if self._to_stash(cur):
            self.live += 1
            return INS_OK
        for idx in reversed(log):
            cur, self.t[idx] = self.t[idx], cur
        self.cursor = saved
        self.c["rollbacks"] += 1
        self.c["insert_fail"] += 1
        self.emit("rollback", detail="%d swaps undone" % len(log))
        self.emit("fail", name=incoming.name)
        return INS_FAIL

    def _insert_bfs(self, incoming, r1, r2):
        S = self.S
        self.c["bfs_searches"] += 1
        nodes = [[r1, -1, -1, 0]]
        if r2 != r1:
            nodes.append([r2, -1, -1, 0])
        self.c["bfs_nodes"] += len(nodes)
        for n in nodes:
            self.emit("bfs_node", bucket=n[0], parent=None, depth=0)
        found, head = -1, 0
        while head < len(nodes) and found < 0:
            bucket, _, _, depth = nodes[head]
            if depth < self.bfs_depth:
                for s in range(S):
                    alt = self.other(self.t[bucket * S + s], bucket)
                    if alt == bucket or any(n[0] == alt for n in nodes):
                        continue
                    if len(nodes) >= self.bfs_queue:
                        self.emit("bfs_budget", detail="queue limit %d reached" % self.bfs_queue)
                        break
                    nodes.append([alt, head, s, depth + 1])
                    self.c["bfs_nodes"] += 1
                    self.emit("bfs_node", bucket=alt, parent=bucket, depth=depth + 1,
                              via=self.t[bucket * S + s].name)
                    if self.free_slot(alt) >= 0:
                        found = len(nodes) - 1
                        break
            head += 1
        if found >= 0:
            self.c["bfs_found"] += 1
            path, n = [], found
            while n >= 0:
                path.append(nodes[n][0])
                n = nodes[n][1]
            self.emit("bfs_path", buckets=list(reversed(path)))
            n = found
            while nodes[n][1] >= 0:
                p = nodes[n][1]
                fs = self.free_slot(nodes[n][0])
                src = nodes[p][0] * S + nodes[n][2]
                moved = self.t[src]
                self.t[nodes[n][0] * S + fs] = moved
                self.t[src] = None
                self.c["kicks"] += 1
                self.emit("move", loc=("B", nodes[p][0], nodes[n][2]), to=("B", nodes[n][0], fs),
                          name=moved.name, scope=moved.scope)
                n = p
            fs = self.free_slot(nodes[n][0])
            self.t[nodes[n][0] * S + fs] = incoming
            self.live += 1
            self.emit("place", loc=("B", nodes[n][0], fs), name=incoming.name,
                      detail="slot freed by the BFS path")
            return INS_OK
        self.c["bfs_exhausted"] += 1
        self.c["fallbacks"] += 1
        self.emit("bfs_exhausted", detail="no free bucket within depth %d / %d nodes (visited %d)"
                  % (self.bfs_depth, self.bfs_queue, len(nodes)))
        self.emit("fallback", detail="trying the stash")
        if self._to_stash(incoming):
            self.live += 1
            return INS_OK
        self.c["insert_fail"] += 1
        self.emit("fail", name=incoming.name)
        return INS_FAIL

    def find(self, name, scope):
        self.c["finds"] += 1
        h = fnv1a(name, scope, self.mode)
        self.emit("hash", name=name, scope=scope, h1=h, h2=mix(h),
                  cands=[("B", self.b1(h)), ("B", self.b2(h))])
        loc = self._locate(name, scope, h, True)
        if loc is None:
            return -1
        self.c["find_hits"] += 1
        self.emit("hit", loc=loc)
        return self._get(loc).sym

    def erase(self, name, scope):
        h = fnv1a(name, scope, self.mode)
        for k, e in enumerate(self.stash):
            if e.is_(name, scope):
                del self.stash[k]
                self.live -= 1
                self.c["erases"] += 1
                self.emit("erase", loc=("stash", k), name=name, scope=scope)
                return True
        loc = self._locate(name, scope, h, False)
        if loc is None:
            return False
        self.t[loc[1] * self.S + loc[2]] = None
        self.live -= 1
        self.c["erases"] += 1
        self.emit("erase", loc=loc, name=name, scope=scope)
        return True

    def main_slots(self):
        return self.nb * self.S

    def stash_size(self):
        return len(self.stash)

    def dump(self):
        out = []
        for b in range(self.nb):
            for s in range(self.S):
                e = self.t[b * self.S + s]
                if e:
                    out.append("b%d.%d: %s@%d\n" % (b, s, e.name, e.scope))
        for k, e in enumerate(self.stash):
            out.append("stash%d: %s@%d\n" % (k, e.name, e.scope))
        return "".join(out)

    def occupancy_hist(self):
        hist = [0] * (self.S + 1)
        for b in range(self.nb):
            hist[sum(1 for s in range(self.S) if self.t[b * self.S + s])] += 1
        return hist

    def snapshot(self):
        S = self.S
        return {"kind": "svc", "bfs": self.bfs,
                "buckets": [[(self.t[b * S + s].view() if self.t[b * S + s] else None) for s in range(S)]
                            for b in range(self.nb)],
                "stash": [e.view() for e in self.stash], "stash_cap": self.stash_cap}


# ---------------------------------------------------------------- hopscotch
class HopscotchTable(Table):
    kind = "hopscotch"

    def __init__(self, cfg):
        super().__init__(cfg)
        self.H = min(32, max(1, int(cfg["hop"])))
        self.n = max(self.H, int(cfg["slots"]))
        self.t = [None] * self.n
        self.mask = [0] * self.n

    def candidates(self, name, scope):
        h = fnv1a(name, scope, self.mode)
        return {"h1": h, "cands": [("s", h % self.n)]}

    def insert(self, name, scope, sym):
        n, H = self.n, self.H
        h = fnv1a(name, scope, self.mode)
        home = h % n
        self.emit("hash", name=name, scope=scope, h1=h, cands=[("s", home)], hood=(home, H))
        for i in range(H):
            if not (self.mask[home] >> i) & 1:
                continue
            e = self.t[(home + i) % n]
            if e.is_(name, scope):
                e.sym = sym
                self.c["duplicates"] += 1
                self.emit("dup", loc=("s", (home + i) % n))
                return INS_DUP
        self.c["inserts"] += 1
        if self.t[home] is not None:
            self.c["collisions"] += 1
            self.emit("collision", loc=("s", home), detail="home slot holds %s@%d"
                      % (self.t[home].name, self.t[home].scope))
        free = dist = -1
        for d in range(n):
            i = (home + d) % n
            if self.t[i] is None:
                free, dist = i, d
                break
        if free < 0:
            self.c["insert_fail"] += 1
            self.emit("fail", name=name, detail="no empty slot in the table")
            return INS_FAIL
        self.emit("free_found", loc=("s", free), detail="nearest empty slot is %d away from home" % dist)
        while dist >= H:
            moved = False
            for j in range(H - 1, 0, -1):
                ch = (free + n - j) % n
                for i in range(j):
                    if not (self.mask[ch] >> i) & 1:
                        continue
                    src = (ch + i) % n
                    old_mask = self.mask[ch]
                    self.t[free] = self.t[src]
                    self.t[src] = None
                    self.mask[ch] &= ~(1 << i)
                    self.mask[ch] |= 1 << j
                    self.c["kicks"] += 1
                    self.emit("move", loc=("s", src), to=("s", free), name=self.t[free].name,
                              scope=self.t[free].scope,
                              detail="home %d: hop mask %s -> %s" % (ch, bin(old_mask), bin(self.mask[ch])))
                    free = src
                    dist -= j - i
                    moved = True
                    break
                if moved:
                    break
            if not moved:
                self.c["insert_fail"] += 1
                self.emit("fail", name=name, detail="empty slot cannot be brought inside the neighbourhood")
                return INS_FAIL
        old_mask = self.mask[home]
        self.t[free] = Entry(name, scope, sym, h)
        self.mask[home] |= 1 << dist
        self.live += 1
        self.emit("place", loc=("s", free), name=name,
                  detail="offset %d from home %d: hop mask %s -> %s" % (dist, home, bin(old_mask), bin(self.mask[home])))
        return INS_OK

    def find(self, name, scope):
        self.c["finds"] += 1
        h = fnv1a(name, scope, self.mode)
        home = h % self.n
        self.emit("hash", name=name, scope=scope, h1=h, cands=[("s", home)], hood=(home, self.H))
        m, i = self.mask[home], 0
        while m:
            if m & 1:
                self.c["probes"] += 1
                idx = (home + i) % self.n
                self.emit("probe", loc=("s", idx))
                if self.t[idx].is_(name, scope):
                    self.c["find_hits"] += 1
                    self.emit("hit", loc=("s", idx))
                    return self.t[idx].sym
            m >>= 1
            i += 1
        return -1

    def erase(self, name, scope):
        home = fnv1a(name, scope, self.mode) % self.n
        for i in range(self.H):
            if not (self.mask[home] >> i) & 1:
                continue
            idx = (home + i) % self.n
            if self.t[idx].is_(name, scope):
                self.t[idx] = None
                self.mask[home] &= ~(1 << i)
                self.live -= 1
                self.c["erases"] += 1
                self.emit("erase", loc=("s", idx), name=name, scope=scope)
                return True
        return False

    def main_slots(self):
        return self.n

    def dump(self):
        out = []
        for i in range(self.n):
            if self.t[i] is None and not self.mask[i]:
                continue
            line = "%d:" % i
            if self.t[i]:
                line += " %s@%d" % (self.t[i].name, self.t[i].scope)
            out.append(line + " mask=%d\n" % self.mask[i])
        return "".join(out)

    def occupancy_hist(self):
        used = sum(1 for e in self.t if e)
        return [self.n - used, used]

    def masks_consistent(self):
        seen = 0
        for home in range(self.n):
            for i in range(32):
                if not (self.mask[home] >> i) & 1:
                    continue
                e = self.t[(home + i) % self.n]
                if i >= self.H or e is None or e.h1 % self.n != home:
                    return False
                seen += 1
        return seen == self.live

    def snapshot(self):
        return {"kind": "hopscotch", "H": self.H, "masks": list(self.mask),
                "slots": [e.view() if e else None for e in self.t],
                "homes": [(e.h1 % self.n) if e else None for e in self.t]}


def make_table(cfg):
    algo = cfg["algo"]
    if algo == "chaining":
        return ChainingTable(cfg)
    if algo == "cuckoo":
        return CuckooTable(cfg)
    if algo == "svc":
        return SvcTable(cfg, bfs=False)
    if algo == "svc_bfs":
        return SvcTable(cfg, bfs=True)
    if algo == "hopscotch":
        return HopscotchTable(cfg)
    raise ValueError("unknown algorithm %r" % algo)


# ------------------------------------------------------------------- traces
def parse_trace(text):
    """Parse trace text into a list of op dicts. Raises TraceError with the line number."""
    ops = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        parts = raw.split()
        if not parts or parts[0].startswith("#"):
            continue
        tag = parts[0]
        if tag in ("ENTER_SCOPE", "EXIT_SCOPE"):
            ops.append({"kind": tag, "name": "", "type": "", "line": 0})
        elif tag in ("DECLARE", "LOOKUP"):
            if len(parts) < 2:
                raise TraceError("line %d: %s needs an identifier" % (lineno, tag))
            typ, line = "", 0
            rest = parts[2:]
            if tag == "DECLARE" and rest:
                typ, rest = rest[0], rest[1:]
            if rest and rest[0].isdigit():
                line = int(rest[0])
            ops.append({"kind": tag, "name": parts[1], "type": typ, "line": line})
        else:
            raise TraceError("line %d: unknown operation %r" % (lineno, tag))
    return ops


def format_trace(ops):
    out = []
    for op in ops:
        line = (" %d" % op["line"]) if op.get("line") else ""
        if op["kind"] == "DECLARE":
            out.append("DECLARE %s %s%s" % (op["name"], op.get("type") or "int", line))
        elif op["kind"] == "LOOKUP":
            out.append("LOOKUP %s%s" % (op["name"], line))
        else:
            out.append(op["kind"])
    return "\n".join(out) + "\n"


class ReferenceModel:
    """Independent model of lexical scoping: identifier -> stack of declaring scopes."""

    def __init__(self):
        self.m, self.stack, self.decls, self.next = {}, [0], [[]], 1
        self.live = self.peak_live = 0

    def enter(self):
        self.stack.append(self.next)
        self.next += 1
        self.decls.append([])

    def exit(self):
        if len(self.stack) == 1:
            return
        for name in self.decls.pop():
            self.m[name].pop()
            self.live -= 1
        self.stack.pop()

    def declare(self, name):
        v = self.m.setdefault(name, [])
        if v and v[-1] == self.stack[-1]:
            return
        v.append(self.stack[-1])
        self.decls[-1].append(name)
        self.live += 1
        self.peak_live = max(self.peak_live, self.live)

    def lookup(self, name):
        v = self.m.get(name)
        return v[-1] if v else -1


class ScopedTable:
    """Lexical scopes over a hash table keyed by (identifier, scope id)."""

    def __init__(self, cfg, grow=False):
        self.cfg = dict(cfg)
        self.t = make_table(self.cfg)
        self.stack, self.decls = [0], [[]]
        self.parents = {0: None}
        self.symbols = []   # every declaration ever made: dict(sym, name, type, scope, line, active)
        self.next_scope, self.next_sym = 1, 0
        self.grow = grow
        self.rebuilds = self.rebuild_reinserts = self.invalid_ops = 0
        self.peak_live, self.max_depth = 0, 1

    def _rebuild(self):
        saved = dict(self.t.c)
        bigger = dict(self.cfg)
        bigger["slots"] = self.t.main_slots()
        for _ in range(8):
            bigger["slots"] *= 2
            nt = make_table(bigger)
            ok = True
            for scope, decls in zip(self.stack, self.decls):
                for name, sym in decls:
                    if nt.insert(name, scope, sym) == INS_FAIL:
                        ok = False
                        break
                if not ok:
                    break
            if ok:
                self.rebuild_reinserts += nt.size()
                nt.c = saved
                nt.ev = self.t.ev
                self.t, self.cfg = nt, bigger
                self.rebuilds += 1
                nt.emit("rebuild", detail="table rebuilt with %d slots" % nt.main_slots())
                return True
        return False

    def enter(self):
        sid = self.next_scope
        self.next_scope += 1
        self.parents[sid] = self.stack[-1]
        self.stack.append(sid)
        self.decls.append([])
        self.max_depth = max(self.max_depth, len(self.stack))
        return sid

    def exit(self):
        if len(self.stack) == 1:
            self.invalid_ops += 1
            return False
        scope = self.stack[-1]
        for name, sym in self.decls[-1]:
            self.t.erase(name, scope)
            self.symbols[sym]["active"] = False
        self.decls.pop()
        self.stack.pop()
        return True

    def declare(self, name, typ="", line=0):
        sym = self.next_sym
        self.next_sym += 1
        scope = self.stack[-1]
        self.symbols.append({"sym": sym, "name": name, "type": typ, "scope": scope,
                             "parent": self.parents[scope], "line": line, "active": False})
        r = self.t.insert(name, scope, sym)
        if r == INS_FAIL and self.grow and self._rebuild():
            r = self.t.insert(name, scope, sym)
        if r == INS_OK:
            self.decls[-1].append((name, sym))
            self.symbols[sym]["active"] = True
            self.peak_live = max(self.peak_live, self.t.size())
        elif r == INS_DUP:
            self.symbols[sym]["dup"] = True
        return r

    def lookup(self, name):
        for scope in reversed(self.stack):
            if self.t.find(name, scope) >= 0:
                return scope
        return -1


def _explain(op, result, events, scope):
    k = op["kind"]
    if k == "ENTER_SCOPE":
        return "Opened scope %d (child of scope %d)." % (result, scope)
    if k == "EXIT_SCOPE":
        if result is False:
            return "Ignored: there is no open scope to close (already at global scope)."
        gone = [e for e in events if e["e"] == "erase"]
        return "Closed scope %d and erased %d declaration(s)." % (scope, len(gone))
    if k == "DECLARE":
        bits = []
        if any(e["e"] == "collision" for e in events):
            bits.append("collision")
        nk = sum(1 for e in events if e["e"] in ("kick", "move"))
        if nk:
            bits.append("%d relocation(s)" % nk)
        if any(e["e"] == "bfs_path" for e in events):
            bits.append("BFS path found")
        if any(e["e"] == "bfs_exhausted" for e in events):
            bits.append("BFS search exhausted")
        if any(e["e"] == "stash" for e in events):
            bits.append("stored in the stash")
        if any(e["e"] == "rebuild" for e in events):
            bits.append("table rebuilt")
        tail = (" (" + ", ".join(bits) + ")") if bits else ""
        if result == INS_OK:
            return "Declared %s in scope %d%s." % (op["name"], scope, tail)
        if result == INS_DUP:
            return "%s is already declared in scope %d; the record was updated." % (op["name"], scope)
        return "Declaration of %s FAILED%s; the table was left unchanged." % (op["name"], tail)
    walked = sum(1 for e in events if e["e"] == "hash")
    if result >= 0:
        return "%s resolves to the declaration in scope %d (searched %d scope(s), innermost first)." % (
            op["name"], result, walked)
    return "%s is not declared in any open scope (searched %d scope(s))." % (op["name"], walked)


def run_trace(ops, cfg, grow=False, record=True, check=True):
    """Execute a trace. Returns a dict with per-step records (when record=True),
    final counters and the correctness comparison against the reference model."""
    st = ScopedTable(cfg, grow)
    ref = ReferenceModel()
    steps = []
    stats = {"declares": 0, "lookups": 0, "lookup_hits": 0, "declare_ok": 0, "declare_dup": 0,
             "declare_fail": 0, "lookup_mismatches": 0, "enters": 0, "exits": 0}
    rhash = FNV_OFFSET
    for i, op in enumerate(ops):
        before = st.t.snapshot() if record else None
        st.t.ev = [] if record else None
        scope = st.stack[-1]
        k = op["kind"]
        expected = None
        if k == "ENTER_SCOPE":
            result = st.enter()
            ref.enter()
            stats["enters"] += 1
        elif k == "EXIT_SCOPE":
            result = st.exit()
            ref.exit()
            stats["exits"] += 1
        elif k == "DECLARE":
            result = st.declare(op["name"], op.get("type", ""), op.get("line", 0))
            ref.declare(op["name"])
            stats["declares"] += 1
            stats[("declare_ok", "declare_dup", "declare_fail")[result]] += 1
            rhash = ((rhash ^ result) * FNV_PRIME) & M64
        elif k == "LOOKUP":
            result = st.lookup(op["name"])
            expected = ref.lookup(op["name"])
            stats["lookups"] += 1
            stats["lookup_hits"] += result >= 0
            if check and result != expected:
                stats["lookup_mismatches"] += 1
            rhash = ((rhash ^ ((result + 1) & M64)) * FNV_PRIME) & M64
        else:
            raise TraceError("unknown operation %r" % k)
        if record:
            events = st.t.ev
            steps.append({
                "i": i, "op": op, "scope": scope, "stack": list(st.stack), "result": result,
                "expected": expected, "events": events, "before": before, "after": st.t.snapshot(),
                "counters": dict(st.t.c), "live": st.t.size(), "slots": st.t.main_slots(),
                "stash": st.t.stash_size(), "parents": dict(st.parents),
                "symbols": copy.deepcopy(st.symbols),
                "explain": _explain(op, result, events, scope),
            })
    st.t.ev = None
    return {"steps": steps, "counters": dict(st.t.c), "stats": stats, "table": st.t, "scoped": st,
            "result_hash": str(rhash), "peak_live": st.peak_live, "ref_peak_live": ref.peak_live,
            "max_depth": st.max_depth, "rebuilds": st.rebuilds, "invalid_ops": st.invalid_ops,
            "final_live": st.t.size(), "final_slots": st.t.main_slots(), "layout": st.t.dump()}


def trace_profile(ops):
    """Structure statistics of a trace, computed with the reference model only."""
    ref = ReferenceModel()
    counts = {"DECLARE": 0, "LOOKUP": 0, "ENTER_SCOPE": 0, "EXIT_SCOPE": 0}
    freq, max_depth, shadowing, scopes_of = {}, 1, 0, {}
    for op in ops:
        k = op["kind"]
        counts[k] += 1
        if k == "ENTER_SCOPE":
            ref.enter()
            max_depth = max(max_depth, len(ref.stack))
        elif k == "EXIT_SCOPE":
            ref.exit()
        else:
            freq[op["name"]] = freq.get(op["name"], 0) + 1
            if k == "DECLARE":
                if ref.m.get(op["name"]) and ref.m[op["name"]][-1] != ref.stack[-1]:
                    shadowing += 1
                scopes_of.setdefault(op["name"], set()).add(ref.stack[-1])
                ref.declare(op["name"])
    total = len(ops)
    return {
        "operations": total, "counts": counts,
        "proportions": {k: (v / total if total else 0.0) for k, v in counts.items()},
        "distinct_identifiers": len(freq), "scopes_opened": counts["ENTER_SCOPE"],
        "max_depth": max_depth, "peak_live_symbols": ref.peak_live,
        "shadowing_declarations": shadowing,
        "names_declared_in_multiple_scopes": sum(1 for s in scopes_of.values() if len(s) > 1),
        "max_scopes_for_one_name": max((len(s) for s in scopes_of.values()), default=0),
        "top_identifiers": sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:25],
    }
