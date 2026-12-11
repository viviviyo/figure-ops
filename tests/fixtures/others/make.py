"""G01-G04 自测夹具生成。"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image, ImageDraw

here = os.path.dirname(os.path.abspath(__file__))

# G04 文字修正用图
img = Image.new("RGB", (420, 180), "white")
draw = ImageDraw.Draw(img)
draw.rectangle([20, 40, 220, 100], outline="black", width=2)
draw.text((40, 60), "Apoptosis", fill="black")
img.save(os.path.join(here, "labels.png"))
with open(os.path.join(here, "textfix_case.json"), "w", encoding="utf-8") as fh:
    json.dump({"image": "labels.png",
               "labels": [{"old": "Apoptosis", "new": "细胞凋亡\nApoptosis", "bbox": [25, 45, 190, 50],
                           "language": "bilingual", "font_size": 16}]}, fh, ensure_ascii=False, indent=2)

# G03 局部修改用图
img2 = Image.new("RGB", (300, 200), "white")
draw2 = ImageDraw.Draw(img2)
draw2.ellipse([60, 60, 140, 140], fill="#d62728")
draw2.rectangle([180, 70, 260, 130], fill="#1f77b4")
img2.save(os.path.join(here, "edit_base.png"))
with open(os.path.join(here, "localedit_case.json"), "w", encoding="utf-8") as fh:
    json.dump({"base_image": "edit_base.png",
               "edits": [{"bbox": [50, 50, 100, 100], "action": "recolor",
                          "target_color": "#d62728", "new_color": "#2ca02c"}],
               "protect": [[175, 65, 90, 70]]}, fh, ensure_ascii=False, indent=2)

# G01 系列图风格统一用两个 SVG
for idx, color in enumerate(("#d62728", "#1f77b4")):
    fig, ax = plt.subplots(figsize=(2.4, 2))
    ax.plot([0, 1, 2], [idx + 1, idx + 2, idx + 1.5], color=color, linewidth=2.2)
    ax.set_title(f"Figure {idx + 1}")
    fig.tight_layout()
    fig.savefig(os.path.join(here, f"series{idx + 1}.svg"), format="svg")
    plt.close(fig)
with open(os.path.join(here, "series_case.json"), "w", encoding="utf-8") as fh:
    json.dump({"figures": ["series1.svg", "series2.svg"],
               "palette": ["#4C72B0", "#DD8452", "#55A868"],
               "font_family": "DejaVu Sans", "line_width": 1.2}, fh, ensure_ascii=False, indent=2)

# G02 关系图重排
with open(os.path.join(here, "arrow_case.json"), "w", encoding="utf-8") as fh:
    json.dump({"nodes": [{"id": "A", "label": "Input"}, {"id": "B", "label": "Process"},
                         {"id": "C", "label": "Validate"}, {"id": "D", "label": "Output"}],
               "edges": [{"from": "A", "to": "B", "label": "feeds"},
                         {"from": "B", "to": "C", "label": "then"},
                         {"from": "C", "to": "D", "label": "passes"},
                         {"from": "A", "to": "C", "label": "check"}],
               "layout": "horizontal"}, fh, ensure_ascii=False, indent=2)
print("fixtures ready")
