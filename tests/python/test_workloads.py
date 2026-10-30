"""Workload generation, metadata, C extraction and hash-function isolation."""
import hashlib
import os

import pytest

from dashboard import data_loader
from dashboard import symbol_table_engine as E
from workloads.generators import c_extract, synthetic

DATASETS = data_loader.datasets()


def test_generator_is_reproducible():
    a, _ = synthetic.generate(dict(n_ops=3000, seed=9))
    b, _ = synthetic.generate(dict(n_ops=3000, seed=9))
    c, _ = synthetic.generate(dict(n_ops=3000, seed=10))
    assert a == b and a != c


def test_generator_rejects_unknown_options():
    with pytest.raises(ValueError):
        synthetic.generate(dict(n_opps=10))
    with pytest.raises(ValueError):
        synthetic.generate(dict(distribution="normal"))


def test_generator_shapes():
    flat, _ = synthetic.generate(dict(n_ops=4000, nested=False, seed=3))
    assert E.trace_profile(flat)["max_depth"] == 1 and E.trace_profile(flat)["scopes_opened"] == 0
    deep, _ = synthetic.generate(dict(n_ops=20000, max_depth=5, p_scope=0.3, seed=3))
    p = E.trace_profile(deep)
    assert p["max_depth"] == 5 and p["counts"]["ENTER_SCOPE"] == p["counts"]["EXIT_SCOPE"]
    shadow, _ = synthetic.generate(dict(n_ops=20000, n_identifiers=5000, shadow_prob=0.8, p_scope=0.15, seed=3))
    plain, _ = synthetic.generate(dict(n_ops=20000, n_identifiers=5000, shadow_prob=0.0, p_scope=0.15, seed=3))
    assert E.trace_profile(shadow)["shadowing_declarations"] > 2 * E.trace_profile(plain)["shadowing_declarations"]
    uni, _ = synthetic.generate(dict(n_ops=20000, n_identifiers=500, nested=False, seed=3))
    zipf, _ = synthetic.generate(dict(n_ops=20000, n_identifiers=500, nested=False, distribution="zipf", zipf_s=1.3, seed=3))
    assert E.trace_profile(zipf)["top_identifiers"][0][1] > 4 * E.trace_profile(uni)["top_identifiers"][0][1]
    read, _ = synthetic.generate(dict(n_ops=20000, lookup_ratio=0.95, seed=3))
    pr = E.trace_profile(read)["counts"]
    assert pr["LOOKUP"] > 8 * pr["DECLARE"]


