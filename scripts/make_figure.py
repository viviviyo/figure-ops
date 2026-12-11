"""S03 荧光显微组图与比例尺。

用法（题面约定）：
    python make_figure.py <输入目录> <输出目录>

产出：figure.svg、figure.pdf、figure.png（300 dpi）、figure_info.json、result.json。
规则：同一通道在不同样品间共用同一显示范围；伪彩与 Merge 按配置；比例尺按物理像素尺寸换算；
保留完整视野与原始纵横比，不裁剪、不拉伸、不用生成模型重绘。
"""
from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

matplotlib.rcParams["svg.fonttype"] = "none"

CHANNEL_COLORS = {
    "blue": (0.15, 0.35, 1.0), "green": (0.1, 0.85, 0.25), "red": (1.0, 0.2, 0.2),
    "magenta": (0.95, 0.2, 0.85), "cyan": (0.1, 0.9, 0.9), "yellow": (1.0, 0.9, 0.1),
    "gray": (0.85, 0.85, 0.85), "grey": (0.85, 0.85, 0.85),
}
DEFAULT_ORDER = ["blue", "green", "red", "magenta", "cyan", "yellow", "gray"]


def _read_tiff(path: str):
    import tifffile

    with tifffile.TiffFile(path) as tif:
        pages = [page.asarray() for page in tif.pages]
        ome = tif.ome_metadata
    return pages, ome


