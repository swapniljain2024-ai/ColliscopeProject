"""Generate every workload trace and its metadata file.

    python -m workloads.generators.build_all            # synthetic + cJSON
    python -m workloads.generators.build_all --no-real  # synthetic only

Outputs: workloads/traces/<name>.trace and workloads/metadata/<name>.json
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from dashboard.symbol_table_engine import format_trace, parse_trace, trace_profile  # noqa: E402
from workloads.generators import c_extract, synthetic  # noqa: E402

TRACES = os.path.join(ROOT, "workloads", "traces")
META = os.path.join(ROOT, "workloads", "metadata")
SOURCES = os.path.join(ROOT, "workloads", "sources")

CJSON_REPO = "https://github.com/DaveGamble/cJSON"
CJSON_TAG = "v1.7.18"
CJSON_FILES = ["cJSON.c", "cJSON.h", "cJSON_Utils.c", "cJSON_Utils.h", "LICENSE"]
CJSON_UNITS = ["cJSON.c", "cJSON_Utils.c"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def write_trace(name, ops, meta):
    """Write the trace, re-read it, and store metadata with the measured profile."""
    path = os.path.join(TRACES, name + ".trace")
    with open(path, "w", newline="\n") as f:
        f.write(format_trace(ops))
    with open(path) as f:
        reread = parse_trace(f.read())
    profile = trace_profile(reread)
    balanced = profile["counts"]["ENTER_SCOPE"] == profile["counts"]["EXIT_SCOPE"]
    meta = dict(meta)
    meta.update({
        "name": name,
        "trace_path": "workloads/traces/%s.trace" % name,
        "sha256": sha256(path),
        "bytes": os.path.getsize(path),
        "profile": profile,
        "validation": {
            "reparsed_operation_count_matches": len(reread) == len(ops),
            "scope_enter_exit_balanced": balanced,
            "status": "valid" if len(reread) == len(ops) and balanced else "invalid",
        },
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    with open(os.path.join(META, name + ".json"), "w", newline="\n") as f:
        json.dump(meta, f, indent=1)
    print("%-22s %7d ops  %s" % (name, len(ops), meta["validation"]["status"]))
    return meta


def build_synthetic():
    for name, preset in synthetic.PRESETS.items():
        ops, cfg = synthetic.generate(preset)
        requested = {"lookup_ratio_among_non_scope_ops": cfg["lookup_ratio"], "p_scope": cfg["p_scope"] if cfg["nested"] else 0.0}
        write_trace(name, ops, {
            "kind": "synthetic",
            "description": preset["description"],
            "generator": "workloads/generators/synthetic.py::generate",
            "config": {k: v for k, v in cfg.items() if k != "description"},
            "seed": cfg["seed"],
            "requested_mix": requested,
            "limitations": [
                "Identifiers and scope structure are random; they do not come from real programs.",
                "The generated operation mix can differ from the requested mix (see profile.proportions): "
                "a lookup needs a visible name and a declaration needs a name not yet declared in the scope.",
            ],
        })


def fetch_cjson():
    """Download the tagged cJSON files (once) and return provenance details."""
    dest = os.path.join(SOURCES, "cJSON-" + CJSON_TAG)
    os.makedirs(dest, exist_ok=True)
    for fn in CJSON_FILES:
        path = os.path.join(dest, fn)
        if not os.path.exists(path):
            url = "https://raw.githubusercontent.com/DaveGamble/cJSON/%s/%s" % (CJSON_TAG, fn)
            with urllib.request.urlopen(url, timeout=60) as r, open(path, "wb") as f:
                f.write(r.read())
    commit = None
    try:
        with urllib.request.urlopen(
                "https://api.github.com/repos/DaveGamble/cJSON/commits/" + CJSON_TAG, timeout=60) as r:
            commit = json.load(r)["sha"]
    except Exception as exc:  # the files are still pinned by tag and sha256
        print("warning: could not resolve the tag to a commit:", exc)
    return dest, commit


def build_cjson():
    import pycparser
    import pycparser_fake_libc

    dest, commit = fetch_cjson()
    fake = pycparser_fake_libc.directory
    cpp_args = ["-E", "-undef", "-nostdinc", "-I" + fake, "-I" + dest,
                "-D__attribute__(x)=", "-D__extension__=", "-D__inline=inline"]
    gcc_version = subprocess.run(["gcc", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    ops, info_total, per_file = [], {}, {}
    keep = set(CJSON_FILES)
    for unit in CJSON_UNITS:
        ast = pycparser.parse_file(os.path.join(dest, unit), use_cpp=True, cpp_path="gcc", cpp_args=cpp_args)
        unit_ops, info = c_extract.extract_from_ast(ast, only_files=keep)
        per_file[unit] = {"operations": len(unit_ops), **info}
        for k, v in info.items():
            info_total[k] = info_total.get(k, 0) + v
        ops.extend(unit_ops)
    provenance = {
        "repository": CJSON_REPO,
        "version": CJSON_TAG,
        "commit": commit,
        "license": "MIT (workloads/sources/cJSON-%s/LICENSE)" % CJSON_TAG,
        "source_files": {fn: sha256(os.path.join(dest, fn)) for fn in CJSON_FILES if fn != "LICENSE"},
        "translation_units": CJSON_UNITS,
        "parser": "pycparser %s" % pycparser.__version__,
        "extractor": "workloads/generators/c_extract.py::extract_from_ast",
        "preprocessing": {
            "command": "gcc " + " ".join(a.replace(fake, "<pycparser_fake_libc>").replace(dest, "<source dir>")
                                         for a in cpp_args) + " <unit>",
            "preprocessor": gcc_version,
            "notes": [
                "System headers are replaced by pycparser's fake libc headers, so no real libc declarations are parsed.",
                "-undef removes predefined macros, so platform-specific branches (for example Windows export macros) are not taken.",
                "Only top-level declarations whose source location is in the cJSON files are kept; "
                "declarations that come from the fake headers are dropped.",
                "cJSON.h is included by both translation units, so its declarations appear once per unit.",
            ],
        },
        "extraction_counts": info_total,
        "per_translation_unit": per_file,
        "supported": c_extract.SUPPORTED,
        "unsupported": c_extract.UNSUPPORTED,
    }
    limitations = [
        "The trace is a static walk of the AST in source order. It is not a recording of a compiler's symbol-table calls and not a runtime trace.",
        "LOOKUP operations are identifier uses in expressions only; uses of typedef names as types and of struct members are not included.",
        "Macro bodies are expanded by the preprocessor before parsing, so identifiers appear where the macros are used.",
        "The two translation units are concatenated into one trace with one global scope.",
    ]
    write_trace("cjson_nested", ops, {
        "kind": "real", "description": "cJSON %s: declarations, identifier uses and block scopes" % CJSON_TAG,
        "provenance": provenance, "transformations": ["none"], "limitations": limitations})
    flat = [op for op in ops if op["kind"] in ("DECLARE", "LOOKUP")]
    write_trace("cjson_flat", flat, {
        "kind": "real", "description": "cJSON %s flattened: the same operations with every scope operation removed" % CJSON_TAG,
        "provenance": provenance,
        "transformations": ["ENTER_SCOPE and EXIT_SCOPE operations removed; all declarations go to the global scope, "
                            "so a later declaration of the same name is a redeclaration (update) instead of a shadowing declaration"],
        "limitations": limitations + ["Flattening changes the meaning of the program; this trace exists only as a no-scope baseline."]})


def main():
    os.makedirs(TRACES, exist_ok=True)
    os.makedirs(META, exist_ok=True)
    build_synthetic()
    if "--no-real" in sys.argv:
        return
    try:
        build_cjson()
    except Exception as exc:
        print("cJSON extraction failed, no real-source trace was written:", repr(exc))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
