---
name: figure-ops
description: 科研图稿全链路工具箱——规范导出与预检（TIFF/PDF/EPS）、曲线图数据恢复与可编辑重绘、生物样本计数与误差线、荧光显微组图与比例尺、电池充放电循环图、XRD 图稿自查修复、文字修正与中英双语排版、局部修改与版本保护、系列图风格统一、关系图箭头校正与重排。当用户要「按规范导出科研图」「从图片恢复曲线数据」「做带误差线的统计图」「拼显微组图」「画电池循环图」「修 XRD 标注」「改图上文字」「只改局部」「统一系列图风格」「修关系图箭头」时使用。
version: 1.0.0
license: MIT
---

# figure-ops：科研图稿的十类操作

一张图能不能交，不看它好不好看，看三件事：**每个数能不能回到源数据、每项格式要求有没有实测、改过的地方有没有记录**。
本 Skill 把十类科研图任务拆成十个确定性入口；每个入口都遵循同一条底线：**读真实文件、写真实产物、如实报告失败**。

## 一、平台运行契约（先读这一节）

不要猜目录。进入环境后先探测，脚本会把实际路径打印出来，照它打印的走：

1. **Skill 自身**：`/skills/weekly-skill`（也可能挂在 `/app/submission`、`/app/skill`，用 `find` 找 `SKILL.md`）。
2. **输入**：按 `/input` → `/app/input` → `/app/work` → `/app/data` → `/workspace/input` → `/workspace` → `/mnt/data` → `/data` → 当前目录 依次探测；
   常见输入是 `/input/case.json` 与 `/input/task.md`。
3. **输出**：按 `/app/output` → `/app/outputs` → `/workspace/outputs` 选第一个可写的；其余存在的候选根由脚本自动镜像。
4. **结果元数据**：`/app/output/result.json`，必须含 `case_id` 与 `output_contract` 的全部字段。

硬规则：

- 读不到输入材料就写 `status: failed`，**不画空图、不编数据**。
- 所有 measured 值必须来自对真实文件的读取；没做的检查不写「已验证」。
- 运行产物（PNG/PDF/TIFF 等）可以留在输出目录；**提交包本身只放文本**。
- 执行预算 900 秒；先跑确定性脚本，脚本失败再退回人工分步，不要死磕。

## 二、任务路由：先看输入，再选入口

| 输入信号 | 任务 | 入口脚本 | 必交产物 |
| --- | --- | --- | --- |
| 要求 JSON + 提供 `make_figure()` 的 .py 脚本 | S06 规范导出与文件检查 | `scripts/export_artwork.py <要求.json> <作图脚本.py> <输出目录>` | 目标图文件、`preflight.json`、`result.json` |
| PNG/JPG 曲线图 + `meta.json` | S05 曲线数据恢复与重绘 | `scripts/digitize.py <图片> <meta.json> <输出目录>` | `data.csv`、`figure.svg`、`result.json` |
| `raw.csv` + `design.json`（组别/个体/技术重复/配对/误差线） | S04 样本计数与误差线 | `scripts/make_plot.py <raw.csv> <design.json> <输出目录>` | `figure.svg`、`figure.png`(600dpi)、`caption.txt`、`result.json` |
| 多页 16 位 TIFF + `figure.json`/OME 元数据 | S03 荧光显微组图 | `scripts/make_figure.py <输入目录> <输出目录>` | `figure.svg`、`figure.pdf`、`figure.png`、`figure_info.json`、`result.json` |
| 电池测试 CSV + 配置 JSON（活性质量/循环/保持率口径） | S02 充放电与循环图 | `scripts/plot_cycles.py <数据.csv> <要求.json> <输出目录>` | `figure.svg`、`result.json` |
| XRD 图稿包（figure.svg/png + data.json + tools/svg2png.py） | S01 XRD 自查与修复 | `scripts/fix_figure.py <图稿包目录> <输出目录>` | `figure.svg`、`figure.png`、`issues.json`、`result.json` |
| 原图 + 标签替换表（含 bbox/语言） | G04 文字修正与双语排版 | `scripts/textfix.py <case.json> <输出目录>` | 修正后图片、`label_check.json`、`result.json` |
| 底图 + 局部修改说明 + 保护区域 | G03 局部修改与版本保护 | `scripts/localedit.py <case.json> <输出目录>` | 修改后图片、`before_after.png`、`change_log.json`、`result.json` |
| 一组图稿 + 调色板/字体/线宽 | G01 系列图风格统一 | `scripts/series_unify.py <case.json> <输出目录>` | `unified_*`、`style_config.json`、`result.json` |
| 原图 + 节点/关系清单 + 目标版面 | G02 关系图箭头校正与重排 | `scripts/arrowfix.py <case.json> <输出目录>` | `figure.svg`、`figure.png`、`change_notes.json`、`result.json` |

