"""Python engine: table behaviour, scope semantics, invalid input."""
import pytest

from dashboard import symbol_table_engine as E

ALGOS = list(E.ALGORITHMS)


def cfg(algo, slots, **kw):
    return E.default_config(algo=algo, slots=slots, **kw)


def key(i):
    return "id%d" % i


@pytest.mark.parametrize("algo", ALGOS)
def test_basic_insert_lookup_erase(algo):
    t = E.make_table(cfg(algo, 64))
    assert t.insert("alpha", 0, 10) == E.INS_OK
    assert t.insert("beta", 0, 11) == E.INS_OK
    assert t.insert("alpha", 1, 12) == E.INS_OK          # same spelling, other scope: a different key
    assert (t.find("alpha", 0), t.find("alpha", 1), t.find("beta", 0)) == (10, 12, 11)
    assert t.find("gamma", 0) == -1                      # missing key
    assert t.find("beta", 1) == -1
    assert t.insert("alpha", 0, 99) == E.INS_DUP
    assert t.find("alpha", 0) == 99
    assert t.size() == 3
    assert t.erase("alpha", 0) and not t.erase("alpha", 0)
    assert t.find("alpha", 0) == -1 and t.find("alpha", 1) == 12
    assert (t.c["duplicates"], t.c["erases"], t.c["inserts"]) == (1, 1, 3)


def test_chaining_collisions_and_chain_order():
    t = E.make_table(cfg("chaining", 1))
    for i in range(5):
        assert t.insert(key(i), 0, i) == E.INS_OK
    assert t.c["collisions"] == 4
    assert t.dump() == "b0: id4@0 id3@0 id2@0 id1@0 id0@0\n"
    before = t.c["probes"]
    assert t.find("id0", 0) == 0 and t.c["probes"] - before == 5
    assert t.occupancy_hist() == [0, 0, 0, 0, 0, 1]


def test_cuckoo_relocation_and_kick_limit_rollback():
    t = E.make_table(cfg("cuckoo", 16))
    n = 0
    while t.c["kicks"] == 0 and n < 16 and t.insert(key(n), 0, n) == E.INS_OK:
        n += 1
    assert t.c["kicks"] > 0
    assert all(t.find(key(i), 0) == i for i in range(n))

    s = E.make_table(cfg("cuckoo", 2))                  # 3 keys cannot fit in 2 slots
    results = []
    for i in range(3):
        before = s.dump()
        r = s.insert(key(i), 0, i)
        results.append(r)
        if r == E.INS_FAIL:
            assert s.dump() == before                   # rollback restored the table
    assert results.count(E.INS_OK) == 2 and results.count(E.INS_FAIL) == 1
    assert s.c["insert_fail"] == 1 and s.c["rollbacks"] == 1 and s.size() == 2


def test_svc_stash_overflow_and_rollback():
    t = E.make_table(cfg("svc", 8, stash_cap=2))
    stored, failed = [], None
    for i in range(40):
        before = t.dump()
        if t.insert(key(i), 0, i) == E.INS_OK:
            stored.append(i)
        else:
            failed = i
            assert t.dump() == before
            break
    assert failed is not None
    assert t.c["stash_peak"] == 2 and t.stash_size() == 2 and t.c["rollbacks"] == 1
    assert t.size() == len(stored) <= 10
    assert all(t.find(key(i), 0) == i for i in stored)
    assert t.find(key(failed), 0) == -1


def test_bfs_path_is_found_and_used():
    t = E.make_table(cfg("svc_bfs", 32))
    n = 0
    while t.c["bfs_found"] == 0 and n < 64:
        kicks_before = t.c["kicks"]
        t.ev = []
        assert t.insert(key(n), 0, n) == E.INS_OK
        events = t.ev
        n += 1
    assert t.c["bfs_found"] == 1
    kinds = [e["e"] for e in events]
    path = next(e["buckets"] for e in events if e["e"] == "bfs_path")
    moves = [e for e in events if e["e"] == "move"]
    assert len(moves) == len(path) - 1 == t.c["kicks"] - kicks_before      # one relocation per path edge
    assert 1 <= len(moves) <= 4                                           # bounded by bfs_depth
    assert kinds.index("bfs_path") < kinds.index("move") < kinds.index("place")
    # the moves run backward along the path and the new key lands in a root bucket
    assert [m["to"][1] for m in moves] == list(reversed(path))[:-1]
    assert events[-1]["e"] == "place" and events[-1]["loc"][1] == path[0]
    assert t.stash_size() == 0
    assert all(t.find(key(i), 0) == i for i in range(n))


