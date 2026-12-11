"""S02 电池充放电与循环性能作图。

用法（题面约定）：
    python plot_cycles.py <数据.csv> <要求.json> <输出目录>

产出：figure.svg（必要时附 PNG 预览）、result.json。
口径：工步识别、单位换算、循环编号、保持率基准、容量类型、库仑效率定义全部服从配置；
缺测循环留空，不补造测量值。
"""
from __future__ import annotations

import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

matplotlib.rcParams["svg.fonttype"] = "none"


def _get(cfg: dict, *names, default=None):
    for name in names:
        if name in cfg and cfg[name] not in (None, ""):
            return cfg[name]
    return default


def _num(value):
    try:
        return float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def _classify_step(text: str) -> str | None:
    low = str(text).strip().lower()
    if any(k in low for k in ("discharge", "discharg", "放电", "dchg", "d-chg")):
        return "discharge"
    if any(k in low for k in ("charge", "充电", "chg")):
        return "charge"
    if any(k in low for k in ("rest", "静置", "pause")):
        return "rest"
    return None


def _mass_in_grams(cfg: dict):
    for key in ("active_mass", "mass", "active_material_mass", "活性物质质量"):
        val = cfg.get(key)
        if isinstance(val, dict):
            amount = _num(val.get("value"))
            unit = str(val.get("unit", "mg")).lower()
        else:
            amount = _num(val)
            unit = str(_get(cfg, "mass_unit", "active_mass_unit", default="mg")).lower()
        if amount:
            if unit in ("g", "gram", "grams", "克"):
                return amount
            if unit in ("ug", "µg", "微克"):
                return amount / 1e6
            return amount / 1000.0
    return None


