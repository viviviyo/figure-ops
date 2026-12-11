"""S05 曲线图片的数据恢复与可编辑重绘。

用法（题面约定）：
    python digitize.py <图片> <meta.json> <输出目录>

产出：data.csv（series,x,y）、figure.svg（文字为 <text>、曲线为真实 SVG 图元）、result.json。
恢复的是图片上可辨认的估读值，不冒充原始测量记录；读不出就写明 uncertainty。
"""
from __future__ import annotations

import csv
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

matplotlib.rcParams["svg.fonttype"] = "none"

COLOR_ALIASES = {
    "red": (220, 30, 30), "blue": (30, 60, 220), "green": (30, 150, 60),
    "black": (0, 0, 0), "orange": (240, 140, 20), "purple": (130, 70, 180),
    "gray": (120, 120, 120), "grey": (120, 120, 120), "cyan": (30, 170, 190),
    "magenta": (200, 40, 160), "brown": (140, 90, 50), "olive": (120, 120, 30),
}


def _rgb(value) -> tuple[int, int, int] | None:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return tuple(int(v) for v in value[:3])  # type: ignore[return-value]
    if isinstance(value, str):
        text = value.strip().lower()
        if text in COLOR_ALIASES:
            return COLOR_ALIASES[text]
        if text.startswith("#") and len(text) in (7, 4):
            if len(text) == 4:
                text = "#" + "".join(ch * 2 for ch in text[1:])
            return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
        import matplotlib.colors as mcolors

        try:
            return tuple(int(round(c * 255)) for c in mcolors.to_rgb(text))
        except ValueError:
            return None
    return None


def _detect_frame(gray: np.ndarray) -> tuple[int, int, int, int] | None:
    """找最外层的坐标框：长黑线的行/列。返回 (left, top, right, bottom)。"""
    dark = gray < 110
    h, w = dark.shape
    row_counts = dark.sum(axis=1)
    col_counts = dark.sum(axis=0)
    rows = [i for i in range(h) if row_counts[i] > w * 0.35]
    cols = [i for i in range(w) if col_counts[i] > h * 0.35]
    if len(rows) >= 2 and len(cols) >= 2:
        return min(cols), min(rows), max(cols), max(rows)
    return None


def _parse_box(meta: dict, shape: tuple[int, int]):
    h, w = shape
    for key in ("axes_box", "plot_box", "bbox", "plot_area", "axes_pixel", "frame", "box"):
        val = meta.get(key)
        if isinstance(val, (list, tuple)) and len(val) == 4:
            x0, y0, x1, y1 = (float(v) for v in val)
            if max(x0, y0, x1, y1) <= 1.5:
                return int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)
            return int(x0), int(y0), int(x1), int(y1)
    return None


def _axis_meta(meta: dict, axis: str):
    for key in (axis, f"{axis}_axis", f"{axis}Axis"):
        val = meta.get(key)
        if isinstance(val, dict):
            return val
    return {}


def _calibrate(box, xm: dict, ym: dict):
    left, top, right, bottom = box
    xmin = float(xm.get("min", xm.get("xmin", xm.get("start", 0))))
    xmax = float(xm.get("max", xm.get("xmax", xm.get("end", 1))))
    ymin = float(ym.get("min", ym.get("ymin", ym.get("start", 0))))
    ymax = float(ym.get("max", ym.get("ymax", ym.get("end", 1))))
    xscale = str(xm.get("scale", xm.get("type", "linear"))).lower()
    yscale = str(ym.get("scale", ym.get("type", "linear"))).lower()
    return (xmin, xmax, xscale), (ymin, ymax, yscale)


def _to_value(pixel: float, pix0: float, pix1: float, lo: float, hi: float, scale: str, invert: bool = False) -> float:
    ratio = (pix1 - pixel) / (pix1 - pix0) if invert else (pixel - pix0) / (pix1 - pix0)
    ratio = min(max(ratio, 0.0), 1.0)
    if scale in ("log", "log10", "logarithmic"):
        lo = max(lo, 1e-12)
        return 10 ** (np.log10(lo) + ratio * (np.log10(hi) - np.log10(lo)))
    return lo + ratio * (hi - lo)


def _series_from_meta(meta: dict) -> list[dict]:
    for key in ("series", "lines", "curves", "dataset", "datasets"):
        val = meta.get(key)
        if isinstance(val, list):
            out = []
            for i, item in enumerate(val):
                if isinstance(item, dict):
                    out.append({"name": item.get("name") or item.get("label") or f"series{i + 1}",
                                "color": item.get("color", item.get("colour")),
                                "type": str(item.get("type", item.get("chart", "line"))).lower()})
                elif isinstance(item, str):
                    out.append({"name": item, "color": None, "type": "line"})
            return out
    return []