def test_bfs_exhaustion_falls_back_to_stash_then_fails_cleanly():
    t = E.make_table(cfg("svc_bfs", 8, bfs_queue=2, stash_cap=1))
    stored, failed = [], None
    for i in range(40):
        before = t.dump()
        if t.insert(key(i), 0, i) == E.INS_OK:
            stored.append(i)
        else:
            failed = i
            assert t.dump() == before
            break
    assert failed is not None
    assert t.c["bfs_found"] == 0 and t.c["bfs_exhausted"] >= 2
    assert t.c["fallbacks"] == t.c["bfs_exhausted"]
    assert (t.c["stash_inserts"], t.c["insert_fail"], t.c["kicks"]) == (1, 1, 0)
    assert all(t.find(key(i), 0) == i for i in stored)


def test_hopscotch_displacement_and_masks():
    t = E.make_table(cfg("hopscotch", 32, hop=4))
    stored, failed = [], False
    for i in range(200):
        r = t.insert(key(i), 0, i)
        assert t.masks_consistent()
        if r == E.INS_OK:
            stored.append(i)
        else:
            failed = True
            break
    assert t.c["kicks"] > 0 and failed and t.c["insert_fail"] == 1
    assert all(t.find(key(i), 0) == i for i in stored)
    for i in stored[::2]:
        assert t.erase(key(i), 0)
    assert t.masks_consistent()
    assert all((t.find(key(i), 0) == i) == (k % 2 == 1) for k, i in enumerate(stored))


SHADOW = """DECLARE count int
DECLARE calculate function
ENTER_SCOPE
DECLARE count float
LOOKUP count
ENTER_SCOPE
DECLARE count char
LOOKUP count
LOOKUP calculate
EXIT_SCOPE
LOOKUP count
EXIT_SCOPE
LOOKUP count
LOOKUP missing
"""


@pytest.mark.parametrize("algo", ALGOS)
@pytest.mark.parametrize("hash_mode", ["scope", "standard"])
def test_shadowing_and_restoration(algo, hash_mode):
    r = E.run_trace(E.parse_trace(SHADOW), cfg(algo, 64, hash=hash_mode))
    lookups = [s["result"] for s in r["steps"] if s["op"]["kind"] == "LOOKUP"]
    if (algo, hash_mode) == ("cuckoo", "standard"):
        # Structural limit, not a defect: with the identifier-only hash all three 'count' keys share the
        # same two candidate slots, so a one-slot-per-position cuckoo table can hold only two of them.
        # The third declaration is reported as failed and the outer declarations stay intact.
        assert r["stats"]["declare_fail"] == 1 and r["counters"]["rollbacks"] == 1
        assert lookups == [1, 1, 0, 1, 0, -1] and r["stats"]["lookup_mismatches"] == 1
        return
    assert lookups == [1, 2, 0, 1, 0, -1]      # inner declarations never overwrite outer ones
    assert r["stats"]["lookup_mismatches"] == 0
    assert r["final_live"] == 2 and r["max_depth"] == 3
    final = r["steps"][-1]["symbols"]
    assert [s["active"] for s in final] == [True, True, False, False]
    assert [s["parent"] for s in final] == [None, None, 0, 1]


def test_exit_at_global_scope_is_counted_not_fatal():
    r = E.run_trace(E.parse_trace("DECLARE a\nEXIT_SCOPE\nLOOKUP a\n"), cfg("chaining", 8))
    assert r["invalid_ops"] == 1 and r["steps"][1]["result"] is False
    assert r["steps"][2]["result"] == 0


@pytest.mark.parametrize("text,needle", [("FROB x\n", "line 1"), ("DECLARE a\nLOOKUP\n", "line 2"),
                                         ("DECLARE\n", "needs an identifier")])
def test_invalid_traces_are_rejected(text, needle):
    with pytest.raises(E.TraceError) as exc:
        E.parse_trace(text)
    assert needle in str(exc.value)


def test_trace_round_trip():
    ops = E.parse_trace(SHADOW + "# comment\n\nDECLARE x unsigned_int 12\nLOOKUP x 13\n")
    assert E.parse_trace(E.format_trace(ops)) == ops
    assert ops[-2] == {"kind": "DECLARE", "name": "x", "type": "unsigned_int", "line": 12}


def test_config_validation():
    assert E.validate_config(E.default_config()) == []
    bad = E.default_config(algo="nope", hash="md5", slots=0, hop=40, bfs_queue=1, stash_cap=-1)
    assert len(E.validate_config(bad)) == 6
    with pytest.raises(ValueError):
        E.make_table(E.default_config(algo="nope"))


@pytest.mark.parametrize("algo", ALGOS)
def test_rebuild_keeps_every_symbol(algo):
    ops = [{"kind": "DECLARE", "name": key(i), "type": "int", "line": 0} for i in range(300)]
    ops += [{"kind": "LOOKUP", "name": key(i), "type": "", "line": 0} for i in range(300)]
    r = E.run_trace(ops, cfg(algo, 4, hop=4), grow=True, record=False)
    assert r["stats"]["declare_fail"] == 0 and r["stats"]["lookup_hits"] == 300
    assert r["stats"]["lookup_mismatches"] == 0
    assert (r["rebuilds"] > 0) == (algo != "chaining")
