"""G01 系列图的素材与风格统一。

用法：
    python series_unify.py <case.json> <输出目录>

case.json 关键字段：
    figures: ["fig1.svg", "fig2.png", ...]
    palette: ["#4C72B0", "#DD8452", ...]
    font_family: "Arial"
    line_width: 1.2
    output_suffix: "_unified"

SVG 直接改 fill/stroke/font-family/stroke-width；PNG 把非灰像素映射到调色板最近色。
产出：unified_* 图稿 + style_config.json（可继续复用）。
"""
from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
COLOR_RE = re.compile(r"#[0-9a-fA-F]{3,6}\b")


def _hex(value: str) -> str:
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    return "#" + text.lower()


def _is_neutral(color: str) -> bool:
    color = _hex(color) if color.startswith("#") else color
    if not color.startswith("#"):
        return color.lower() in ("none", "white", "black")
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return max(r, g, b) - min(r, g, b) < 18


def _unify_svg(path: str, palette: list[str], font: str | None, line_width: float | None, out_path: str):
    tree = ET.parse(path)
    root = tree.getroot()
    counts: dict[str, int] = {}
    for el in root.iter():
        for attr in ("fill", "stroke"):
            value = el.get(attr)
            if value and value.startswith("#") and not _is_neutral(value):
                key = _hex(value)
                counts[key] = counts.get(key, 0) + 1
    seen = [c for c, _ in sorted(counts.items(), key=lambda kv: -kv[1])]
    mapping = {color: palette[i % len(palette)] for i, color in enumerate(seen)}
    for el in root.iter():
        for attr in ("fill", "stroke"):
            value = el.get(attr)
            if value and value.startswith("#") and _hex(value) in mapping:
                el.set(attr, mapping[_hex(value)])
        style = el.get("style")
        if style:
            def repl(match):
                key, val = match.group(1), match.group(2)
                if key in ("fill", "stroke") and val.startswith("#") and _hex(val) in mapping:
                    return f"{key}:{mapping[_hex(val)]}"
                if key == "font-family" and font:
                    return f"font-family:{font}"
                if key == "stroke-width" and line_width:
                    return f"stroke-width:{line_width}"
                return match.group(0)
            el.set("style", re.sub(r"(fill|stroke|font-family|stroke-width)\s*:\s*([^;]+)", repl, style))
        if font and el.tag.split("}")[-1] == "text":
            el.set("font-family", font)
        if line_width and el.tag.split("}")[-1] in ("path", "line", "polyline", "polygon"):
            el.set("stroke-width", str(line_width))
    tree.write(out_path, encoding="utf-8", xml_declaration=True)
    return mapping, seen


def _unify_png(path: str, palette: list[str], out_path: str):
    with Image.open(path) as img:
        arr = np.asarray(img.convert("RGB")).astype(np.int16)
    palette_rgb = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in palette])
    flat = arr.reshape(-1, 3)
    mx, mn = flat.max(axis=1), flat.min(axis=1)
    colored = (mx - mn) >= 20
    distances = ((flat[colored][:, None, :] - palette_rgb[None, :, :]) ** 2).sum(axis=2)
    flat[colored] = palette_rgb[distances.argmin(axis=1)]
    Image.fromarray(flat.reshape(arr.shape).astype(np.uint8)).save(out_path)
    return {"png_pixels_recolored": int(colored.sum())}


def run(case_path: str, out_dir: str) -> int:
    case_path, out_dir = os.path.abspath(case_path), os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    case = common.read_json(case_path)
    if not isinstance(case, dict):
        case = {}
    base_dir = os.path.dirname(case_path)
    figures = case.get("figures") or case.get("images") or []
    palette = [_hex(c) for c in (case.get("palette") or ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3"])]
    font = case.get("font_family") or case.get("font")
    line_width = case.get("line_width")
    suffix = case.get("output_suffix", "_unified")
    if not figures:
        return common.fail(out_dir, case, "case.json 里没有 figures 列表")

    outputs, style = [], {"palette": palette, "font_family": font, "line_width": line_width, "figures": {}}
    for rel in figures:
        path = rel if os.path.isabs(rel) else os.path.join(base_dir, rel)
        if not os.path.isfile(path):
            style["figures"][rel] = {"status": "missing"}
            continue
        stem, ext = os.path.splitext(os.path.basename(path))
        out_name = f"{stem}{suffix}{ext}"
        out_path = os.path.join(out_dir, out_name)
        if ext.lower() == ".svg":
            mapping, seen = _unify_svg(path, palette, font, line_width, out_path)
            style["figures"][rel] = {"status": "unified", "color_mapping": mapping, "source_colors": seen}
        elif ext.lower() in (".png", ".jpg", ".jpeg"):
            info = _unify_png(path, palette, out_path)
            style["figures"][rel] = {"status": "unified", **info}
        else:
            continue
        outputs.append(out_name)

    with open(os.path.join(out_dir, "style_config.json"), "w", encoding="utf-8") as fh:
        json.dump(style, fh, ensure_ascii=False, indent=2)
    common.write_result(out_dir, case, "ok" if outputs else "failed", outputs + ["style_config.json"],
                        uncertainty=[] if outputs else ["没有可统一处理的图稿"])
    common.mirror_outputs(out_dir)
    print(f"[series_unify] {len(outputs)} figures unified", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("用法: python series_unify.py <case.json> <输出目录>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2]))
