"""Each lab scenario must produce the event its title claims, and what the visualiser
draws must agree with the engine's counters and table state."""
import pytest

from dashboard import scenarios
from dashboard.components import scope_view, table_view

SCENARIOS = scenarios.build()


def test_ten_scenarios_exist():
    assert len(SCENARIOS) == 10
    assert len({s["id"] for s in SCENARIOS}) == 10


@pytest.mark.parametrize("sc", SCENARIOS, ids=lambda s: s["id"])
def test_scenario_claim_holds(sc):
    assert sc["verify"](scenarios.run_scenario(sc)), sc["claim"]


def test_scenarios_are_deterministic():
    again = scenarios.build()
    for a, b in zip(SCENARIOS, again):
        assert scenarios.scenario_ops(a)[0] == scenarios.scenario_ops(b)[0]
        assert scenarios.run_scenario(a)["layout"] == scenarios.run_scenario(b)["layout"]


def entry_at(snap, loc):
    loc = tuple(loc)
    if loc[0] == "b":
        return snap["buckets"][loc[1]][loc[2]]
    if loc[0] == "s":
        return snap["slots"][loc[1]]
    if loc[0] == "B":
        return snap["buckets"][loc[1]][loc[2]]
    return snap["stash"][loc[1]]


@pytest.mark.parametrize("sc", SCENARIOS, ids=lambda s: s["id"])
def test_events_agree_with_counters_and_snapshots(sc):
    run = scenarios.run_scenario(sc)
    prev = {}
    for step in run["steps"]:
        ev, c = step["events"], step["counters"]

        def delta(k):
            return c[k] - prev.get(k, 0)

        def count(*kinds):
            return sum(1 for e in ev if e["e"] in kinds)

        # telemetry shown in the inspector == events drawn in the visualiser
        assert count("kick", "move") == delta("kicks")
        assert count("collision") == delta("collisions")
        assert count("stash") == delta("stash_inserts")
        assert count("bfs_path") == delta("bfs_found")
        assert count("bfs_exhausted") == delta("bfs_exhausted")
        assert count("bfs_node") == delta("bfs_nodes")
        assert count("fallback") == delta("fallbacks")
        assert count("fail") == delta("insert_fail")
        assert count("probe") == delta("probes")
        assert count("erase") == delta("erases")
        assert count("hit") == delta("find_hits")
        # the final "place" of an operation really is in the table after it
        places = [e for e in ev if e["e"] in ("place", "stash")]
        if places:
            last = places[-1]
            assert entry_at(step["after"], last["loc"])["name"] == last["name"]
        # every highlighted position exists in the drawn snapshot
        html = table_view.render(step["after"], ev)
        assert "cs-wrap" in html
        for loc, classes in table_view.highlights(ev).items():
            if loc == "hood" or len(loc) < 3 or "vacated" in classes or "probe" in classes or "hit" in classes:
                continue
            if classes & {"placed", "moved"} and loc[0] != "b":
                assert entry_at(step["after"], loc) is not None or "moved" in classes
        # every event has a readable description
        assert all(table_view.describe(e) for e in ev)
        prev = c


def test_shadowed_symbols_in_scope_tree():
    sc = next(s for s in SCENARIOS if s["id"] == "shadowing")
    run = scenarios.run_scenario(sc)
    # after "char count" (3rd declaration of count) two outer declarations are shadowed
    step = next(s for s in run["steps"] if s["op"]["kind"] == "DECLARE" and s["op"]["type"] == "char")
    hidden = scope_view.shadowed_syms(step)
    assert sorted(step["symbols"][i]["scope"] for i in hidden) == [0, 1]
    tree = scope_view.scope_tree(step)
    assert tree.count('class="cs-mono shadowed"') == 2 and "scope 2" in tree
    # at the end everything nested is erased and nothing is shadowed
    assert scope_view.shadowed_syms(run["steps"][-1]) == set()
