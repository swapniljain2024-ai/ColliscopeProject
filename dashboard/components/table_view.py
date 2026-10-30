"""HTML rendering of a table snapshot with highlights taken from the recorded events.

Everything drawn here comes from ``step["after"]`` / ``step["before"]`` and
``step["events"]`` produced by dashboard/symbol_table_engine.py.
"""
from __future__ import annotations

import html

from dashboard.components.theme import LEGEND

MAX_CELLS = 260   # beyond this only the interesting part of a table is drawn


def highlights(events):
    """Map location tuple -> set of CSS classes."""
    hl = {}

    def add(loc, cls):
        if loc is not None:
            hl.setdefault(tuple(loc), set()).add(cls)

    for e in events:
        k = e["e"]
        if k == "hash":
            for c in e["cands"]:
                add(c, "cand")
            if "hood" in e:
                hl["hood"] = e["hood"]
        elif k == "probe":
            add(e["loc"], "probe")
        elif k == "hit":
            add(e["loc"], "hit")
        elif k in ("place", "stash"):
            add(e["loc"], "placed")
        elif k == "collision":
            add(e["loc"], "collide")
        elif k == "kick":
            add(e["loc"], "moved")
        elif k == "move":
            add(e["loc"], "vacated")
            add(e["to"], "moved")
        elif k == "bfs_node":
            add(("B", e["bucket"]), "bfs")
        elif k == "bfs_path":
            for b in e["buckets"]:
                add(("B", b), "path")
        elif k == "both_full":
            for c in e["cands"]:
                add(c, "collide")
    return hl


def _cls(hl, *locs):
    out = set()
    for loc in locs:
        out |= hl.get(tuple(loc), set())
    return " ".join(sorted(out))


def _slot(entry, cls="", extra=""):
    if entry is None:
        return '<div class="cs-slot empty %s"><span class="n">&middot;</span>%s</div>' % (cls, extra)
    return '<div class="cs-slot %s"><span class="n">%s</span><span class="m">scope %d &middot; #%d</span>%s</div>' % (
        cls, html.escape(entry["name"]), entry["scope"], entry["sym"], extra)


def _chaining(snap, hl):
    buckets = snap["buckets"]
    show = range(len(buckets))
    if len(buckets) > MAX_CELLS // 2:
        show = [i for i in show if buckets[i] or ("b", i) in hl]
    rows = []
    for i in show:
        chips = []
        for k, e in enumerate(buckets[i]):
            cls = _cls(hl, ("b", i, k))
            chips.append('<span class="cs-chip %s">%s<span style="color:#64748b"> @%d</span></span>'
                         % (cls, html.escape(e["name"]), e["scope"]))
        chain = '<span class="cs-arrow">&rarr;</span>'.join(chips) if chips else '<span class="cs-arrow">empty</span>'
        rows.append('<div class="cs-row"><span class="cs-idx">%d</span><span class="cs-chip %s">bucket</span>'
                    '<span class="cs-arrow">&rarr;</span>%s<span class="cs-arrow">&nbsp;len %d</span></div>'
                    % (i, _cls(hl, ("b", i)), chain, len(buckets[i])))
    return "".join(rows)


def _flat(snap, hl, hop=False):
    slots = snap["slots"]
    n = len(slots)
    hood = set()
    if hop and "hood" in hl:
        home, H = hl["hood"]
        hood = {(home + i) % n for i in range(H)}
    show = range(n)
    if n > MAX_CELLS:
        show = [i for i in show if slots[i] or ("s", i) in hl or i in hood]
    cells = []
    for i in show:
        cls = _cls(hl, ("s", i)) + (" hood" if i in hood else "")
        extra = ""
        if hop:
            bits = format(snap["masks"][i], "0%db" % snap["H"])[::-1]
            home = snap["homes"][i]
            extra = '<span class="m">hop %s%s</span>' % (bits if snap["H"] <= 16 else hex(snap["masks"][i]),
                                                         "" if home is None else " &middot; home %d" % home)
        cells.append('<div><div class="cs-idx" style="text-align:left">%d</div>%s</div>' % (i, _slot(slots[i], cls, extra)))
    return '<div class="cs-grid">%s</div>' % "".join(cells)


def _svc(snap, hl):
    buckets = snap["buckets"]
    show = range(len(buckets))
    if len(buckets) * len(buckets[0]) > MAX_CELLS:
        show = [b for b in show if any(buckets[b]) or ("B", b) in hl]
    rows = []
    for b in show:
        bcls = _cls(hl, ("B", b))
        cells = "".join(_slot(e, _cls(hl, ("B", b, s))) for s, e in enumerate(buckets[b]))
        rows.append('<div class="cs-row"><span class="cs-idx">b%d</span><div class="cs-bucket %s">%s</div></div>'
                    % (b, bcls, cells))
    stash = "".join(_slot(e, _cls(hl, ("stash", k))) for k, e in enumerate(snap["stash"]))
    stash += "".join(_slot(None) for _ in range(snap["stash_cap"] - len(snap["stash"])))
    rows.append('<div class="cs-title" style="margin-top:8px">stash &middot; %d of %d used</div><div class="cs-grid">%s</div>'
                % (len(snap["stash"]), snap["stash_cap"], stash or '<span class="cs-arrow">stash capacity is 0</span>'))
    return "".join(rows)


