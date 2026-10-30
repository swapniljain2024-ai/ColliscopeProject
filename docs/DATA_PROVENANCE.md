# Data Provenance

Every dataset is a trace file in `workloads/traces/` with a metadata file of the same name in
`workloads/metadata/`. The metadata holds the origin, the SHA-256 of the trace, and a profile that is
recomputed from the written file (operation counts, distinct identifiers, scope depth, peak live
symbols, shadowing statistics). `tests/python/test_workloads.py` re-checks checksum and profile for
all 17 datasets and regenerates each synthetic trace from its stored configuration.

Rebuild everything with `python -m workloads.generators.build_all`.

## Synthetic datasets (15)

Generator: `workloads/generators/synthetic.py::generate`, driven by Python's `random.Random(seed)`.
The same configuration and seed give the same trace byte for byte.

Each step is a scope transition with probability `p_scope`; otherwise a lookup with probability
`lookup_ratio`, else a declaration.

* **Identifier choice.** Uniform over the pool, or Zipf with weight `1 / rank^s`.
* **Lookups** pick a currently visible name (drawn from the distribution; if 16 draws find none, any
  visible name), except a `miss_rate` share (5%) that is drawn without requiring visibility.
* **Declarations** pick a name not yet declared in the current scope. In nested scopes, with
  probability `shadow_prob`, they pick a name that is visible from an outer scope.
* **Scope transitions** open a scope (if below `max_depth`) or close the current one, erasing its names.
* The trace is closed with the `EXIT_SCOPE` operations needed to balance it.

The requested mix is not always reached exactly (a lookup needs a visible name, a declaration needs a
free name). The metadata stores both the request and the measured proportions; the Dataset Explorer
shows both.

| Dataset | Purpose | Key settings |
|---|---|---|
| `uniform_flat` | baseline, one scope | uniform, 80% lookups, 30 000 names |
| `zipf_flat` | skewed names, one scope | Zipf 1.1, 80% lookups |
| `nested_balanced` | balanced mix, nested | depth ≤ 8, 50% lookups |
| `shadow_heavy` | same names in many scopes | 400 names, 70% shadowing declarations |
| `read_heavy` | lookup dominated | 95% lookups |
| `scope_heavy` | many scope transitions | 40% scope operations, depth ≤ 12 |
| `collision_stress` | many live symbols | flat, 80% declarations, 80 000 names |
| `size_010k` … `size_100k` | size sweep | same settings, 10 000 – 100 000 operations |
| `depth_02` … `depth_16` | depth sweep | same settings, maximum depth 2 – 16 |

Limitations: names and scope shapes are random and do not come from programs; "collision-heavy" refers
to the number of live symbols relative to table size, which is set in the benchmark, not in the trace.

## Real-source datasets (2)

| | |
|---|---|
| Project | cJSON, https://github.com/DaveGamble/cJSON |
| Version | tag `v1.7.18`, commit `acc76239bee01d8e9c858ae2cab296704e52d916` |
| Licence | MIT (copy in `workloads/sources/cJSON-v1.7.18/LICENSE`) |
| Files | `cJSON.c`, `cJSON.h`, `cJSON_Utils.c`, `cJSON_Utils.h` (SHA-256 of each in the metadata) |
| Translation units | `cJSON.c`, `cJSON_Utils.c` |
| Parser | pycparser 3.00 |
| Extractor | `workloads/generators/c_extract.py::extract_from_ast` |

The four files are downloaded once from `raw.githubusercontent.com` at the tag and committed under
`workloads/sources/`, so extraction can be repeated offline. The commit id was resolved from the tag
through the GitHub API at build time and is stored in the metadata.

### Preprocessing

```
gcc -E -undef -nostdinc -I<pycparser_fake_libc> -I<source dir>
    -D__attribute__(x)= -D__extension__= -D__inline=inline <unit>
```

* pycparser needs preprocessed C. System headers are replaced by the `pycparser-fake-libc` package, so
  no real libc declarations are parsed.
* `-undef` removes predefined platform macros, so platform-specific branches (for example the Windows
  export macros in `cJSON.h`) are not taken.
* Only top-level declarations whose source location is one of the four cJSON files are kept; the 384
  top-level nodes that come from the fake headers are dropped.
* Macros are expanded by the preprocessor; identifiers therefore appear where macros are used.

### What is extracted

| Operation | From |
|---|---|
| `DECLARE` | function definitions (150), variables (198), parameters of definitions (288), prototypes (176), typedef names (10), enumeration constants (7) – 829 in total |
| `LOOKUP` | every identifier used in an expression (pycparser `ID` nodes) – 2 862 |
| `ENTER_SCOPE` / `EXIT_SCOPE` | function bodies, nested blocks, `for` statements – 733 each |

Total: 5 157 operations in `cjson_nested`, maximum depth 7, 172 live symbols at the peak.

### What is not extracted

* Struct and union tags and their members (37 member declarations skipped): C keeps them in other name
  spaces.
* Uses of typedef names as types.
* Parameter names in prototypes that have no body.
* Labels and `goto` targets (76 statements).

So the trace does **not** contain every identifier occurrence in cJSON, and it is not a log of what a
compiler's symbol table does. It is the sequence of declarations, expression-level uses and block
scopes in source order.

### Transformations

* `cjson_nested`: none. The two translation units are concatenated into one trace with one global
  scope; `cJSON.h` is included by both, so its declarations appear twice (the second time as
  redeclarations in the global scope).
* `cjson_flat`: all scope operations removed (3 691 operations). Every declaration lands in the global
  scope, so a later declaration of the same name becomes an update instead of a shadowing declaration.
  This changes the program's meaning and exists only as a no-scope baseline.

## Fallback

If the cJSON download or parse fails, `build_all.py` stops with an error and writes no real-source
trace. It never writes synthetic data under a real-source name. `--no-real` builds the synthetic
datasets only.
