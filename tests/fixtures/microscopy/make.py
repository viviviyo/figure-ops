"""生成 S03 自测夹具：两个样品、各两通道的 16 位多页 TIFF。"""
import json
import os

import numpy as np
import tifffile

here = os.path.dirname(os.path.abspath(__file__))
rng = np.random.default_rng(3)
h, w = 96, 128
for idx, scale in enumerate((1.0, 1.4)):
    dapi = (rng.normal(9000 * scale, 800, (h, w))).clip(0, 65535).astype(np.uint16)
    gfp = (rng.normal(5000 * scale, 600, (h, w))).clip(0, 65535).astype(np.uint16)
    tifffile.imwrite(os.path.join(here, f"sample{idx + 1}.tif"), np.stack([dapi, gfp]))
    meta = {"pixel_size_x": 0.1, "pixel_size_y": 0.1, "unit": "µm",
            "channels": [{"name": "DAPI", "color": "blue"}, {"name": "GFP", "color": "green"}]}
    with open(os.path.join(here, f"sample{idx + 1}.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False)
with open(os.path.join(here, "figure.json"), "w", encoding="utf-8") as fh:
    json.dump({"samples": [{"name": "Control", "file": "sample1.tif"},
                           {"name": "Treatment", "file": "sample2.tif"}],
               "channels": [{"name": "DAPI", "color": "blue"}, {"name": "GFP", "color": "green"}],
               "scale_bar_um": 5, "merge_mode": "max"}, fh, ensure_ascii=False, indent=2)
print("fixture ready")