def render(snap, events=(), title="table", legend=True):
    """Return the HTML of one snapshot."""
    hl = highlights(events)
    kind = snap["kind"]
    if kind == "chaining":
        body, shown = _chaining(snap, hl), len(snap["buckets"])
    elif kind == "cuckoo":
        body, shown = _flat(snap, hl), len(snap["slots"])
    elif kind == "hopscotch":
        body, shown = _flat(snap, hl, hop=True), len(snap["slots"])
    else:
        body, shown = _svc(snap, hl), len(snap["buckets"]) * len(snap["buckets"][0])
    note = ""
    if shown > MAX_CELLS:
        note = '<div class="cs-legend">Large table: only occupied and highlighted positions are drawn.</div>'
    return '<div class="cs-wrap"><div class="cs-title">%s</div>%s%s%s</div>' % (
        html.escape(title), body, note, LEGEND if legend else "")


def loc_text(loc):
    if loc is None:
        return "-"
    loc = tuple(loc)
    if loc[0] == "b":
        return "bucket %d" % loc[1] + (" (chain position %d)" % loc[2] if len(loc) > 2 else "")
    if loc[0] == "s":
        return "slot %d" % loc[1]
    if loc[0] == "B":
        return "bucket b%d" % loc[1] + (" slot %d" % loc[2] if len(loc) > 2 else "")
    return "stash[%d]" % loc[1]


def describe(e):
    """One readable line for one recorded event."""
    k = e["e"]
    d = e.get("detail", "")
    if k == "hash":
        h = "h1=0x%016x" % e["h1"] + (", h2=0x%016x" % e["h2"] if "h2" in e else "")
        return "hash(%s, scope %d): %s &rarr; %s" % (html.escape(e["name"]), e["scope"], h,
                                                     ", ".join(loc_text(c) for c in e["cands"]))
    if k == "probe":
        return "examine %s" % loc_text(e["loc"])
    if k == "hit":
        return "<b>found</b> at %s" % loc_text(e["loc"])
    if k == "dup":
        return "already present at %s: record updated" % loc_text(e["loc"])
    if k == "collision":
        return "<b>collision</b> at %s: %s" % (loc_text(e["loc"]), d)
    if k == "both_full":
        return "both candidates are full: %s" % ", ".join(loc_text(c) for c in e["cands"])
    if k == "place":
        return "<b>store</b> %s at %s (%s)" % (html.escape(e["name"]), loc_text(e["loc"]), d)
    if k == "kick":
        return "<b>kick</b>: %s takes %s; evicted %s@%d must go to %s" % (
            html.escape(e["by"]), loc_text(e["loc"]), html.escape(e["name"]), e["scope"], loc_text(e["to"]))
    if k == "move":
        return "<b>relocate</b> %s@%d: %s &rarr; %s%s" % (html.escape(e["name"]), e["scope"], loc_text(e["loc"]),
                                                          loc_text(e["to"]), (" (" + d + ")") if d else "")
    if k == "cycle":
        return "cycle: %s was already visited in this insertion" % loc_text(e["loc"])
    if k == "bfs_node":
        if e["parent"] is None:
            return "BFS root: bucket b%d" % e["bucket"]
        return "BFS depth %d: bucket b%d reached from b%d by moving %s" % (
            e["depth"], e["bucket"], e["parent"], html.escape(e["via"]))
    if k == "bfs_path":
        return "<b>BFS path</b>: " + " &rarr; ".join("b%d" % b for b in e["buckets"])
    if k == "bfs_budget":
        return "BFS budget: %s" % d
    if k == "bfs_exhausted":
        return "<b>BFS exhausted</b>: %s" % d
    if k == "fallback":
        return "<b>fallback</b>: %s" % d
    if k == "stash":
        return "<b>stash</b>: %s@%d stored in %s" % (html.escape(e["name"]), e["scope"], loc_text(e["loc"]))
    if k == "stash_full":
        return "<b>stash overflow</b>: %s" % d
    if k == "rollback":
        return "<b>rollback</b>: %s" % d
    if k == "fail":
        return "<b>insertion failed</b> for %s%s" % (html.escape(e["name"]), (": " + d) if d else "")
    if k == "erase":
        return "erase %s@%d from %s" % (html.escape(e["name"]), e["scope"], loc_text(e["loc"]))
    if k == "free_found":
        return "empty %s: %s" % (loc_text(e["loc"]), d)
    if k == "rebuild":
        return "<b>rebuild</b>: %s" % d
    return k + (": " + d if d else "")
