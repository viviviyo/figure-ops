"""生成 S05 自测夹具：一张两条曲线的 PNG + meta.json。"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

here = os.path.dirname(os.path.abspath(__file__))
x = np.linspace(0, 10, 60)
y1 = 2 + 0.8 * x
y2 = 9 - 0.5 * x
fig, ax = plt.subplots(figsize=(4, 3), dpi=200)
ax.plot(x, y1, color="#d62728", linewidth=1.6)
ax.plot(x, y2, color="#1f77b4", linewidth=1.6)
ax.set_xlim(0, 10)
ax.set_ylim(0, 10)
ax.set_xlabel("Time (s)")
ax.set_ylabel("Signal (a.u.)")
fig.tight_layout()
fig.savefig(os.path.join(here, "chart.png"), dpi=200)
plt.close(fig)

meta = {
    "x": {"label": "Time (s)", "min": 0, "max": 10, "scale": "linear"},
    "y": {"label": "Signal (a.u.)", "min": 0, "max": 10, "scale": "linear"},
    "series": [
        {"name": "A", "color": "#d62728", "type": "line"},
        {"name": "B", "color": "#1f77b4", "type": "line"},
    ],
}
with open(os.path.join(here, "meta.json"), "w", encoding="utf-8") as fh:
    json.dump(meta, fh, ensure_ascii=False, indent=2)
print("fixture ready")
