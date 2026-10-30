"""Headless run of every dashboard page with Streamlit's AppTest."""
import os

import pytest
from streamlit.testing.v1 import AppTest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(ROOT, "dashboard", "app.py")
PAGES = ["Overview", "Interactive Symbol Table Lab", "Benchmark & Comparison"]


def open_page(page):
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state["page"] = page
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page):
    at = open_page(page)
    assert at.sidebar.radio[0].value == page
    assert len(at.error) == 0, [e.value for e in at.error]


def button(at, label):
    return next(b for b in at.button if b.label == label)


def test_lab_stepping_and_scenarios():
    at = open_page("Interactive Symbol Table Lab")
    assert at.session_state["lab_pos"] == 0
    button(at, "Step forward").click().run()
    button(at, "Step forward").click().run()
    assert at.session_state["lab_pos"] == 2
    button(at, "Step back").click().run()
    assert at.session_state["lab_pos"] == 1
    button(at, "Run all").click().run()
    n = len(at.session_state["lab_run"]["steps"])
    assert at.session_state["lab_pos"] == n
    button(at, "Reset").click().run()
    assert at.session_state["lab_pos"] == 0
    # every prebuilt scenario loads, verifies its claim and renders at its last step
    scenario_box = next(s for s in at.selectbox if s.label == "Scenario")
    for i in range(10):
        scenario_box.select_index(i).run()
        assert not at.exception
        assert any("claim verified on this run" in m.value for m in at.markdown)
        button(at, "Run all").click().run()
        assert not at.exception
        scenario_box = next(s for s in at.selectbox if s.label == "Scenario")


def test_lab_custom_inputs_and_errors():
    at = open_page("Interactive Symbol Table Lab")
    source = lambda: next(r for r in at.radio if r.label == "Input")
    source().set_value("Custom trace").run()
    assert not at.exception and len(at.session_state["lab_run"]["steps"]) == 14
    at.text_area[0].set_value("DECLARE a\nBOGUS b\n").run()
    assert any("Invalid trace" in e.value and "line 2" in e.value for e in at.error)
    source().set_value("C code").run()
    assert not at.exception and len(at.session_state["lab_run"]["steps"]) > 20
    at.text_area[0].set_value("int x __attribute__((unused));").run()
    assert any("pycparser could not parse" in e.value for e in at.error)
    # switching the algorithm re-executes the same trace on another table
    at.text_area[0].set_value("int a; int b; void f() { int a; a = b; }").run()
    algo = next(s for s in at.selectbox if s.label == "Algorithm")
    for name in ("chaining", "cuckoo", "svc", "svc_bfs", "hopscotch"):
        algo.select(name).run()
        assert not at.exception
        assert at.session_state["lab_run"]["table"].cfg["algo"] == name
        algo = next(s for s in at.selectbox if s.label == "Algorithm")


def test_benchmark_comparison_shows_file_data():
    at = open_page("Benchmark & Comparison")
    assert not at.exception
    assert len(at.dataframe) >= 2
    # test dataset selection in benchmark comparison
    box = next(s for s in at.selectbox if s.label == "Select dataset for detailed breakdown")
    for name in ("cjson_nested", "shadow_heavy"):
        box.select(name).run()
        assert not at.exception
        box = next(s for s in at.selectbox if s.label == "Select dataset for detailed breakdown")
