# 演奏记号视觉检查

[文档目录](../../docs/README.md) · [记号索引](../../docs/performance-marks.md) · [维护与回归](../../docs/maintenance.md)

[生成器](../build_mark_review.py)使用当前渲染引擎绘制[单项与组合案例](cases.json)，生成本地 HTML、SVG 和 `manifest.json`。不必启动 API 服务。图元结构检查与人工视觉对照分别记录。

## 快速检查

完成[开发环境](../../docs/development.md)初始化后，在主仓库根目录用 Git Bash 执行。缺少本地真实原谱时，先跳过真实作品，只检查内置记号案例。

```bash
mkdir -p D:/tmp/score_trans/experiments
review="$(mktemp -d D:/tmp/score_trans/experiments/marks-XXXXXXXX)"
PYTHONPATH=backend .venv/Scripts/python.exe tools/build_mark_review.py --output "$review" --skip-real-scores
```

打开输出目录下的 `index.html`。先按乐器和类别筛选，再选择目标记号，比较正常倍率与放大后的字形、方向、附着点和相邻留白。记录案例 ID、原始输入、截图与几何诊断。

## 完整对照所需材料

| 作品 | 对照来源 | 拟核对的内容 |
| --- | --- | --- |
| 《桃花坞》 | `examples/二胡/桃花坞—李渊清—简谱(1).pdf` 与[整理节录](taohuawu-excerpt.jianpu) | 二胡弓法和指法 |
| 《阿曼尼莎》 | `examples/二胡/阿曼尼莎 二胡简谱.pdf` 与[整理节录](amanisa-excerpt.jianpu) | 第二份二胡原谱的记号组合 |
| 《瑞雪迎春》 | `examples/中阮/5.瑞雪迎春 - 分谱_页面_078.png` 与同名 `.mxl` | 实际识别产物转换、和弦与扫弦 |
| 《扫摇和双抹练习》 | [原图与出处](../../tests/fixtures/visual-sources/README.md)及[整理节录](guzheng-sweep-doublemo-excerpt.jianpu) | 古筝扫摇、双抹和附着位置 |

`examples/` 是本地素材目录，普通检出不包含这些原件。标准 PDF 见[文档目录](../../docs/README.md)。审查台在 `tmp/pdfs/gb-visual/pages/` 查找预先生成的标准页图片，原始 PDF 与这些图片是不同的输入。

## 浏览器验收

准备好以上材料、可用的 Playwright 和 Edge 或 Chromium 后，在同一终端重新生成完整审查台。

```bash
PYTHONPATH=backend .venv/Scripts/python.exe tools/build_mark_review.py --output "$review"
node tools/review_mark_platform.cjs "$review/index.html" "$review/chromium"
```

[浏览器验证脚本](../review_mark_platform.cjs)检查案例、筛选、缩放、图片加载和真实作品覆盖。完整检查至少需要四个不同标题、四份不同原图及相应渲染页。用同一张图调整四种参数无法满足覆盖要求。只运行快速检查时，结果应注明没有验证完整真实作品集合。