`case.json` 里若有 `workorder` / `task_type`，优先按它选；没有就按输入文件形态选。

## 三、各入口的关键规则

### S06 规范导出与预检（`export_artwork.py`）

1. 读要求 JSON，兼容字段别名：`file_name/filename`、`format`、`width_mm/height_mm`、`dpi/resolution`、`color_mode/colorspace`、`compression`、`font_family`、`line_width`、`transparency`、`max_file_size_kb`。
2. 导入作图脚本并调用 `make_figure()`；按要求的物理尺寸 `set_size_inches`，设置 `pdf.fonttype=42`、`ps.fonttype=42`、`svg.fonttype=none`。
3. 导出：TIFF 经 PNG 缓冲转 PIL（支持 RGB/CMYK/灰度、LZW/ZIP/JPEG/无压缩）；PDF 走 matplotlib；EPS 走 matplotlib。
4. 预检逐项写 `preflight.json`：文件存在/可读、物理尺寸、dpi、色彩空间、压缩、字体嵌入（`/FontFile`>0 且 `/Type3`=0）、透明度、文件大小、四边裁切（渲染首百 dpi 位图检查）。
5. `all_pass` 为全部通过；有未通过项时 `result.json` 写 `partial` 并列出哪几项。
6. CMYK 的**矢量 PDF** 无法用 matplotlib 直接生成：如实写 `partial`，不要谎称已转。

### S05 曲线数据恢复（`digitize.py`）

1. 坐标框优先用 `meta.json` 的 `axes_box/plot_box/bbox`（支持像素或 0–1 相对值）；没有就用最长黑线自动检测。
2. 标定：线性轴按像素线性映射；对数轴先 `log10`；「按坐标框高度比例」按线性比例处理。
3. 系列：优先用 `meta.json` 给出的颜色；没给就按色相聚类。折线按每列取中位 y，竖棒按列分组取柱顶。
4. 输出 `data.csv` 表头固定 `series,x,y`；`figure.svg` 文字必须是 `<text>`、曲线必须是真实 SVG 图元，**禁止把原图整张嵌进 SVG 冒充矢量**。
5. 恢复的是图片上可辨认的估读值，`result.json` 的 `uncertainty` 要写明这一点。

### S04 样本计数与误差线（`make_plot.py`）

1. 技术重复先在**个体内**聚合，再按个体数 n 统计；技术重复不算独立样本。
2. 配对设计：任一组缺失的个体整体剔除，并写入 `uncertainty`。
3. 线性口径用算术均值；对数口径先 `log10` 聚合与统计，再换回原单位显示。
4. 误差线按 `design.json`：`sem`、`sd`、`95% CI`（t 临界值，df<31 查表，否则 1.96）。
5. 图：个体散点 + 均值±误差线；配对时加连线；横轴标签带 `n=...`。
6. `caption.txt` 用英文写明：重复如何聚合、尺度、误差线类型、各组 n、是否配对。

### S03 荧光显微组图（`make_figure.py`）

1. 读多页 16 位 TIFF；通道名/颜色优先取 `figure.json`，其次 OME-XML，其次同名 JSON，最后按默认色序。
2. **同一通道在所有样品间共用同一显示范围**（默认 0.5–99.5 百分位，可在 `display.low/high` 覆盖）。
3. 伪彩 + Merge（`max` 或 `additive`）；保留完整视野与原始纵横比，不裁剪、不拉伸。
4. 比例尺按 `PhysicalSizeX` 换算，长度取 1/2/5×10^n 的好读值；`figure_info.json` 记录每通道显示范围、位深、像素尺寸、比例尺。
5. 读不到像素尺寸时，图上不画比例尺并写 `uncertainty`；不要用「假设 1 µm/px」糊弄。

### S02 电池循环图（`plot_cycles.py`）

