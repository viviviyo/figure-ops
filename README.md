# figure-ops · 科研图稿十类操作

把「画一张能交的科研图」拆成十个确定性入口：规范导出与预检、曲线数据恢复、样本计数与误差线、
荧光显微组图、电池循环图、XRD 图稿修复、文字修正与双语排版、局部修改与版本保护、系列图风格统一、关系图箭头校正。

核心原则只有一句：**图上每个数都能回到源数据，每项格式要求都来自真实文件的实测，改过的地方都有记录。**

> 参赛作品 · 玻尔 Playground 郑大分站赛 第二期 · 科研绘图系列

## 快速开始

```bash
pip install -r requirements.txt

# S06 规范导出
python scripts/export_artwork.py tests/fixtures/export/spec.json tests/fixtures/export/maker.py _out/export

# S05 曲线恢复
python scripts/digitize.py chart.png meta.json _out/digitize

# S04 样本计数与误差线
python scripts/make_plot.py raw.csv design.json _out/counts

# S03 荧光显微组图
python scripts/make_figure.py input_dir _out/microscopy

# S02 电池循环图
python scripts/plot_cycles.py data.csv config.json _out/battery

# S01 XRD 自查修复
python scripts/fix_figure.py package_dir _out/xrd
```

## 目录

```
scripts/
├── common.py          路径探测、容错读文件、result.json、输出镜像
├── export_artwork.py  S06 规范导出 + preflight.json
├── digitize.py        S05 图片曲线 -> data.csv + 可编辑 SVG
├── make_plot.py       S04 个体/技术重复聚合 + 误差线 + 英文图注
├── make_figure.py     S03 多通道显微组图 + 比例尺
├── plot_cycles.py     S02 电池充放电/循环性能图
├── fix_figure.py      S01 XRD 标注/图例自查修复
├── textfix.py         G04 文字修正与中英双语排版
├── localedit.py       G03 局部修改与连续版本保护
├── series_unify.py    G01 系列图素材与风格统一
└── arrowfix.py        G02 关系图箭头校正与版面重排
tests/
├── fixtures/          运行时生成夹具（不含二进制）
└── test_figure_ops.py 回归测试
```

## 设计约束

- 只用标准库 + matplotlib/numpy/Pillow/tifffile；不依赖生成模型。
- 提交包只放 UTF-8 文本；PNG/PDF/TIFF 是运行时产物，不入包。
- 预检/问题记录/修改日志都写实测值；读不出就写 `null` 或 `unresolved`。

MIT
