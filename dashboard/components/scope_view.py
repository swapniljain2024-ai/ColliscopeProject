"""Scope tree and source listing, built from the engine's step records."""
from __future__ import annotations

import html


def shadowed_syms(step):
    """Symbol ids that are live but hidden by a live declaration in a deeper open scope."""
    stack = step["stack"]
    depth = {s: i for i, s in enumerate(stack)}
    best = {}
    for s in step["symbols"]:
        if s["active"] and s["scope"] in depth:
            if s["name"] not in best or depth[s["scope"]] > depth[best[s["name"]]["scope"]]:
                best[s["name"]] = s
    return {s["sym"] for s in step["symbols"]
            if s["active"] and s["scope"] in depth and best[s["name"]]["sym"] != s["sym"]}


def scope_tree(step):
    """Nested list of every scope opened so far, with its declarations."""
    parents, stack = step["parents"], step["stack"]
    children = {}
    for sid, p in parents.items():
        children.setdefault(p, []).append(sid)
    hidden = shadowed_syms(step)
    by_scope = {}
    for s in step["symbols"]:
        if not s.get("dup"):
            by_scope.setdefault(s["scope"], []).append(s)

    def node(sid):
        cls = "active" if sid == stack[-1] else ("" if sid in stack else "closed")
        state = "active" if sid == stack[-1] else ("open" if sid in stack else "closed")
        label = "global scope 0" if sid == 0 else "scope %d" % sid
        syms = []
        for s in by_scope.get(sid, []):
            c = "gone" if not s["active"] else ("shadowed" if s["sym"] in hidden else "sym")
            tip = "erased or never stored" if not s["active"] else ("shadowed" if s["sym"] in hidden else "visible")
            syms.append('<li class="cs-mono %s" title="%s">%s %s<span style="color:#64748b"> #%d</span></li>'
                        % (c, tip, html.escape(s["type"] or "?"), html.escape(s["name"]), s["sym"]))
        kids = "".join(node(c) for c in sorted(children.get(sid, [])))
        return '<li><span class="sc %s">%s</span> <span style="color:#64748b">(%s)</span><ul>%s%s</ul></li>' % (
            cls, label, state, "".join(syms), kids)

    return ('<div class="cs-wrap cs-tree"><div class="cs-title">scope tree</div><ul style="border:none;margin-left:0;padding-left:0">%s</ul>'
            '<div class="cs-legend"><span class="active">active scope</span><span class="shadowed" style="text-decoration:line-through">shadowed</span>'
            '<span class="gone">erased</span></div></div>' % node(0))


def source_listing(lines, current_line=0, current_index=None):
    """Numbered listing. ``current_line`` (1-based) or ``current_index`` (0-based) is highlighted."""
    out = []
    for i, text in enumerate(lines):
        cur = (current_line and i + 1 == current_line) or (current_index is not None and i == current_index)
        out.append('<div class="%s"><span class="ln">%d</span>%s</div>' % ("cur" if cur else "", i + 1, html.escape(text) or " "))
    return '<div class="cs-code">%s</div>' % "".join(out)