def test_seventeen_datasets_present():
    assert len(DATASETS) == 17
    assert sorted(n for n, m in DATASETS.items() if m["kind"] == "real") == ["cjson_flat", "cjson_nested"]


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_metadata_matches_trace(name):
    m = DATASETS[name]
    path = os.path.join(data_loader.ROOT, m["trace_path"])
    with open(path, "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() == m["sha256"]
    prof = E.trace_profile(data_loader.load_ops(name))
    for k in ("operations", "counts", "distinct_identifiers", "max_depth", "peak_live_symbols", "scopes_opened"):
        assert prof[k] == m["profile"][k], k
    assert m["validation"]["status"] == "valid"
    assert abs(sum(prof["proportions"].values()) - 1.0) < 1e-9
    if m["kind"] == "synthetic":
        assert "provenance" not in m and m["generator"].startswith("workloads/generators/synthetic.py")
        regenerated, _ = synthetic.generate(synthetic.PRESETS[name])
        assert E.format_trace(regenerated) == data_loader.trace_text(name)     # reproducible from the stored config
    else:
        p = m["provenance"]
        assert p["repository"] == "https://github.com/DaveGamble/cJSON" and p["version"] == "v1.7.18"
        assert p["commit"] and len(p["commit"]) == 40
        for fn, digest in p["source_files"].items():
            with open(os.path.join(data_loader.ROOT, "workloads", "sources", "cJSON-v1.7.18", fn), "rb") as f:
                assert hashlib.sha256(f.read()).hexdigest() == digest
        assert p["parser"].startswith("pycparser")


def test_real_traces_are_consistent_with_each_other():
    nested, flat = DATASETS["cjson_nested"]["profile"], DATASETS["cjson_flat"]["profile"]
    assert flat["counts"]["DECLARE"] == nested["counts"]["DECLARE"]
    assert flat["counts"]["LOOKUP"] == nested["counts"]["LOOKUP"]
    assert flat["counts"]["ENTER_SCOPE"] == 0 and nested["counts"]["ENTER_SCOPE"] > 0
    counts = DATASETS["cjson_nested"]["provenance"]["extraction_counts"]
    declared = sum(counts[k] for k in ("functions", "variables", "parameters", "typedefs", "enum_constants", "prototypes"))
    assert declared == nested["counts"]["DECLARE"]


# ------------------------------------------------------------------ C extraction
def test_extract_shadowing_example():
    from dashboard.scenarios import SHADOW_C
    ops, info, warnings = c_extract.extract_from_text(SHADOW_C)
    assert E.format_trace(ops).split("\n")[:11] == [
        "DECLARE count int 1", "DECLARE calculate function 3", "ENTER_SCOPE", "DECLARE count float 4",
        "LOOKUP count 5", "ENTER_SCOPE", "DECLARE count char 8", "LOOKUP count 9", "EXIT_SCOPE",
        "LOOKUP count 12", "EXIT_SCOPE"]
    assert info["functions"] == 1 and info["variables"] == 3 and warnings == []


def test_extract_constructs():
    src = """typedef unsigned long size_t;
enum color { RED, GREEN = 2 };
struct point { int x; int y; };
int area(int w, int h);
int area(int w, int h) { struct point p; p.x = w; for (int i = 0; i < h; i++) { w += i; } return w * h; }
"""
    ops, info, warnings = c_extract.extract_from_text(src)
    names = [(o["kind"], o["name"]) for o in ops]
    assert ("DECLARE", "size_t") in names and ("DECLARE", "RED") in names and ("DECLARE", "GREEN") in names
    assert ("LOOKUP", "x") not in names and ("DECLARE", "x") not in names       # struct members are not symbols
    assert info["struct_members_skipped"] == 2 and info["prototypes"] == 1 and info["parameters"] == 2
    assert any("struct/union member" in w for w in warnings) and any("prototype" in w for w in warnings)
    depth = best = 0
    for o in ops:
        depth += (o["kind"] == "ENTER_SCOPE") - (o["kind"] == "EXIT_SCOPE")
        best = max(best, depth)
    assert depth == 0 and best == 3                                             # function, for, block
    r = E.run_trace(ops, E.default_config(algo="svc", slots=64))
    assert r["stats"]["lookup_mismatches"] == 0 and r["stats"]["lookup_hits"] == r["stats"]["lookups"]


@pytest.mark.parametrize("src", ["int f( { return 0; }", "int x __attribute__((unused));", "foo_t y;",
                                 "int main() { return 0 }"])
def test_unsupported_syntax_is_an_error_not_silence(src):
    with pytest.raises(c_extract.ExtractError):
        c_extract.extract_from_text(src)


def test_directives_and_comments_are_reported_or_removed():
    ops, _, warnings = c_extract.extract_from_text("#include <stdio.h>\n#define N 4\n/* int hidden; */\nint a; // int b;\n")
    assert [o["name"] for o in ops] == ["a"] and ops[0]["line"] == 4
    assert len([w for w in warnings if "preprocessor directive ignored" in w]) == 2


# ------------------------------------------------------------------ hash isolation
def test_fnv1a_vectors_and_scope_encoding():
    assert E.fnv1a("", 0, "standard") == 0xcbf29ce484222325
    assert E.fnv1a("a", 0, "standard") == 0xaf63dc4c8601ec8c
    assert E.fnv1a("foobar", 0, "standard") == 0x85944171f73967e8
    assert E.fnv1a("count", 1, "standard") == E.fnv1a("count", 7, "standard")
    assert E.fnv1a("count", 1, "scope") != E.fnv1a("count", 7, "scope")
    h = E.fnv1a("x", 0, "standard")
    for byte in (0x04, 0x03, 0x02, 0x01):                        # little-endian bytes of scope 0x01020304
        h = ((h ^ byte) * E.FNV_PRIME) & E.M64
    assert h == E.fnv1a("x", 0x01020304, "scope")


def test_hash_experiment_changes_only_the_hash():
    ops = data_loader.load_ops("cjson_nested")
    slots = 345
    std = E.run_trace(ops, E.default_config(algo="chaining", slots=slots, hash="standard"), record=False)
    sco = E.run_trace(ops, E.default_config(algo="chaining", slots=slots, hash="scope"), record=False)
    assert std["result_hash"] == sco["result_hash"]                 # identical outcome of every operation
    assert std["stats"] == sco["stats"] and std["final_slots"] == sco["final_slots"] == slots
    for k in ("inserts", "duplicates", "finds", "find_hits", "erases"):
        assert std["counters"][k] == sco["counters"][k]
    assert std["layout"] != sco["layout"]                           # only the placement differs

    shadow = data_loader.load_ops("shadow_heavy")[:6000]
    a = E.run_trace(shadow, E.default_config(algo="chaining", slots=512, hash="standard"), record=False)
    b = E.run_trace(shadow, E.default_config(algo="chaining", slots=512, hash="scope"), record=False)
    assert a["result_hash"] == b["result_hash"] and a["counters"]["collisions"] != b["counters"]["collisions"]