1. 列名模糊匹配（中英文、单位后缀）；工步按 charge/discharge/rest 关键词分类。
2. 活性物质质量支持 g/mg/µg；`capacity_unit` 已是 mAh/g 时不重复换算。
3. 循环编号、保持率基准（第 1 圈或指定圈）、容量类型（charge/discharge）、库仑效率定义全部服从配置。
4. 缺测循环留空，不插值补造；`result.json` 列出 `missing_cycles`。
5. 有电压列时附「电压–比容量」曲线（首/中/末圈），没有就只画循环性能。

### S01 XRD 自查与修复（`fix_figure.py`）

1. 以 `data.json` 为唯一事实源：样品名、峰位、标准卡片编号、颜色。
2. 用坐标轴刻度文字反推「像素→2θ」标定；峰位标签与标定位置差 >0.8° 且能匹配到 data 峰位（±4°）时改标签。
3. 图例文字颜色与 data.json 不符时改颜色；卡片编号与 data.json 不一致时：只有一个候选卡片才自动改，多候选写 `unresolved`。
4. **实验曲线路径一律不动**；每项修改写进 `issues.json`（before/after/evidence/status）。
5. 用包内 `tools/svg2png.py` 重导 PNG；工具不可用时保留原 PNG 并写 `unresolved`，不谎称已重渲染。

### G04 文字修正与双语排版（`textfix.py`）

1. 只改 `labels` 指定的文字；旧文字按内容匹配，匹配不到再按相似度（>0.6）兜底。
2. 换行按 `\n`；字号按 bbox 自动收缩，避免溢出或遮挡。
3. 语言版本严格按 `language`：`zh`/`en`/`bilingual`，不擅自增删语言。
4. 每条替换写 `label_check.json`（old/new/bbox/lines/status）。

### G03 局部修改与版本保护（`localedit.py`）

1. 底图必须由 `base_image` 显式指定；多轮修改时每轮记录 `version`。
2. 只在 bbox 内对命中 `target_color` 的像素动手（容差可配）；`remove` 用四边中位色填充。
3. `protect` 区域最后从底图逐像素回滚，保证「不该改的没改」。
4. 输出修改图 + `before_after.png` + `change_log.json`（每笔改动的位置、颜色、像素数）。

### G01 系列图风格统一（`series_unify.py`）

1. SVG：统计 fill/stroke 颜色频次，按频次映射到调色板；统一 `font-family` 与 `stroke-width`。
2. PNG：非灰像素映射到调色板最近色（只统一配色，不重绘结构）。
3. `style_config.json` 记录调色板、字体、线宽、每个源图的颜色映射，供后续新增图复用。

### G02 关系图箭头校正（`arrowfix.py`）

1. **正确关系只认 `edges`**：edges 里没有的关系不画，方向严格按 from→to。
2. 分层布局：按入度做拓扑分层，横版从左到右、竖版从上到下；环状图退化时按层号排。
3. 节点不删、标签不改；边标签只在给出时画。
4. 输出 `change_notes.json` 说明重排依据与节点/边清单。

## 四、失败与降级

| 情况 | 处理 |
| --- | --- |
| 输入材料缺失/读不出 | `status: failed`，`uncertainty` 写清缺什么 |
| 依赖缺失（如无 pymupdf 渲染） | 跳过该项检查，写「未做」而不是「通过」 |
| 脚本跑不通 | 回退到分步：先读材料、再手工生成中间文件、最后写 result.json |
| 图表类型超出声明范围 | 明确写 `unsupported`，不硬套 |

## 五、交付前自查（逐条打勾）

- [ ] `result.json` 有 `case_id`，且 `output_contract` 字段齐全
- [ ] 每个交付文件都真实存在、能打开
- [ ] 图上每个数值都能回到源数据/源图片
- [ ] 该保留的（曲线、节点、非目标文字）没有被误改
- [ ] `uncertainty` 写了真实的限制，没有把「没做」写成「通过」
- [ ] 交付物已镜像到其余存在的候选输出根

## 六、局限（诚实说明）

- S05 只支持二维折线/竖棒图；不处理照片、插画、复杂工程图。
- S03 不做细胞计数、图像分割、病理诊断；不做非等比拉伸或多面板排版美化。
- S02 不保证覆盖所有电池测试仪的私有格式；缺测不补造。
- S01 只针对约定的 XRD 双面板模板；不做物相识别或晶体结构分析。
- G01–G04 的成图质量取决于输入素材与图像编辑能力；脚本只做确定性的颜色/文字/几何操作，不用生成模型编造实验细节。
