"""Run every test suite and record what actually happened in results/test_status.json.

    python tools/run_all_tests.py

Suites: C++ unit tests (native binary and, on Windows with WSL, the Linux binary) and pytest.
The dashboard's Overview page reads the file written here.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd):
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=1800)
        return p.returncode, (p.stdout + p.stderr).strip()
    except Exception as exc:
        return -1, repr(exc)


def cpp_suite(cmd):
    code, out = run(cmd)
    m = re.search(r"(\d+) checks, (\d+) failed", out)
    checks, failed = (int(m.group(1)), int(m.group(2))) if m else (0, 1)
    return {"ok": code == 0 and failed == 0, "checks": checks, "failed": failed, "command": " ".join(cmd).replace(ROOT, ".").replace("\\", "/"),
            "summary": out.splitlines()[-1] if out else "no output"}


def main():
    suites = {}
    native = os.path.join(ROOT, "build", "colliscope_tests" + (".exe" if os.name == "nt" else ""))
    if os.path.exists(native):
        label = "C++ unit tests (%s)" % ("Windows MinGW build" if os.name == "nt" else "native build")
        suites[label] = cpp_suite([native])
    if os.name == "nt" and os.path.exists(os.path.join(ROOT, "build", "colliscope_tests")):
        suites["C++ unit tests (Linux build via WSL)"] = cpp_suite(["wsl.exe", "--cd", ROOT, "-e", "./build/colliscope_tests"])
    code, out = run([sys.executable, "-m", "pytest", "tests/python", "-q", "-p", "no:cacheprovider"])
    tail = out.splitlines()[-1] if out else "no output"
    counts = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|error)", tail)}
    suites["Python tests (pytest)"] = {"ok": code == 0, "passed": counts.get("passed", 0),
                                       "failed": counts.get("failed", 0) + counts.get("error", 0),
                                       "skipped": counts.get("skipped", 0),
                                       "command": "python -m pytest tests/python -q", "summary": tail.strip("= ")}
    status = {"timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "python": sys.version.split()[0], "suites": suites}
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    with open(os.path.join(ROOT, "results", "test_status.json"), "w", newline="\n") as f:
        json.dump(status, f, indent=1)
    for name, s in suites.items():
        print("%-45s %s  %s" % (name, "PASS" if s["ok"] else "FAIL", s["summary"]))
    return 0 if all(s["ok"] for s in suites.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
