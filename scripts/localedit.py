"""G03 局部修改与连续版本保护。

用法：
    python localedit.py <case.json> <输出目录>

case.json 关键字段：
    base_image: 底图路径（必须显式指定版本）
    edits: [{bbox:[x,y,w,h], action:"recolor|fill|remove", target_color:"#rrggbb", new_color:"#rrggbb"}]
    protect: [[x,y,w,h], ...]  # 受保护区域，最后从底图原样恢复
    output_name: 默认 edited.png

只改 bbox 内命中目标颜色的像素；保护区域一律回滚；每轮修改写进 change_log.json。
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


def _rgb(value, default=(0, 0, 0)):
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return tuple(int(v) for v in value[:3])
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) == 3:
            text = "".join(ch * 2 for ch in text)
        if len(text) == 6:
            try:
                return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
            except ValueError:
                return default
    return default


def run(case_path: str, out_dir: str) -> int:
    case_path, out_dir = os.path.abspath(case_path), os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    case = common.read_json(case_path)
    if not isinstance(case, dict):
        case = {}
    base = case.get("base_image") or case.get("image")
    if base and not os.path.isabs(base):
        base = os.path.join(os.path.dirname(case_path), base)
    if not base or not os.path.isfile(base):
        return common.fail(out_dir, case, f"底图不存在或未指定：{base}")
    if os.path.splitext(base)[1].lower() == ".svg":
        return common.fail(out_dir, case, "本题要求真实图片局部修改；SVG 请改用 textfix.py 的文本模式")
    edits = case.get("edits") or case.get("changes") or []
    if not edits:
        return common.fail(out_dir, case, "case.json 里没有 edits")

    with Image.open(base) as img:
        original = img.convert("RGB")
    edited = original.copy()
    arr = np.asarray(edited).astype(np.int16)
    original_arr = np.asarray(original).astype(np.int16)
    log = []
    for index, edit in enumerate(edits):
        bbox = edit.get("bbox") or edit.get("region")
        if not bbox or len(bbox) != 4:
            log.append({"edit": index, "status": "skipped", "reason": "缺 bbox"})
            continue
        x, y, w, h = (int(v) for v in bbox)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(arr.shape[1], x + w), min(arr.shape[0], y + h)
        region = arr[y0:y1, x0:x1]
        action = str(edit.get("action", "recolor")).lower()
        target = _rgb(edit.get("target_color"), default=(-1, -1, -1))
        if target == (-1, -1, -1):
            mask = np.ones(region.shape[:2], dtype=bool)
        else:
            dist = np.abs(region - np.array(target)).sum(axis=2)
            mask = dist < int(edit.get("tolerance", 90))
        if action == "remove":
            patch = original_arr[max(0, y0 - 2):y1 + 2, max(0, x0 - 2):x1 + 2]
            border = np.concatenate([patch[0], patch[-1], patch[:, 0], patch[:, -1]])
            fill = np.median(border, axis=0)
            region[mask] = fill
        else:
            color = np.array(_rgb(edit.get("new_color"), default=(255, 255, 255)))
            region[mask] = color
        arr[y0:y1, x0:x1] = region
        log.append({"edit": index, "action": action, "bbox": [x0, y0, x1 - x0, y1 - y0],
                    "target_color": edit.get("target_color"), "new_color": edit.get("new_color"),
                    "pixels_changed": int(mask.sum()), "status": "applied"})

    # 保护区域回滚：无论前面怎么改，这些区域必须与底图逐像素一致
    for index, box in enumerate(case.get("protect") or case.get("protected") or []):
        if not box or len(box) != 4:
            continue
        x, y, w, h = (int(v) for v in box)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(arr.shape[1], x + w), min(arr.shape[0], y + h)
        arr[y0:y1, x0:x1] = original_arr[y0:y1, x0:x1]
        log.append({"protect": index, "bbox": [x0, y0, x1 - x0, y1 - y0], "status": "restored"})

    result_img = Image.fromarray(arr.astype(np.uint8))
    out_name = case.get("output_name") or "edited.png"
    result_img.save(os.path.join(out_dir, out_name))
    side = Image.new("RGB", (original.width * 2 + 10, original.height), "white")
    side.paste(original, (0, 0))
    side.paste(result_img, (original.width + 10, 0))
    side.save(os.path.join(out_dir, "before_after.png"))
    with open(os.path.join(out_dir, "change_log.json"), "w", encoding="utf-8") as fh:
        import json

        json.dump({"base_image": os.path.basename(base), "edits": log}, fh, ensure_ascii=False, indent=2)

    applied = sum(1 for item in log if item.get("status") == "applied")
    common.write_result(out_dir, case, "ok", [out_name, "before_after.png", "change_log.json"],
                        extra={"edits_applied": applied, "base_version": case.get("version")})
    common.mirror_outputs(out_dir)
    print(f"[localedit] {applied}/{len(edits)} edits applied", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("用法: python localedit.py <case.json> <输出目录>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2]))
