"""S04 生物实验样本计数与误差线。

用法（题面约定）：
    python make_plot.py <raw.csv> <design.json> <输出目录>

产出：figure.svg、figure.png（600 dpi）、caption.txt、result.json。
规则：技术重复先在个体内聚合，再按个体数 n 统计；配对设计缺一整个体剔除；
线性用算术均值，对数先 log10 聚合与统计再换回原单位。
"""
from __future__ import annotations

import math
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

matplotlib.rcParams["svg.fonttype"] = "none"

T_CRIT_975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
              8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145,
              15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
              21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056,
              27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def _get(design: dict, *names, default=None):
    for name in names:
        if name in design and design[name] not in (None, ""):
            return design[name]
    return default


def _as_bool(value, default=False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "y", "是", "配对", "paired")


def _num(value):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _t_crit(df: int) -> float:
    if df <= 0:
        return float("nan")
    return T_CRIT_975.get(df, 1.96)


def run(raw_path: str, design_path: str, out_dir: str) -> int:
    raw_path, design_path, out_dir = (os.path.abspath(p) for p in (raw_path, design_path, out_dir))
    os.makedirs(out_dir, exist_ok=True)
    design = common.read_json(design_path)
    if not isinstance(design, dict):
        design = {}
    case = common.load_case_near(design_path)
    header, rows = common.read_csv_rows(raw_path)
    if not header:
        return common.fail(out_dir, case, "raw.csv 读不出表头")

    group_col = common.pick_column(header, ["group", "condition", "treatment", "组别", "分组", "处理"],
                                   ["group", "condition", "treatment", "组"])
    subject_col = common.pick_column(header, ["subject", "subject_id", "sample", "individual", "id",
                                              "个体", "样本", "样本编号", "受试者"],
                                     ["subject", "sample", "individual", "id", "个体", "样本"])
    rep_col = common.pick_column(header, ["replicate", "rep", "technical_replicate", "重复", "技术重复"],
                                 ["replicate", "rep", "重复"])
    value_col = common.pick_column(header, ["value", "measurement", "signal", "response", "测量值", "数值", "值"],
                                   ["value", "measure", "signal", "response", "测量", "数值"])
    if not group_col:
        for candidate in (design.get("group_column"), design.get("group"), "group"):
            if candidate in header:
                group_col = candidate
                break
    if not subject_col:
        for candidate in (design.get("subject_column"), design.get("subject"), "subject"):
            if candidate in header:
                subject_col = candidate
                break
    if not rep_col:
        for candidate in (design.get("replicate_column"), design.get("replicate"), "replicate"):
            if candidate in header:
                rep_col = candidate
                break
    if not value_col:
        for candidate in (design.get("value_column"), design.get("value"), "value"):
            if candidate in header:
                value_col = candidate
                break
    if not (group_col and subject_col and value_col):
        return common.fail(out_dir, case, f"缺关键列：group={group_col}, subject={subject_col}, value={value_col}")

    idx_g = header.index(group_col)
    idx_s = header.index(subject_col)
    idx_r = header.index(rep_col) if rep_col else None
    idx_v = header.index(value_col)

    scale = str(_get(design, "scale", "processing", "口径", default="linear")).lower()
    log_scale = scale.startswith("log") or _as_bool(_get(design, "log", "log10"))
    err_raw = str(_get(design, "error_type", "error_bar", "error", "误差线", default="sem")).lower()
    if "sd" in err_raw and "sem" not in err_raw:
        err_type = "sd"
    elif "ci" in err_raw or "置信" in err_raw or "95" in err_raw:
        err_type = "ci95"
    else:
        err_type = "sem"
    paired = _as_bool(_get(design, "paired", "pairing", "配对", default=False))
    groups_design = _get(design, "groups", "conditions", "组别", default=None)
    group_order = [str(g) for g in groups_design] if isinstance(groups_design, list) else None

    # 汇总：group -> subject -> [values]
    data: dict[str, dict[str, list[float]]] = {}
    for row in rows:
        if len(row) <= max(idx_g, idx_s, idx_v):
            continue
        group = row[idx_g].strip()
        subject = row[idx_s].strip()
        value = _num(row[idx_v])
        if value is None or not subject:
            continue
        data.setdefault(group, {}).setdefault(subject, []).append(value)
    if not data:
        return common.fail(out_dir, case, "没有可用数值行")

    groups = group_order or list(data.keys())
    groups = [g for g in groups if g in data] or list(data.keys())

    # 配对：任一组缺失的个体整体剔除
    excluded_pairs: list[str] = []
    if paired and len(groups) > 1:
        common_subjects = set(data[groups[0]])
        for group in groups[1:]:
            common_subjects &= set(data[group])
        for group in groups:
            excluded_pairs += [s for s in data[group] if s not in common_subjects]
        for group in groups:
            data[group] = {s: v for s, v in data[group].items() if s in common_subjects}
        if not common_subjects:
            return common.fail(out_dir, case, "配对设计下没有跨组齐全的个体")

    stats = []
    for group in groups:
        subjects = data.get(group, {})
        subject_means = []
        for values in subjects.values():
            if log_scale:
                logs = [math.log10(v) for v in values if v > 0]
                if not logs:
                    continue
                subject_means.append(10 ** float(np.mean(logs)))
            else:
                subject_means.append(float(np.mean(values)))
        n = len(subject_means)
        if n == 0:
            continue
        if log_scale:
            logs = [math.log10(v) for v in subject_means if v > 0]
            center_log = float(np.mean(logs)) if logs else float("nan")
            center = 10 ** center_log
            if n > 1:
                sd_log = float(np.std(logs, ddof=1))
                if err_type == "sd":
                    low, high = 10 ** (center_log - sd_log), 10 ** (center_log + sd_log)
                elif err_type == "ci95":
                    half = _t_crit(n - 1) * sd_log / math.sqrt(n)
                    low, high = 10 ** (center_log - half), 10 ** (center_log + half)
                else:
                    half = sd_log / math.sqrt(n)
                    low, high = 10 ** (center_log - half), 10 ** (center_log + half)
            else:
                low = high = center
        else:
            center = float(np.mean(subject_means))
            if n > 1:
                sd = float(np.std(subject_means, ddof=1))
                if err_type == "sd":
                    low, high = center - sd, center + sd
                elif err_type == "ci95":
                    half = _t_crit(n - 1) * sd / math.sqrt(n)
                    low, high = center - half, center + half
                else:
                    half = sd / math.sqrt(n)
                    low, high = center - half, center + half
            else:
                low = high = center
        stats.append({"group": group, "n": n, "mean": center, "low": low, "high": high,
                      "subject_means": subject_means, "subjects": sorted(subjects)})

    if not stats:
        return common.fail(out_dir, case, "没有可统计的组")

    fig, ax = plt.subplots(figsize=(max(3.2, 1.1 * len(stats) + 1.6), 3.6))
    palette = ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3", "#937860"]
    rng = np.random.default_rng(7)
    for i, item in enumerate(stats):
        color = palette[i % len(palette)]
        xs = np.full(len(item["subject_means"]), i, dtype=float) + rng.uniform(-0.08, 0.08, len(item["subject_means"]))
        ax.scatter(xs, item["subject_means"], s=26, color=color, alpha=0.85, zorder=3, edgecolors="white", linewidths=0.5)
        ax.errorbar([i], [item["mean"]], yerr=[[max(item["mean"] - item["low"], 0)], [max(item["high"] - item["mean"], 0)]],
                    fmt="o", color="black", capsize=5, markersize=5, linewidth=1.2, zorder=4)
    if paired and len(stats) > 1 and all(len(s["subject_means"]) == len(stats[0]["subject_means"]) for s in stats):
        for k in range(len(stats[0]["subject_means"])):
            ys = [s["subject_means"][k] for s in stats]
            ax.plot(range(len(stats)), ys, color="#999999", linewidth=0.7, alpha=0.6, zorder=1)
    ax.set_xticks(range(len(stats)))
    ax.set_xticklabels([f"{s['group']}\nn={s['n']}" for s in stats])
    ax.set_ylabel(str(_get(design, "y_label", "ylabel", "纵轴", default="Measured value")))
    if log_scale:
        ax.set_yscale("log")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    svg_path = os.path.join(out_dir, "figure.svg")
    png_path = os.path.join(out_dir, "figure.png")
    fig.savefig(svg_path, format="svg")
    fig.savefig(png_path, format="png", dpi=600)
    plt.close(fig)

    err_label = {"sem": "SEM", "sd": "SD", "ci95": "95% CI"}[err_type]
    scale_label = "log10-transformed" if log_scale else "linear"
    n_text = ", ".join(f"{s['group']} n={s['n']}" for s in stats)
    caption = (
        f"Biological replicates were first aggregated within each independent subject "
        f"({scale_label} scale); technical replicates were not counted as independent samples. "
        f"Data are shown as individual subject values with mean +/- {err_label} "
        f"({n_text})." + (" Paired observations are connected by grey lines." if paired else "")
    )
    with open(os.path.join(out_dir, "caption.txt"), "w", encoding="utf-8") as fh:
        fh.write(caption + "\n")

    common.write_result(out_dir, case, "ok", ["figure.svg", "figure.png", "caption.txt"],
                        uncertainty=[f"配对剔除个体：{', '.join(sorted(set(excluded_pairs)))}"] if excluded_pairs else [],
                        extra={"statistics": [{k: v for k, v in s.items() if k != "subject_means"} for s in stats],
                               "error_type": err_type, "paired": paired, "scale": scale_label})
    common.mirror_outputs(out_dir)
    print(f"[make_plot] {len(stats)} groups, error={err_type}, paired={paired}, log={log_scale}", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("用法: python make_plot.py <raw.csv> <design.json> <输出目录>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2], sys.argv[3]))