def _parse_ome(ome: str | None):
    info = {"pixel_size_x": None, "pixel_size_y": None, "unit": "µm", "channels": []}
    if not ome:
        return info
    try:
        root = ET.fromstring(ome)
    except ET.ParseError:
        return info
    ns = {"ome": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
    pixels = root.find(".//ome:Pixels", ns) if ns else root.find(".//Pixels")
    if pixels is not None:
        size_x = pixels.get("PhysicalSizeX")
        size_y = pixels.get("PhysicalSizeY")
        info["pixel_size_x"] = float(size_x) if size_x else None
        info["pixel_size_y"] = float(size_y) if size_y else None
        info["unit"] = pixels.get("PhysicalSizeXUnit", "µm") or "µm"
    for ch in (root.findall(".//ome:Channel", ns) if ns else root.findall(".//Channel")):
        info["channels"].append({
            "name": ch.get("Name") or ch.get("ID") or "",
            "color": ch.get("Color"),
            "samples": ch.get("SamplesPerPixel"),
        })
    return info


def _sidecar_meta(path: str):
    for ext in (".json", ".meta.json"):
        cand = os.path.splitext(path)[0] + ext
        if os.path.isfile(cand):
            try:
                return common.read_json(cand)
            except ValueError:
                pass
    return {}


def _nice_length(value_um: float) -> float:
    if value_um <= 0:
        return 1.0
    exp = np.floor(np.log10(value_um))
    base = value_um / (10 ** exp)
    for candidate in (5, 2, 1):
        if base >= candidate:
            return candidate * 10 ** exp
    return 1 * 10 ** exp


def _to_rgb(gray: np.ndarray, color: tuple[float, float, float]) -> np.ndarray:
    norm = np.clip(gray, 0, 1)
    return np.stack([norm * color[0], norm * color[1], norm * color[2]], axis=-1)


def _scale_raw(data: np.ndarray, vmin: float, vmax: float) -> np.ndarray:
    if vmax <= vmin:
        vmax = vmin + 1
    return np.clip((data.astype(np.float64) - vmin) / (vmax - vmin), 0, 1)


def run(input_dir: str, out_dir: str) -> int:
    input_dir, out_dir = os.path.abspath(input_dir), os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    cfg = {}
    for name in ("figure.json", "case.json", "config.json"):
        path = os.path.join(input_dir, name)
        if os.path.isfile(path):
            try:
                data = common.read_json(path)
                if isinstance(data, dict):
                    cfg = data
                    break
            except ValueError:
                continue

    tiffs = sorted(
        os.path.join(input_dir, n) for n in os.listdir(input_dir)
        if n.lower().endswith((".tif", ".tiff"))
    )
    case = common.load_case_near(input_dir)
    samples_cfg = cfg.get("samples") or cfg.get("images")
    if not tiffs and isinstance(samples_cfg, list):
        tiffs = [os.path.join(input_dir, str(s.get("file", ""))) for s in samples_cfg if s.get("file")]
        tiffs = [p for p in tiffs if os.path.isfile(p)]
    if not tiffs:
        return common.fail(out_dir, case, "输入目录里没有 TIFF 图像")

    low_pct = float(cfg.get("display", {}).get("low", cfg.get("display_low", 0.5))) if isinstance(cfg.get("display"), dict) else float(cfg.get("display_low", 0.5))
    high_pct = float(cfg.get("display", {}).get("high", cfg.get("display_high", 99.5))) if isinstance(cfg.get("display"), dict) else float(cfg.get("display_high", 99.5))

    samples = []
    for path in tiffs:
        pages, ome = _read_tiff(path)
        meta = _parse_ome(ome)
        side = _sidecar_meta(path)
        for key in ("pixel_size_x", "pixel_size_y", "unit"):
            if side.get(key):
                meta[key] = side[key]
        if side.get("channels"):
            meta["channels"] = side["channels"]
        if len(pages) == 1 and pages[0].ndim == 3 and pages[0].shape[-1] in (3, 4):
            pages = [pages[0][:, :, c] for c in range(3)]
        name = None
        for item in (samples_cfg or []):
            if str(item.get("file", "")) and os.path.basename(path) == os.path.basename(str(item["file"])):
                name = item.get("name")
        samples.append({"name": name or os.path.splitext(os.path.basename(path))[0],
                        "file": os.path.basename(path), "pages": pages, "meta": meta, "side": side})

    channel_cfg = cfg.get("channels") or []
    n_channels = min(len(s["pages"]) for s in samples)
    if n_channels <= 0:
        return common.fail(out_dir, case, "TIFF 没有可读的图像页")
    channels = []
    for i in range(n_channels):
        item = channel_cfg[i] if i < len(channel_cfg) else {}
        if isinstance(item, str):
            item = {"name": item}
        meta_ch = samples[0]["meta"]["channels"][i] if i < len(samples[0]["meta"]["channels"]) else {}
        name = item.get("name") or meta_ch.get("name") or f"Channel {i + 1}"
        color_name = str(item.get("color") or "").lower()
        if color_name in CHANNEL_COLORS:
            color = CHANNEL_COLORS[color_name]
        elif meta_ch.get("color"):
            hex_color = str(meta_ch["color"]).lstrip("#")
            if len(hex_color) == 6:
                color = tuple(int(hex_color[j:j + 2], 16) / 255 for j in (0, 2, 4))
            else:
                color = CHANNEL_COLORS[DEFAULT_ORDER[i % len(DEFAULT_ORDER)]]
        else:
            color = CHANNEL_COLORS[DEFAULT_ORDER[i % len(DEFAULT_ORDER)]]
        channels.append({"name": str(name), "color": color, "index": i})

    # 同一通道在所有样品间共用显示范围
    ranges = []
    for i in range(n_channels):
        values = np.concatenate([s["pages"][i].ravel()[:: max(1, s["pages"][i].size // 20000)] for s in samples])
        values = values[np.isfinite(values)]
        if values.size == 0:
            ranges.append((0, 1))
            continue
        vmin, vmax = np.percentile(values, [low_pct, high_pct])
        ranges.append((float(vmin), float(vmax) if vmax > vmin else float(vmin) + 1))

    merge_mode = str(cfg.get("merge_mode", "max")).lower()
    rows = len(samples)
    cols = n_channels + (1 if cfg.get("show_merge", True) else 0)
    fig_w = float(cfg.get("figure_width", max(2.2 * cols, 6)))
    fig_h = float(cfg.get("figure_height", max(1.9 * rows + 0.6, 4)))
    fig, axes = plt.subplots(rows, cols, figsize=(fig_w, fig_h), squeeze=False)

    info = {"samples": [], "channels": [{"name": c["name"], "color": [round(v, 3) for v in c["color"]],
                                          "display_range": [ranges[c["index"]][0], ranges[c["index"]][1]]}
                                         for c in channels],
            "merge_mode": merge_mode, "display_percentiles": [low_pct, high_pct], "scale_bars": []}
    for r, sample in enumerate(samples):
        height, width = sample["pages"][0].shape[:2]
        merge_rgb = np.zeros((height, width, 3), dtype=np.float64)
        sample_info = {"name": sample["name"], "file": sample["file"], "channels": [],
                       "pixel_size": {"x": sample["meta"]["pixel_size_x"], "y": sample["meta"]["pixel_size_y"],
                                      "unit": sample["meta"]["unit"]}, "bit_depth": int(sample["pages"][0].dtype.itemsize * 8)}
        for c_index, channel in enumerate(channels):
            raw = sample["pages"][c_index]
            vmin, vmax = ranges[c_index]
            norm = _scale_raw(raw, vmin, vmax)
            rgb = _to_rgb(norm, channel["color"])
            if merge_mode == "additive":
                merge_rgb += rgb
            else:
                merge_rgb = np.maximum(merge_rgb, rgb)
            ax = axes[r][c_index]
            ax.imshow(rgb, interpolation="nearest")
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_aspect("equal")
            if r == 0:
                ax.set_title(channel["name"], fontsize=8)
            if c_index == 0:
                ax.set_ylabel(sample["name"], fontsize=8)
            sample_info["channels"].append({"name": channel["name"], "display_range": [vmin, vmax],
                                            "measured_min": float(np.min(raw)), "measured_max": float(np.max(raw))})
        if cols > n_channels:
            ax = axes[r][n_channels]
            ax.imshow(np.clip(merge_rgb, 0, 1), interpolation="nearest")
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_aspect("equal")
            if r == 0:
                ax.set_title("Merge", fontsize=8)

        # 比例尺：按物理像素尺寸算，长度取好读的 1/2/5×10^n
        px_x = sample["meta"]["pixel_size_x"]
        unit = sample["meta"]["unit"] or "µm"
        if px_x:
            want = cfg.get("scale_bar_um")
            if isinstance(want, list):
                want = want[0] if want else None
            target_um = float(want) if want else width * float(px_x) * 0.2
            bar_um = _nice_length(target_um)
            bar_px = bar_um / float(px_x)
            bar_px = min(bar_px, width * 0.4)
            x0 = width * 0.92 - bar_px
            y0 = height * 0.93
            thickness = max(3, int(height * 0.012))
            ax = axes[r][0]
            ax.add_patch(plt.Rectangle((x0, y0), bar_px, thickness, color="white", ec="black", lw=0.6, zorder=5))
            ax.text(x0 + bar_px / 2, y0 - height * 0.02, f"{bar_um:g} {unit}", color="white", ha="center",
                    va="bottom", fontsize=6.5, zorder=6)
            sample_info["scale_bar"] = {"length_um": bar_um, "length_px": round(bar_px, 2), "unit": unit}
            info["scale_bars"].append(sample_info["scale_bar"])
        info["samples"].append(sample_info)

    fig.tight_layout(pad=0.4)
    svg_path = os.path.join(out_dir, "figure.svg")
    pdf_path = os.path.join(out_dir, "figure.pdf")
    png_path = os.path.join(out_dir, "figure.png")
    fig.savefig(svg_path, format="svg")
    fig.savefig(pdf_path, format="pdf", dpi=300)
    fig.savefig(png_path, format="png", dpi=300)
    plt.close(fig)

    with open(os.path.join(out_dir, "figure_info.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2)
    common.write_result(out_dir, case, "ok", ["figure.svg", "figure.pdf", "figure.png", "figure_info.json"],
                        extra={"samples": len(samples), "channels": [c["name"] for c in channels],
                               "shared_display_ranges": True})
    common.mirror_outputs(out_dir)
    print(f"[make_figure] {len(samples)} samples x {len(channels)} channels", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python make_figure.py <输入目录> <输出目录>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2]))
