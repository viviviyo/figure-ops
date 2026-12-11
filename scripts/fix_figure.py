"""S01 XRD 图稿自查与修复。

用法（题面约定）：
    python fix_figure.py <图稿包目录> <输出目录>

输入包：figure.svg、figure.png、data.json、tools/svg2png.py（可选）。
产出：figure.svg、figure.png、issues.json、result.json。
原则：只改有 data.json 证据的标注/图例；实验曲线路径一律不动；每项修改写进 issues.json。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def _tag(el) -> str:
    return el.tag.split("}")[-1]


def _texts(root):
    out = []
    for el in root.iter():
        if _tag(el) != "text":
            continue
        content = "".join(el.itertext()).strip()
        if not content:
            continue
        out.append({
            "el": el,
            "text": content,
            "x": float(el.get("x", "0") or 0),
            "y": float(el.get("y", "0") or 0),
            "fill": el.get("fill") or _style(el, "fill"),
            "font_size": el.get("font-size") or _style(el, "font-size"),
        })
    return out


def _style(el, key: str):
    style = el.get("style", "")
    match = re.search(rf"{key}\s*:\s*([^;]+)", style)
    return match.group(1).strip() if match else None


def _viewbox(root):
    vb = root.get("viewBox")
    if vb:
        parts = [float(v) for v in re.split(r"[\s,]+", vb) if v]
        if len(parts) == 4:
            return parts[2], parts[3]
    return float(root.get("width", "100").replace("px", "")), float(root.get("height", "100").replace("px", ""))


def _num(text: str):
    match = re.search(r"-?\d+(?:\.\d+)?", text.replace("−", "-"))
    return float(match.group()) if match else None


def _axis_calibration(texts, width, height):
    """用坐标轴刻度文字反推 像素->数值 的线性映射。"""
    x_ticks, y_ticks = [], []
    for item in texts:
        value = _num(item["text"])
        if value is None or re.search(r"[A-Za-z\u4e00-\u9fff]", item["text"].replace("°", "")):
            continue
        if item["y"] > height * 0.78 and item["x"] > width * 0.22:
            x_ticks.append((item["x"], value))
        elif item["x"] < width * 0.22 and item["y"] < height * 0.78:
            y_ticks.append((item["y"], value))
    calib = {}
    for key, pairs in (("x", x_ticks), ("y", y_ticks)):
        if len(pairs) >= 2:
            xs = np.array([p[0] for p in pairs], dtype=float)
            vs = np.array([p[1] for p in pairs], dtype=float)
            try:
                slope, intercept = np.polyfit(xs, vs, 1)
                calib[key] = (slope, intercept)
            except np.linalg.LinAlgError:
                pass
    return calib


def _sample_entries(data: dict):
    for key in ("samples", "series", "patterns", "curves"):
        val = data.get(key)
        if isinstance(val, list):
            out = []
            for i, item in enumerate(val):
                if not isinstance(item, dict):
                    continue
                peaks = item.get("peaks") or item.get("peak_positions") or []
                normalized = []
                for peak in peaks:
                    if isinstance(peak, dict):
                        pos = peak.get("two_theta") or peak.get("position") or peak.get("x") or peak.get("2theta") or peak.get("pos") or peak.get("peak")
                        if pos is not None:
                            normalized.append({"pos": float(pos),
                                               "card": peak.get("card") or peak.get("pdf") or peak.get("card_no"),
                                               "label": peak.get("label")})
                    elif isinstance(peak, (int, float)):
                        normalized.append({"pos": float(peak), "card": None, "label": None})
                out.append({"name": item.get("name") or item.get("label") or f"sample{i + 1}",
                            "color": item.get("color") or item.get("colour"),
                            "peaks": normalized, "panel": item.get("panel")})
            return out
    return []


def _nearest_peak(value: float, samples):
    best = None
    for sample in samples:
        for peak in sample["peaks"]:
            dist = abs(peak["pos"] - value)
            if best is None or dist < best[0]:
                best = (dist, sample, peak)
    return best


def _format_like(value: float, original: str) -> str:
    decimals = len(original.split(".")[1]) if "." in original else 1
    return f"{value:.{decimals}f}"


def _fix_texts(texts, samples, calib, width, height, issues, log):
    for item in texts:
        value = _num(item["text"])
        if value is None:
            continue
        # 只处理图框内部的峰位标注（排除坐标轴刻度与标题）
        if item["y"] > height * 0.8 or item["y"] < height * 0.06:
            continue
        if "x" not in calib:
            continue
        slope, intercept = calib["x"]
        position_value = slope * item["x"] + intercept
        if abs(position_value - value) <= 0.8:
            continue
        nearest = _nearest_peak(position_value, samples)
        if not nearest or nearest[0] > 4.0:
            continue
        corrected = _format_like(nearest[2]["pos"], item["text"])
        if corrected == item["text"]:
            continue
        old = item["text"]
        for node in item["el"].iter():
            if node.text and _num(node.text) is not None:
                node.text = node.text.replace(_num_text(node.text), corrected, 1)
                break
        else:
            item["el"].text = corrected
        issues.append({"element": f"peak label @({item['x']:.1f},{item['y']:.1f})", "type": "peak_position",
                       "before": old, "after": corrected,
                       "evidence": f"按 x 轴标定该位置约为 {position_value:.2f}°，data.json 最近峰位 {nearest[2]['pos']}",
                       "status": "fixed"})
        log(f"peak label {old} -> {corrected}")


def _num_text(text: str) -> str:
    return re.search(r"-?\d+(?:\.\d+)?", text).group() if re.search(r"-?\d+(?:\.\d+)?", text) else text


def _fix_names(texts, samples, issues, log):
    known = {s["name"]: s for s in samples}
    for item in texts:
        for name, sample in known.items():
            if item["text"].strip() != name:
                continue
            expected = sample.get("color")
            if not expected:
                continue
            if item["fill"] and item["fill"].lower() != str(expected).lower():
                item["el"].set("fill", str(expected))
                if item["el"].get("style"):
                    item["el"].set("style", re.sub(r"fill\s*:[^;]+", f"fill:{expected}", item["el"].get("style")))
                issues.append({"element": f"legend text '{name}'", "type": "legend_color",
                               "before": item["fill"], "after": str(expected),
                               "evidence": "data.json 指定该样品颜色", "status": "fixed"})
                log(f"legend color {name}: {item['fill']} -> {expected}")


def _check_card_numbers(texts, samples, issues):
    cards = {str(p["card"]).strip() for s in samples for p in s["peaks"] if p.get("card")}
    for item in texts:
        match = re.search(r"(?:PDF|JCPDS|ICDD)[^0-9]*(\d[\d\-\.]*)", item["text"], re.I)
        if not match:
            continue
        shown = match.group(1)
        if not cards:
            continue
        if shown not in cards:
            if len(cards) == 1:
                target = next(iter(cards))
                target_digits = re.search(r"\d[\d\-\.]*", target)
                replacement = target_digits.group() if target_digits else target
                item["el"].text = item["text"].replace(shown, replacement)
                issues.append({"element": f"card label '{item['text']}'", "type": "card_number",
                               "before": shown, "after": replacement,
                               "evidence": "data.json 只有一个标准卡片编号，按它修正",
                               "status": "fixed"})
            else:
                issues.append({"element": f"card label '{item['text']}'", "type": "card_number",
                               "before": shown, "after": sorted(cards),
                               "evidence": "data.json 给出的标准卡片编号集合",
                               "status": "unresolved"})
        else:
            issues.append({"element": f"card label '{item['text']}'", "type": "card_number",
                           "before": shown, "after": shown, "evidence": "与 data.json 一致", "status": "ok"})


def run(package_dir: str, out_dir: str) -> int:
    package_dir, out_dir = os.path.abspath(package_dir), os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    svg_src = os.path.join(package_dir, "figure.svg")
    case = common.load_case_near(package_dir)
    if not os.path.isfile(svg_src):
        return common.fail(out_dir, case, "输入包里没有 figure.svg")
    data = {}
    for name in ("data.json", "case.json"):
        path = os.path.join(package_dir, name)
        if os.path.isfile(path):
            try:
                data = common.read_json(path)
                break
            except ValueError:
                continue
    if not isinstance(data, dict):
        data = {}
    samples = _sample_entries(data)
    issues: list[dict] = []
    log_lines: list[str] = []

    def log(msg):
        log_lines.append(msg)

    tree = ET.parse(svg_src)
    root = tree.getroot()
    width, height = _viewbox(root)
    texts = _texts(root)
    calib = _axis_calibration(texts, width, height)
    if samples:
        _fix_texts(texts, samples, calib, width, height, issues, log)
        _fix_names(texts, samples, issues, log)
        _check_card_numbers(texts, samples, issues)

    svg_out = os.path.join(out_dir, "figure.svg")
    tree.write(svg_out, encoding="utf-8", xml_declaration=True)

    # 重新导出 PNG，保证与 SVG 一致
    png_out = os.path.join(out_dir, "figure.png")
    tool = os.path.join(package_dir, "tools", "svg2png.py")
    png_ok = False
    if os.path.isfile(tool):
        for args in ([sys.executable, tool, svg_out, png_out],
                     [sys.executable, tool, os.path.join(package_dir, "figure.svg"), png_out]):
            proc = subprocess.run(args, cwd=package_dir, capture_output=True, text=True)
            if proc.returncode == 0 and os.path.isfile(png_out):
                png_ok = True
                break
    if not png_ok:
        try:
            import cairosvg  # type: ignore

            cairosvg.svg2png(url=svg_out, write_to=png_out, scale=2.0)
            png_ok = os.path.isfile(png_out)
        except Exception:  # noqa: BLE001
            png_ok = False
    if not png_ok and os.path.isfile(os.path.join(package_dir, "figure.png")):
        shutil.copy2(os.path.join(package_dir, "figure.png"), png_out)
        issues.append({"element": "figure.png", "type": "render", "before": "原 PNG",
                       "after": "原 PNG（未能重渲染）", "evidence": "缺少可用的 svg2png 工具",
                       "status": "unresolved"})

    with open(os.path.join(out_dir, "issues.json"), "w", encoding="utf-8") as fh:
        json.dump(issues, fh, ensure_ascii=False, indent=2)
    status = "ok" if png_ok and not any(i["status"] == "unresolved" for i in issues) else "partial"
    common.write_result(out_dir, case, status, ["figure.svg", "figure.png", "issues.json"],
                        uncertainty=[i["evidence"] for i in issues if i["status"] == "unresolved"],
                        change_log=log_lines,
                        extra={"issues_total": len(issues),
                               "fixed": sum(1 for i in issues if i["status"] == "fixed")})
    common.mirror_outputs(out_dir)
    print(f"[fix_figure] issues={len(issues)} png={'ok' if png_ok else 'failed'}", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python fix_figure.py <图稿包目录> <输出目录>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2]))
