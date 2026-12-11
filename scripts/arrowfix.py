"""G02 关系图的箭头校正与版面重排。

用法：
    python arrowfix.py <case.json> <输出目录>

case.json 关键字段：
    nodes: [{id, label}]
    edges: [{from, to, label}]   # 正确关系以输入为准
    layout: "horizontal" | "vertical"
    output_name: 默认 figure.svg

按正确关系重绘：节点成框、箭头只在 edges 里存在时画，横/竖版自动分层。
产出 figure.svg、figure.png、change_notes.json、result.json。
"""
from __future__ import annotations

import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

matplotlib.rcParams["svg.fonttype"] = "none"


def _layers(nodes, edges):
    ids = [n["id"] for n in nodes]
    indeg = {i: 0 for i in ids}
    adj = {i: [] for i in ids}
    for edge in edges:
        src, dst = edge.get("from"), edge.get("to")
        if src in adj and dst in indeg:
            adj[src].append(dst)
            indeg[dst] += 1
    layer = {i: 0 for i in ids}
    queue = [i for i in ids if indeg[i] == 0] or ids[:1]
    seen = set(queue)
    while queue:
        current = queue.pop(0)
        for nxt in adj[current]:
            layer[nxt] = max(layer[nxt], layer[current] + 1)
            indeg[nxt] -= 1
            if indeg[nxt] <= 0 and nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    for i in ids:
        if i not in seen:
            layer[i] = max(layer.values()) + 1 if layer else 0
    return layer


def run(case_path: str, out_dir: str) -> int:
    case_path, out_dir = os.path.abspath(case_path), os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    case = common.read_json(case_path)
    if not isinstance(case, dict):
        case = {}
    nodes = case.get("nodes") or []
    edges = case.get("edges") or case.get("relations") or []
    if not nodes or not edges:
        return common.fail(out_dir, case, "case.json 需要同时给出 nodes 与 edges")

    layout = str(case.get("layout", "horizontal")).lower()
    layer = _layers(nodes, edges)
    by_layer: dict[int, list[dict]] = {}
    for node in nodes:
        by_layer.setdefault(layer.get(node["id"], 0), []).append(node)
    max_layer = max(by_layer)
    max_rows = max(len(v) for v in by_layer.values())

    margin, box_w, box_h = 0.9, 1.7, 0.62
    if layout == "vertical":
        width = max_rows * (box_w + 0.5) + margin
        height = (max_layer + 1) * (box_h + 1.15) + margin
    else:
        width = (max_layer + 1) * (box_w + 1.35) + margin
        height = max_rows * (box_h + 0.65) + margin

    fig, ax = plt.subplots(figsize=(width, height))
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")

    positions = {}
    for depth, group in by_layer.items():
        for index, node in enumerate(group):
            if layout == "vertical":
                x = margin + (index + 0.5) * (box_w + 0.5) + (max_rows - len(group)) * (box_w + 0.5) / 2
                y = height - margin - (depth + 0.5) * (box_h + 1.15)
            else:
                x = margin + (depth + 0.5) * (box_w + 1.35)
                y = height - margin - (index + 0.5) * (box_h + 0.65) - (max_rows - len(group)) * (box_h + 0.65) / 2 + box_h / 2
            positions[node["id"]] = (x, y)
            box = FancyBboxPatch((x - box_w / 2, y - box_h / 2), box_w, box_h,
                                 boxstyle="round,pad=0.04,rounding_size=0.08",
                                 linewidth=1.0, edgecolor="#333333", facecolor="#EEF3FA")
            ax.add_patch(box)
            ax.text(x, y, str(node.get("label", node["id"])), ha="center", va="center", fontsize=8.5)

    for edge in edges:
        src, dst = positions.get(edge.get("from")), positions.get(edge.get("to"))
        if not src or not dst:
            continue
        arrow = FancyArrowPatch(src, dst, arrowstyle="-|>", mutation_scale=11,
                                linewidth=1.0, color="#444444", shrinkA=22, shrinkB=22,
                                connectionstyle="arc3,rad=0.0")
        ax.add_patch(arrow)
        if edge.get("label"):
            mx, my = (src[0] + dst[0]) / 2, (src[1] + dst[1]) / 2
            ax.text(mx, my + 0.12, str(edge["label"]), ha="center", va="bottom",
                    fontsize=6.5, color="#555555")

    fig.tight_layout(pad=0.2)
    out_name = case.get("output_name") or "figure.svg"
    svg_path = os.path.join(out_dir, out_name if out_name.lower().endswith(".svg") else "figure.svg")
    png_path = os.path.join(out_dir, "figure.png")
    fig.savefig(svg_path, format="svg")
    fig.savefig(png_path, format="png", dpi=200)
    plt.close(fig)

    notes = {"layout": layout, "nodes": [n["id"] for n in nodes],
             "edges": [f"{e.get('from')} -> {e.get('to')}" for e in edges],
             "note": "按输入的 nodes/edges 重绘，箭头方向完全取自 edges；未在 edges 中的关系不画。"}
    with open(os.path.join(out_dir, "change_notes.json"), "w", encoding="utf-8") as fh:
        json.dump(notes, fh, ensure_ascii=False, indent=2)
    common.write_result(out_dir, case, "ok", [os.path.basename(svg_path), "figure.png", "change_notes.json"],
                        extra={"node_count": len(nodes), "edge_count": len(edges), "layout": layout})
    common.mirror_outputs(out_dir)
    print(f"[arrowfix] {len(nodes)} nodes / {len(edges)} edges redrawn", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("用法: python arrowfix.py <case.json> <输出目录>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2]))
