"""G04 文字修正与中英双语排版。

用法：
    python textfix.py <case.json> <输出目录>
    python textfix.py <图片> <case.json> <输出目录>

case.json 关键字段：
    image / base_image: 原图路径（PNG/JPG/SVG）
    labels: [{old, new, bbox:[x,y,w,h], language, font_size, align}]
    output_name: 默认 edited.<ext>

只改 labels 指定的文字，图形与关系不动；每条替换都写进 label_check.json。
"""
from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/simsun.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _font(size: int):
    for path in FONT_CANDIDATES:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap(draw, text: str, font, max_width: int):
    lines = []
    for paragraph in str(text).split("\n"):
        current = ""
        for char in paragraph:
            trial = current + char
            if draw.textlength(trial, font=font) <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = char
        if current:
            lines.append(current)
    return lines or [""]


def _draw_label_png(image: Image.Image, label: dict) -> dict:
    draw = ImageDraw.Draw(image)
    bbox = label.get("bbox") or [0, 0, image.width, 40]
    x, y, w, h = (int(v) for v in bbox)
    # 用四边中位色擦掉旧字，避免留下残影
    patch = np.asarray(image.crop((max(0, x - 2), max(0, y - 2), min(image.width, x + w + 2), min(image.height, y + h + 2))))
    border = np.concatenate([patch[0], patch[-1], patch[:, 0], patch[:, -1]])
    fill = tuple(int(v) for v in np.median(border.reshape(-1, patch.shape[-1]), axis=0)[:3])
    draw.rectangle([x, y, x + w, y + h], fill=fill)
    size = int(label.get("font_size") or max(10, h * 0.7))
    text = str(label.get("new", ""))
    for _ in range(12):
        font = _font(size)
        lines = _wrap(draw, text, font, max(1, w))
        line_h = size * 1.25
        if len(lines) * line_h <= h * 1.05 or size <= 8:
            break
        size -= 1
    total_h = len(lines) * line_h
    draw_y = y + max(0, (h - total_h) / 2)
    for line in lines:
        draw.text((x, draw_y), line, fill=label.get("color", "#000000"), font=font)
        draw_y += line_h
    return {"old": label.get("old"), "new": text, "language": label.get("language"),
            "bbox": [x, y, w, h], "font_size": size, "lines": lines, "status": "fixed"}


def _text_nodes(root):
    for el in root.iter():
        if el.tag.split("}")[-1] == "text":
            content = "".join(el.itertext()).strip()
            if content:
                yield el, content


def _fix_svg(svg_path: str, labels: list[dict], out_path: str):
    tree = ET.parse(svg_path)
    root = tree.getroot()
    checks = []
    for label in labels:
        old = str(label.get("old", "")).strip()
        new = str(label.get("new", "")).strip()
        matched = None
        for el, content in _text_nodes(root):
            if content == old:
                matched = el
                break
        if matched is None:
            # 退而求其次：找与 old 最相似的文本
            best = None
            for el, content in _text_nodes(root):
                score = len(set(content) & set(old)) / max(1, len(set(old) | set(content)))
                if score > 0.6 and (best is None or score > best[0]):
                    best = (score, el, content)
            if best:
                matched = best[1]
                old = best[2]
        if matched is None:
            checks.append({"old": label.get("old"), "new": new, "status": "not_found"})
            continue
        lines = new.split("\n") if "\n" in new else [new]
        for child in list(matched):
            matched.remove(child)
        matched.text = lines[0]
        for line in lines[1:]:
            tspan = ET.SubElement(matched, f"{{{SVG_NS}}}tspan")
            tspan.set("x", matched.get("x", "0"))
            tspan.set("dy", "1.2em")
            tspan.text = line
        if label.get("font_size"):
            matched.set("font-size", str(label["font_size"]))
        if label.get("color"):
            matched.set("fill", str(label["color"]))
        checks.append({"old": old, "new": new, "language": label.get("language"),
                       "lines": lines, "status": "fixed"})
    tree.write(out_path, encoding="utf-8", xml_declaration=True)
    return checks


def run(image_path: str, case_path: str, out_dir: str) -> int:
    case_path, out_dir = os.path.abspath(case_path), os.path.abspath(out_dir)
    if not os.path.isabs(image_path):
        image_path = os.path.join(os.path.dirname(case_path), image_path)
    image_path = os.path.abspath(image_path)
    os.makedirs(out_dir, exist_ok=True)
    case = common.read_json(case_path)
    if not isinstance(case, dict):
        case = {}
    labels = case.get("labels") or case.get("texts") or []
    if not labels:
        return common.fail(out_dir, case, "case.json 里没有 labels 列表")
    ext = os.path.splitext(image_path)[1].lower()
    if ext == ".svg":
        out_name = case.get("output_name") or "edited.svg"
        out_path = os.path.join(out_dir, out_name)
        checks = _fix_svg(image_path, labels, out_path)
    else:
        out_name = case.get("output_name") or "edited.png"
        out_path = os.path.join(out_dir, out_name)
        with Image.open(image_path) as img:
            image = img.convert("RGB")
            checks = [_draw_label_png(image, label) for label in labels]
            image.save(out_path)
    with open(os.path.join(out_dir, "label_check.json"), "w", encoding="utf-8") as fh:
        json.dump(checks, fh, ensure_ascii=False, indent=2)
    ok = all(c["status"] == "fixed" for c in checks)
    common.write_result(out_dir, case, "ok" if ok else "partial", [out_name, "label_check.json"],
                        uncertainty=[str(c) for c in checks if c["status"] != "fixed"])
    common.mirror_outputs(out_dir)
    print(f"[textfix] {sum(1 for c in checks if c['status'] == 'fixed')}/{len(checks)} labels fixed", flush=True)
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 3:
        sys.exit(run(args[0], args[1], args[2]))
    if len(args) == 2:
        case = common.read_json(args[0])
        image = case.get("image") or case.get("base_image")
        if not image:
            print("case.json 缺少 image 字段", file=sys.stderr)
            sys.exit(2)
        sys.exit(run(image, args[0], args[1]))
    print("用法: python textfix.py <case.json> <输出目录> 或 <图片> <case.json> <输出目录>", file=sys.stderr)
    sys.exit(2)
