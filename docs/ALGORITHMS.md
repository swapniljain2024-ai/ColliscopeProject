# Algorithms

Notation: *n* = number of main slots, *h1* = FNV-1a hash of the key, *mix* = the 64-bit finaliser in
`src/common/table.hpp`. A key is the pair (identifier, scope id); two keys are equal when both parts
are equal. Every table rejects nothing silently: `insert` returns `OK`, `DUP` (same key already
present; the record is updated) or `FAIL`.

The complexity statements are properties of the algorithms under the usual uniform-hashing assumption
unless marked as worst case. They are not measurements; measurements are in `results/`.

## Hash functions

```
standard(name)        h = 14695981039346656037
                      for each byte b of name:  h = (h XOR b) * 1099511628211   (mod 2^64)

scope_aware(name, s)  h = standard(name), then the same step for the 4 bytes of the
                      unsigned 32-bit scope id s, least significant byte first

mix(x)                x ^= 0x9E3779B97F4A7C15; x ^= x >> 30; x *= 0xBF58476D1CE4E5B9;
                      x ^= x >> 27; x *= 0x94D049BB133111EB; x ^= x >> 31
```

No seed is used. Test vectors (`""`, `"a"`, `"foobar"`) are checked in both languages.
With the standard hash, all scopes of one identifier have the same hash value. That is allowed – the
scope id is still part of the key – but it means those keys always collide with each other.

## 1. Separate chaining (`src/chaining/chaining.hpp`)

* Structure: `n` bucket heads, singly linked nodes, new node at the head.
* Insert: walk the chain for a duplicate, then link at the head. Never fails.
* Find: walk one chain. Expected chain length = load factor; worst case O(number of keys) when all
  keys share a bucket.
* Erase: unlink the node.
* Collision counter: the bucket was non-empty at insertion.

## 2. Standard cuckoo (`src/cuckoo/cuckoo.hpp`)

* Structure: one array of `n` slots, one key per slot. Candidates `p1 = h1 mod n`, `p2 = mix(h1) mod n`.
* Find: examines `p1`, then `p2`. Worst case two slots.
* Insert: `p1` if empty, else `p2` if empty, else kick: put the new key in `p1`, take the evicted key
  to its other candidate, and repeat for at most `max_kicks` (default 32) evictions.
* Cycles: a position visited twice in one insertion is counted (`cycles`); the loop is bounded by
  `max_kicks`, not by cycle detection.
* Failure: when the limit is reached, every swap is undone in reverse order (`rollbacks`), so the table
  is exactly as before, and `FAIL` is returned.
* Rebuild: the table itself never grows. With rebuilds enabled, the scope layer builds a table of twice
  the size and re-inserts all live declarations.
* Insertion cost: expected O(1) at load well below 0.5; unbounded in the worst case without the kick
  limit. Insertion is **not** constant-time in general.
* Structural limit: with the standard hash, at most two scopes of one identifier can be stored,
  because they all share the same two slots. This is reported as failed declarations
  (see `test_shadowing_and_restoration`).
* Collision counter: `p1` was occupied.

## 3. SVC cuckoo, cyclic kick + stash (`src/svc_hash/svc.hpp`, `insert_cyclic`)

"SVC" is the project's name for this table family. No expansion of the acronym has been established.

* Structure: `ceil(n / S)` buckets of `S` slots (default 4), candidates `b1 = h1 mod nb`,
  `b2 = mix(h1) mod nb`, and a stash of `stash_cap` entries (default 8).
* Find: occupied slots of `b1`, then of `b2`, then the stash. At most `2S + stash_cap` comparisons.
* Insert: first free slot of `b1`, else of `b2`, else cyclic kick starting in `b1`: the victim slot is
  `cursor mod S`, where `cursor` is a per-table counter that advances on every kick; the evicted key
  goes to its other bucket if that has a free slot, otherwise the kick continues there. At most
  `max_kicks` kicks.
* After the kick limit: the key in hand goes to the stash (`fallbacks`, `stash_inserts`). If the stash
  is full, all swaps are undone, `cursor` is restored, and `FAIL` is returned.
* Collision counter: `b1` was full.

## 4. SVC cuckoo, bounded BFS (`src/svc_hash/svc.hpp`, `insert_bfs`)

Same structure, find and erase as table 3. The difference is what happens when both candidate
buckets are full.

1. The search queue starts with `b1` and `b2` (depth 0).
2. Nodes are taken in FIFO order. For a node at depth < `bfs_depth` (default 4), each slot of its
   bucket gives one edge: the alternate bucket of the key in that slot. Buckets already in the queue
   are skipped. A new node records its parent node and the slot the key would leave.
3. The queue holds at most `bfs_queue` nodes (default 16), roots included.
4. The first new node whose bucket has a free slot ends the search (`bfs_found`).
5. The path is applied from the free end back to the root: each key moves to the free slot of the next
   bucket (`kicks` += path length), which frees a slot in a root bucket for the new key.
6. If no node qualifies, the search is exhausted (`bfs_exhausted`), and the fallback places the new key
   in the stash (`fallbacks`); a full stash gives `FAIL`.

The table is not modified until a complete path is known, so a failed BFS insertion needs no rollback.
Breadth-first order means the path found is a shortest one within the budget. The default limits are
experiment settings, not properties of cuckoo hashing.

Verification that the BFS is real: `test_bfs_path_is_found_and_used` checks that the recorded path, the
relocations and the final position agree (one relocation per path edge, moves in reverse path order,
new key in the root bucket, stash untouched), and the parity tests require the C++ and Python searches
to visit the same number of nodes.

## 5. Hopscotch (`src/hopscotch/hopscotch.hpp`)

* Structure: `n` slots (at least `H`), a 32-bit hop mask per slot. Bit *i* of `mask[h]` means: slot
  `(h + i) mod n` holds a key whose home is `h`. `H` defaults to 32 and can be 1–32. Indices wrap.
* Find: only the slots flagged in `mask[home]`. At most `H` comparisons.
* Insert:
  1. linear probe from the home slot for the nearest empty slot (distance `d`);
  2. while `d >= H`: look at the `H-1` slots before the empty one, farthest first; the first key found
     that can move into the empty slot without leaving its own neighbourhood is moved, its home mask is
     updated (clear old bit, set new bit), and the empty slot is now where that key was;
  3. store the key and set bit `d` of `mask[home]`.
* Failure: no empty slot at all, or step 2 finds no movable key. Moves already made stay in place; each
  left its key inside its neighbourhood, so the table is valid. No resize inside the table.
* Collision counter: the home slot was occupied.
* `masks_consistent()` (test helper in both languages) checks that every mask bit points at a key with
  that home and that the bits account for every stored key.

## Scope layer and the reference model

`ScopedTable::lookup` costs one table probe per open scope until the name is found, so lookup time
grows with nesting depth for every table alike. A production compiler would normally avoid this (for
example by chaining declarations per identifier); here the simple design keeps the table as the only
variable.

`ReferenceModel` resolves names with a map from identifier to a stack of scope ids. The benchmark
compares every lookup against it and reports the number of differences (`lookup_mismatches`).
