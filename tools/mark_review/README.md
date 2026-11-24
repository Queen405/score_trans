# 简谱出版视觉审查台

`build_mark_review.py` 使用当前后端重新渲染全部标记，生成一个可直接用浏览器打开的本地审查台，不依赖历史截图或启动 API 服务。

```powershell
$env:PYTHONPATH = "backend"
$env:SCORE_TRANS_API_AUTH_DISABLED = "true"
.venv/Scripts/python.exe tools/build_mark_review.py --output tmp/mark-review
node tools/review_mark_platform.cjs tmp/mark-review/index.html tmp/mark-review/chromium
```

打开 `tmp/mark-review/index.html` 后可：

- 按乐器、类别、视觉状态和关键字筛选 68 个标记/组合案例；
- 缩放当前实时 SVG，查看目标图元和几何诊断，并打开独立 SVG；
- 对照 GB/T 46845—2025 原始页面；
- 对照《桃花坞》《阿曼尼莎》两份不同二胡出版原谱与人工复核构造的节录；
- 对照《瑞雪迎春》原始五线谱和项目既有 Audiveris MusicXML 的真实转换输出；
- 对照古筝《扫摇和双抹练习》原始图片与人工复核构造的节录。

“结构通过”仅说明目标图元存在，**不等于视觉已经符合出版要求**。生成结果位于被忽略的 `tmp/`，每次修改渲染器后都应重新生成并运行 Chromium 验证。

每次渲染验收至少使用三组来自不同作品的原始图片，不能用同一输入的参数变体代替。当前默认固定为四组：两份不同二胡谱、一份中阮谱和一份古筝谱；验证脚本要求 `real >= 4`，少于四组即失败。

平台分别报告“图元构造方式”和“视觉状态”：自绘路径不会被自动判为不合格；只有可复现的具体视觉缺陷才标记为“重点修订”。
