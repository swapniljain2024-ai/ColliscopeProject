"""Deterministic synthetic symbol-table workloads.

The same configuration and seed always produce the same trace (Python's
``random.Random`` Mersenne Twister, seeded with an int).
"""
from __future__ import annotations

import bisect
import itertools
import random

DEFAULTS = {
    "n_ops": 50000,          # operations generated before the closing EXIT_SCOPEs
    "n_identifiers": 5000,   # size of the identifier pool
    "distribution": "uniform",   # "uniform" or "zipf"
    "zipf_s": 1.1,           # Zipf exponent (weight of rank r is 1 / r**s)
    "nested": True,          # False: every declaration is in the global scope
    "max_depth": 8,          # maximum number of open scopes including global
    "p_scope": 0.10,         # probability that an operation is a scope transition
    "lookup_ratio": 0.80,    # among non-scope operations: probability of LOOKUP
    "shadow_prob": 0.0,      # probability a nested DECLARE reuses an outer visible name
    "miss_rate": 0.05,       # probability a LOOKUP is drawn without requiring visibility
    "seed": 1,
}

PREFIXES = ["i", "n", "idx", "tmp", "buf", "len", "count", "node", "ptr", "value", "result",
            "state", "ctx", "item", "size", "offset", "flags", "name", "next", "data"]


def identifier(i):
    """Pool entry i: C-like names of varying length, all distinct."""
    return "%s_%d" % (PREFIXES[i % len(PREFIXES)], i // len(PREFIXES)) if i >= len(PREFIXES) else PREFIXES[i]


def generate(config):
    """Return (ops, config_used). ops are dicts in the engine's trace format."""
    cfg = dict(DEFAULTS)
    cfg.update(config)
    unknown = set(cfg) - set(DEFAULTS) - {"name", "description"}
    if unknown:
        raise ValueError("unknown generator option(s): %s" % ", ".join(sorted(unknown)))
    if cfg["distribution"] not in ("uniform", "zipf"):
        raise ValueError("distribution must be 'uniform' or 'zipf'")
    rng = random.Random(int(cfg["seed"]))
    n = int(cfg["n_identifiers"])
    pool = [identifier(i) for i in range(n)]
    if cfg["distribution"] == "zipf":
        cum = list(itertools.accumulate(1.0 / (r + 1) ** float(cfg["zipf_s"]) for r in range(n)))
    else:
        cum = None

    def draw():
        if cum is None:
            return pool[rng.randrange(n)]
        return pool[bisect.bisect_left(cum, rng.random() * cum[-1])]

    scopes = [set()]        # names declared per open scope
    visible = {}            # name -> number of open scopes declaring it
    vis_list, vis_pos = [], {}   # the visible names as a list, for uniform sampling

    def show(name):
        visible[name] = visible.get(name, 0) + 1
        if visible[name] == 1:
            vis_pos[name] = len(vis_list)
            vis_list.append(name)

    def hide(name):
        visible[name] -= 1
        if not visible[name]:
            del visible[name]
            i, last = vis_pos.pop(name), vis_list.pop()
            if last != name:
                vis_list[i] = last
                vis_pos[last] = i
    ops = []
    p_scope = float(cfg["p_scope"]) if cfg["nested"] else 0.0

    def lookup():
        if not visible:
            return False
        if rng.random() < float(cfg["miss_rate"]):
            name = draw()
        else:
            for _ in range(16):
                name = draw()
                if name in visible:
                    break
            else:   # the drawn names are not visible: take any visible name
                name = vis_list[rng.randrange(len(vis_list))]
        ops.append({"kind": "LOOKUP", "name": name, "type": "", "line": 0})
        return True

    def declare():
        cur = scopes[-1]
        name = None
        if len(scopes) > 1 and rng.random() < float(cfg["shadow_prob"]):
            for _ in range(16):
                cand = draw()
                if cand in visible and cand not in cur:
                    name = cand
                    break
        if name is None:
            for _ in range(8):
                cand = draw()
                if cand not in cur:
                    name = cand
                    break
        if name is None:
            return False
        cur.add(name)
        show(name)
        ops.append({"kind": "DECLARE", "name": name, "type": "int", "line": 0})
        return True

    guard = 0
    while len(ops) < int(cfg["n_ops"]) and guard < 50 * int(cfg["n_ops"]):
        guard += 1
        r = rng.random()
        if r < p_scope:
            depth = len(scopes)
            if depth < int(cfg["max_depth"]) and (depth == 1 or rng.random() < 0.5):
                scopes.append(set())
                ops.append({"kind": "ENTER_SCOPE", "name": "", "type": "", "line": 0})
            elif depth > 1:
                for name in sorted(scopes.pop()):
                    hide(name)
                ops.append({"kind": "EXIT_SCOPE", "name": "", "type": "", "line": 0})
        elif rng.random() < float(cfg["lookup_ratio"]):
            lookup() or declare()
        else:
            declare() or lookup()
    for _ in range(len(scopes) - 1):   # leave the trace balanced
        ops.append({"kind": "EXIT_SCOPE", "name": "", "type": "", "line": 0})
    return ops, cfg


# Named presets used by workloads/generators/build_all.py.
PRESETS = {
    "uniform_flat": dict(description="Uniform identifiers, single global scope, 80% lookups requested",
                         distribution="uniform", nested=False, lookup_ratio=0.80, n_identifiers=30000, seed=11),
    "zipf_flat": dict(description="Zipf(1.1) identifiers, single global scope, 80% lookups requested",
                      distribution="zipf", zipf_s=1.1, nested=False, lookup_ratio=0.80, n_identifiers=30000, seed=12),
    "nested_balanced": dict(description="Nested scopes (depth <= 8), 50% lookups / 50% declarations requested",
                            distribution="uniform", max_depth=8, p_scope=0.10, lookup_ratio=0.50,
                            n_identifiers=5000, seed=13),
    "shadow_heavy": dict(description="Small identifier pool reused across nested scopes (70% of nested declarations shadow)",
                         distribution="zipf", zipf_s=1.0, max_depth=8, p_scope=0.12, lookup_ratio=0.60,
                         shadow_prob=0.70, n_identifiers=400, seed=14),
    "read_heavy": dict(description="95% lookups requested, nested scopes (depth <= 6)",
                       distribution="uniform", max_depth=6, p_scope=0.05, lookup_ratio=0.95,
                       n_identifiers=5000, seed=15),
    "scope_heavy": dict(description="40% of operations are scope transitions (depth <= 12)",
                        distribution="uniform", max_depth=12, p_scope=0.40, lookup_ratio=0.50,
                        n_identifiers=2000, seed=16),
    "collision_stress": dict(description="Declaration-heavy flat workload: many live symbols for high-load runs",
                             distribution="uniform", nested=False, lookup_ratio=0.20, n_identifiers=80000, seed=17),
}
for _n, _label in ((10000, "010k"), (25000, "025k"), (50000, "050k"), (100000, "100k")):
    PRESETS["size_" + _label] = dict(
        description="Size sweep: nested, 70%% lookups requested, %d operations" % _n,
        distribution="uniform", max_depth=8, p_scope=0.10, lookup_ratio=0.70, n_identifiers=5000,
        n_ops=_n, seed=21)
for _d in (2, 4, 8, 16):
    PRESETS["depth_%02d" % _d] = dict(
        description="Depth sweep: maximum scope depth %d, 70%% lookups requested" % _d,
        distribution="uniform", max_depth=_d, p_scope=0.15, lookup_ratio=0.70, n_identifiers=3000, seed=31)
