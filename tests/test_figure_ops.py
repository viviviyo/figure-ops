"""figure-ops 回归：跑四个确定性入口，断言关键产物与数值。

用法：python tests/test_figure_ops.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
FIX = os.path.join(ROOT, "tests", "fixtures")
OUT = os.path.join(ROOT, "_test_out")
PY = sys.executable


def run(*args):
    proc = subprocess.run([PY, *args], cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"{args[0]} failed:\n{proc.stdout}\n{proc.stderr}")


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f"  ok  {message}")


def test_export():
    run(os.path.join(SCRIPTS, "export_artwork.py"),
        os.path.join(FIX, "export", "spec.json"),
        os.path.join(FIX, "export", "maker.py"),
        os.path.join(OUT, "export"))
    with open(os.path.join(OUT, "export", "preflight.json"), encoding="utf-8") as fh:
        pre = json.load(fh)
    check(pre["all_pass"], "S06 预检 all_pass")
    check(any(c["id"] == "resolution_dpi" for c in pre["checks"]), "S06 有 dpi 实测项")
    line_width = next(c for c in pre["checks"] if c["id"] == "line_width")
    check(line_width["measured"] is not None and "PIL" in line_width["method"],
          "S06 line_width 来自 TIFF 像素实测")
    with open(os.path.join(OUT, "export", "result.json"), encoding="utf-8") as fh:
        result = json.load(fh)
    check(result.get("case_id") == "S06-demo", "S06 result.json 继承 case_id")


def test_digitize():
    run(os.path.join(FIX, "digitize", "make.py"))
    run(os.path.join(SCRIPTS, "digitize.py"),
        os.path.join(FIX, "digitize", "chart.png"),
        os.path.join(FIX, "digitize", "meta.json"),
        os.path.join(OUT, "digitize"))
    with open(os.path.join(OUT, "digitize", "data.csv"), encoding="utf-8") as fh:
        rows = [line.strip().split(",") for line in fh if line.strip()]
    check(len(rows) > 100, "S05 data.csv 有足够数据点")
    first_a = next(r for r in rows[1:] if r[0] == "A")
    check(abs(float(first_a[2]) - 2.0) < 0.2, "S05 A 系列起点 y≈2")


def test_counts():
    run(os.path.join(SCRIPTS, "make_plot.py"),
        os.path.join(FIX, "counts", "raw.csv"),
        os.path.join(FIX, "counts", "design.json"),
        os.path.join(OUT, "counts"))
    with open(os.path.join(OUT, "counts", "result.json"), encoding="utf-8") as fh:
        result = json.load(fh)
    check(all(item["n"] == 3 for item in result["statistics"]), "S04 每组 n=3")
    check(result["paired"] is True, "S04 配对标记")


def test_battery():
    run(os.path.join(SCRIPTS, "plot_cycles.py"),
        os.path.join(FIX, "battery", "data.csv"),
        os.path.join(FIX, "battery", "config.json"),
        os.path.join(OUT, "battery"))
    with open(os.path.join(OUT, "battery", "result.json"), encoding="utf-8") as fh:
        result = json.load(fh)
    check(result["cycles_detected"] == 5, "S02 识别 5 圈")


def main():
    os.makedirs(OUT, exist_ok=True)
    tests = [test_export, test_digitize, test_counts, test_battery]
    for test in tests:
        print(f"[{test.__name__}]")
        test()
    print(f"\n{len(tests)}/{len(tests)} passed")


if __name__ == "__main__":
    main()