def _extract(image: np.ndarray, box, entries: list[dict], xinfo, yinfo):
    left, top, right, bottom = box
    crop = image[top:bottom + 1, left:right + 1]
    h, w, _ = crop.shape
    (xmin, xmax, xscale), (ymin, ymax, yscale) = xinfo, yinfo
    series = []

    if not entries:
        # 没有给系列颜色：把明显非灰的像素按色相聚类
        flat = crop.reshape(-1, 3).astype(int)
        mx, mn = flat.max(axis=1), flat.min(axis=1)
        colored = flat[(mx - mn) > 40]
        if len(colored) == 0:
            return series
        import matplotlib.colors as mcolors
        hsv = mcolors.rgb_to_hsv(colored.reshape(-1, 1, 3) / 255.0).reshape(-1, 3)
        hist, edges = np.histogram(hsv[:, 0], bins=12, range=(0, 1))
        for idx in np.argsort(hist)[::-1][:4]:
            if hist[idx] < 20:
                continue
            mask_hue = np.abs(hsv[:, 0] - (edges[idx] + edges[idx + 1]) / 2) < 0.04
            rgb = colored[mask_hue].mean(axis=0)
            entries.append({"name": f"series{len(entries) + 1}",
                            "color": tuple(int(v) for v in rgb), "type": "line"})

    for entry in entries:
        color = _rgb(entry.get("color"))
        if color is None:
            continue
        dist = np.abs(crop.astype(int) - np.array(color)).sum(axis=2)
        mask = dist < 160
        if not mask.any():
            continue
        if entry.get("type") in ("bar", "bars", "column", "histogram"):
            col_has = mask.any(axis=0)
            runs, start = [], None
            for x in range(w):
                if col_has[x] and start is None:
                    start = x
                elif not col_has[x] and start is not None:
                    runs.append((start, x - 1))
                    start = None
            if start is not None:
                runs.append((start, w - 1))
            points = []
            for x0, x1 in runs:
                if x1 - x0 < 1:
                    continue
                ys = np.where(mask[:, x0:x1 + 1].any(axis=1))[0]
                if len(ys) == 0:
                    continue
                cx = (x0 + x1) / 2.0
                xv = _to_value(cx, 0, w - 1, xmin, xmax, xscale)
                yv = _to_value(float(ys.min()), 0, h - 1, ymin, ymax, yscale, invert=True)
                points.append((xv, yv))
        else:
            points = []
            for x in range(w):
                ys = np.where(mask[:, x])[0]
                if len(ys) == 0:
                    continue
                yv = _to_value(float(np.median(ys)), 0, h - 1, ymin, ymax, yscale, invert=True)
                xv = _to_value(float(x), 0, w - 1, xmin, xmax, xscale)
                points.append((xv, yv))
            if len(points) > 400:
                step = len(points) / 400.0
                points = [points[int(i * step)] for i in range(400)]
        if points:
            series.append({"name": entry.get("name", "series"), "color": color,
                           "type": entry.get("type", "line"), "points": points})
    return series


def run(image_path: str, meta_path: str, out_dir: str) -> int:
    image_path, meta_path, out_dir = (os.path.abspath(p) for p in (image_path, meta_path, out_dir))
    os.makedirs(out_dir, exist_ok=True)
    meta = common.read_json(meta_path)
    if not isinstance(meta, dict):
        meta = {}
    case = common.load_case_near(meta_path)
    try:
        with Image.open(image_path) as img:
            image = np.asarray(img.convert("RGB"))
    except Exception as exc:  # noqa: BLE001
        return common.fail(out_dir, case, f"读不了图片：{exc}")

    gray = image.mean(axis=2)
    box = _parse_box(meta, gray.shape) or _detect_frame(gray)
    if not box:
        return common.fail(out_dir, case, "找不到坐标框，也没有在 meta.json 中给出像素坐标框")

    xm = _axis_meta(meta, "x")
    ym = _axis_meta(meta, "y")
    xinfo = (float(xm.get("min", xm.get("xmin", 0))), float(xm.get("max", xm.get("xmax", 1))),
             str(xm.get("scale", xm.get("type", "linear"))).lower())
    yinfo = (float(ym.get("min", ym.get("ymin", 0))), float(ym.get("max", ym.get("ymax", 1))),
             str(ym.get("scale", ym.get("type", "linear"))).lower())
    entries = _series_from_meta(meta)
    series = _extract(image, box, entries, xinfo, yinfo)

    if not series:
        return common.fail(out_dir, case, "没有从图中提取到任何系列（颜色阈值或坐标框可能不对）")

    csv_path = os.path.join(out_dir, "data.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["series", "x", "y"])
        for item in series:
            for x, y in item["points"]:
                writer.writerow([item["name"], f"{x:.6g}", f"{y:.6g}"])

    fig, ax = plt.subplots(figsize=(5, 3.6))
    for item in series:
        xs = [p[0] for p in item["points"]]
        ys = [p[1] for p in item["points"]]
        color = np.array(item["color"]) / 255.0
        if item["type"] in ("bar", "bars", "column", "histogram"):
            xs_arr = np.asarray(xs)
            widths = np.diff(xs_arr).mean() * 0.7 if len(xs_arr) > 1 else (max(xinfo[1] - xinfo[0], 1) * 0.1)
            ax.bar(xs_arr, ys, width=widths, color=color, label=item["name"])
        else:
            ax.plot(xs, ys, color=color, label=item["name"], linewidth=1.4)
    ax.set_xlim(xinfo[0], xinfo[1])
    if yinfo[2] in ("log", "log10", "logarithmic"):
        ax.set_yscale("log")
    ax.set_ylim(yinfo[0], yinfo[1])
    ax.set_xlabel(str(xm.get("label", xm.get("name", "x"))))
    ax.set_ylabel(str(ym.get("label", ym.get("name", "y"))))
    ax.legend(frameon=False)
    fig.tight_layout()
    svg_path = os.path.join(out_dir, "figure.svg")
    fig.savefig(svg_path, format="svg")
    plt.close(fig)

    with open(svg_path, "r", encoding="utf-8", errors="ignore") as fh:
        svg_text = fh.read()
    text_ok = "<text" in svg_text
    common.write_result(out_dir, case, "ok" if text_ok else "partial",
                        ["data.csv", "figure.svg"],
                        uncertainty=[] if text_ok else ["SVG 文字未保留为 <text>，可编辑性受限"],
                        extra={"series_count": len(series),
                               "points": {item["name"]: len(item["points"]) for item in series},
                               "axes_box": list(box)})
    common.mirror_outputs(out_dir)
    print(f"[digitize] {len(series)} series -> data.csv / figure.svg", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("用法: python digitize.py <图片> <meta.json> <输出目录>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2], sys.argv[3]))