def run(csv_path: str, config_path: str, out_dir: str) -> int:
    csv_path, config_path, out_dir = (os.path.abspath(p) for p in (csv_path, config_path, out_dir))
    os.makedirs(out_dir, exist_ok=True)
    cfg = common.read_json(config_path)
    if not isinstance(cfg, dict):
        cfg = {}
    header, rows = common.read_csv_rows(csv_path)
    case = common.load_case_near(config_path)
    if not header:
        return common.fail(out_dir, case, "电池测试记录读不出表头")

    cycle_col = common.pick_column(header, ["cycle", "cycle_number", "cycle_no", "循环", "循环号", "循环序号"],
                                   ["cycle", "循环"])
    step_col = common.pick_column(header, ["step", "step_type", "status", "mode", "state", "工步", "状态", "充放电"],
                                  ["step", "status", "mode", "工步", "状态"])
    cap_col = common.pick_column(header, ["capacity", "cap", "q", "容量", "比容量", "放电容量", "充电容量"],
                                 ["capacity", "cap", "容量"])
    volt_col = common.pick_column(header, ["voltage", "volt", "v", "电压"], ["voltage", "volt", "电压"])
    qcharge_col = common.pick_column(header, ["charge_capacity", "q_charge", "充电容量"], ["charge_capacity", "充电容量"])
    qdis_col = common.pick_column(header, ["discharge_capacity", "q_discharge", "放电容量"], ["discharge_capacity", "放电容量"])
    if not cycle_col:
        return common.fail(out_dir, case, f"找不到循环号列。现有列：{header}")
    if not (cap_col or (qcharge_col and qdis_col)):
        return common.fail(out_dir, case, f"找不到容量列。现有列：{header}")

    idx_cycle = header.index(cycle_col)
    idx_step = header.index(step_col) if step_col else None
    idx_cap = header.index(cap_col) if cap_col else None
    idx_qc = header.index(qcharge_col) if qcharge_col else None
    idx_qd = header.index(qdis_col) if qdis_col else None
    idx_v = header.index(volt_col) if volt_col else None

    mass_g = _mass_in_grams(cfg)
    cap_unit = str(_get(cfg, "capacity_unit", "unit", default="mAh")).lower()
    already_specific = cap_unit in ("mah/g", "mah g-1", "mah·g-1", "mag/g") or "specific" in cap_unit
    agg = str(_get(cfg, "aggregation", "capacity_aggregation", default="max")).lower()

    cycles: dict[int, dict[str, list[tuple[float, float]]]] = {}
    for row in rows:
        if len(row) <= idx_cycle:
            continue
        cycle_val = _num(row[idx_cycle])
        if cycle_val is None:
            continue
        cycle = int(round(cycle_val))
        step = _classify_step(row[idx_step]) if idx_step is not None and len(row) > idx_step else None
        cap = _num(row[idx_cap]) if idx_cap is not None and len(row) > idx_cap else None
        volt = _num(row[idx_v]) if idx_v is not None and len(row) > idx_v else None
        if step is None and idx_qc is not None and idx_qd is not None:
            # 宽表：一行内同时有充电/放电容量
            qc = _num(row[idx_qc]) if len(row) > idx_qc else None
            qd = _num(row[idx_qd]) if len(row) > idx_qd else None
            if qc is not None:
                cycles.setdefault(cycle, {}).setdefault("charge", []).append((qc, volt if volt is not None else np.nan))
            if qd is not None:
                cycles.setdefault(cycle, {}).setdefault("discharge", []).append((qd, volt if volt is not None else np.nan))
            continue
        if step not in ("charge", "discharge") or cap is None:
            continue
        cycles.setdefault(cycle, {}).setdefault(step, []).append((cap, volt if volt is not None else np.nan))

    if not cycles:
        return common.fail(out_dir, case, "没有识别出任何充放电循环（检查工步/容量列或列名映射）")

    def _to_specific(value: float) -> float:
        if already_specific:
            return value
        if not mass_g:
            return value
        return value / mass_g

    def _aggregate(points: list[tuple[float, float]]) -> float | None:
        values = [p[0] for p in points if p[0] is not None]
        if not values:
            return None
        if agg == "last":
            return values[-1]
        if agg == "sum":
            return float(sum(values))
        if agg == "mean":
            return float(np.mean(values))
        return float(max(values))

    per_cycle = []
    for cycle in sorted(cycles):
        qc = _aggregate(cycles[cycle].get("charge", []))
        qd = _aggregate(cycles[cycle].get("discharge", []))
        per_cycle.append({"cycle": cycle,
                          "charge": _to_specific(qc) if qc is not None else None,
                          "discharge": _to_specific(qd) if qd is not None else None,
                          "voltage_points": cycles[cycle]})

    capacity_type = str(_get(cfg, "capacity_type", "capacity_for_retention", default="discharge")).lower()
    key = "charge" if capacity_type.startswith("charge") else "discharge"
    baseline_cfg = _get(cfg, "retention_baseline", "baseline_cycle", "保持率基准", default=1)
    baseline = None
    if isinstance(baseline_cfg, str) and baseline_cfg.lower() in ("first", "initial", "首圈"):
        baseline = next((c[key] for c in per_cycle if c[key]), None)
    else:
        baseline_cycle = int(_num(baseline_cfg) or 1)
        baseline = next((c[key] for c in per_cycle if c["cycle"] == baseline_cycle), None)
    if baseline is None:
        baseline = next((c[key] for c in per_cycle if c[key]), None)

    ce_def = str(_get(cfg, "efficiency_definition", "coulombic_efficiency", default="discharge/charge")).lower()
    for item in per_cycle:
        qc, qd = item["charge"], item["discharge"]
        if baseline and item[key]:
            item["retention"] = item[key] / baseline * 100.0
        else:
            item["retention"] = None
        if qc and qd:
            item["ce"] = (qd / qc * 100.0) if ce_def.startswith("discharge") else (qc / qd * 100.0)
        else:
            item["ce"] = None

    target = int(_num(_get(cfg, "target_cycles", "max_cycle", default=0)) or 0)
    if target:
        per_cycle = [c for c in per_cycle if c["cycle"] <= target]
    width = _num(_get(cfg, "figure_width", "width_in", "plot_width", default=7.2)) or 7.2

    has_voltage = any(c["voltage_points"] for c in per_cycle)
    if has_voltage:
        fig, (ax, ax2) = plt.subplots(1, 2, figsize=(width, 3.4), gridspec_kw={"width_ratios": [1.15, 1]})
    else:
        fig, ax = plt.subplots(figsize=(width * 0.62, 3.4))
        ax2 = None

    xs = [c["cycle"] for c in per_cycle]
    charge = [c["charge"] if c["charge"] is not None else np.nan for c in per_cycle]
    discharge = [c["discharge"] if c["discharge"] is not None else np.nan for c in per_cycle]
    ax.plot(xs, charge, "o-", color="#DD8452", markersize=3.5, linewidth=1.2, label="Charge")
    ax.plot(xs, discharge, "s-", color="#4C72B0", markersize=3.2, linewidth=1.2, label="Discharge")
    ax.set_xlabel("Cycle number")
    ax.set_ylabel("Specific capacity (mAh g$^{-1}$)")
    ax.legend(frameon=False, loc="best")

    ce_vals = [c["ce"] if c["ce"] is not None else np.nan for c in per_cycle]
    if any(v == v for v in ce_vals):
        axr = ax.twinx()
        axr.plot(xs, ce_vals, "^:", color="#55A868", markersize=3, linewidth=1.0, label="Coulombic efficiency")
        axr.set_ylim(0, 120)
        axr.set_ylabel("Coulombic efficiency (%)")
        axr.legend(frameon=False, loc="lower right")

    if ax2 is not None:
        selected = [per_cycle[0]]
        if len(per_cycle) > 2:
            selected.append(per_cycle[len(per_cycle) // 2])
        if len(per_cycle) > 1:
            selected.append(per_cycle[-1])
        colors = ["#4C72B0", "#DD8452", "#55A868"]
        for color, item in zip(colors, selected):
            for step, style in (("charge", "-"), ("discharge", "--")):
                points = item["voltage_points"].get(step, [])
                if not points:
                    continue
                order = sorted(points, key=lambda p: p[0], reverse=(step == "charge"))
                cap = [_to_specific(p[0]) for p in order]
                volt = [p[1] for p in order]
                ax2.plot(cap, volt, style, color=color, linewidth=1.2,
                         label=f"cycle {item['cycle']} {step}")
        ax2.set_xlabel("Specific capacity (mAh g$^{-1}$)")
        ax2.set_ylabel("Voltage (V)")
        ax2.legend(frameon=False, fontsize=6.5)

    fig.tight_layout()
    svg_path = os.path.join(out_dir, "figure.svg")
    fig.savefig(svg_path, format="svg")
    plt.close(fig)

    summary = {
        "cycles_detected": len(per_cycle),
        "cycle_range": [per_cycle[0]["cycle"], per_cycle[-1]["cycle"]],
        "baseline_capacity": baseline,
        "capacity_type": key,
        "efficiency_definition": ce_def,
        "specific_capacity": bool(mass_g or already_specific),
        "missing_cycles": [c["cycle"] for c in per_cycle if c["retention"] is None],
    }
    with open(svg_path, "r", encoding="utf-8", errors="ignore") as fh:
        text_ok = "<text" in fh.read()
    common.write_result(out_dir, case, "ok" if text_ok else "partial", ["figure.svg"],
                        uncertainty=[] if text_ok else ["SVG 文字未保留为 <text>"],
                        extra=summary)
    common.mirror_outputs(out_dir)
    print(f"[plot_cycles] cycles={len(per_cycle)} baseline={baseline} CE={ce_def}", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("用法: python plot_cycles.py <数据.csv> <要求.json> <输出目录>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2], sys.argv[3]))
