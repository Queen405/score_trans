# Score Trans 文档

[项目首页](../README.md) · [下载](https://github.com/Queen405/score_trans/releases) · [问题反馈](https://github.com/Queen405/score_trans/issues)

## 使用乐谱

| 我要做什么 | 从这里开始 |
| --- | --- |
| 第一次导入、校对、排版或导出 | [工作台使用手册](getting-started.md) |
| 选择识别方式，改善图片和 PDF 的识别结果 | [识别与参数调整](recognition.md) |
| 写音符、和弦、连音组、多声部和歌词 | [简谱文本语法](jianpu-syntax.md) |
| 查某个乐器的奏法写法或记号 ID | [演奏记号索引](performance-marks.md) |
| 理解局部修改、版本保存和重渲染 | [预览与局部编辑](live-preview.md) |
| 理解反复、变速、试听和高亮 | [播放与定位](midi-playback.md) |
| 排查启动失败、缺页、定位或导出问题 | [故障排查](issues.md) |

## 开发与维护

| 工作 | 参考资料 |
| --- | --- |
| 准备依赖、启动项目、运行测试 | [开发环境](development.md) · [配置与存储](environment.md) |
| 检查更新后的数据、原谱和备份 | [数据升级与恢复](storage-upgrade.md) |
| 了解双引擎按需安装和存储 | [识别引擎与本地存储](engine-distribution.md) |
| 理清源页、历史页与渲染页 | [术语与数据关系](../CONTEXT.md) |
| 确定代码归属、查找入口 | [MVC 架构](architecture.md) · [代码导航](file-by-file.md) · [桌面端开发约定](../desktop/AGENTS.md) |
| 编写和审查代码 | [开发规范](coding-standards.md) · [审查与自动检查](code-review.md) · [后端开发约定](../backend/AGENTS.md) |
| 跟踪和弦与中途转调的已知问题 | [和弦与中途转调审查记录](chord-harmony-review.md) |
| 跟踪复调识别的已知问题 | [复调识别审查记录](polyphony-review.md) |
| 跟踪 MIDI 播放与导出的已知问题 | [MIDI 播放与导出审查记录](midi-playback-review.md) |
| 修改功能并验证回归 | [维护与回归指南](maintenance.md) · [演奏记号视觉检查](../tools/mark_review/README.md) |
| 构建、验收和恢复发布 | [打包与验收](packaging.md) · [发布手册](../RELEASE.md) |
| 查找源码与许可文件 | [许可文件索引](licensing.md) · [第三方声明](../THIRD_PARTY_NOTICES.md) |

谱面样式的参考资料保存在 [GB/T 46845—2025《音乐曲谱出版 简谱 通用规范》](GB_T_46845-2025_音乐曲谱出版_简谱_通用规范.pdf)。软件的文本输入方式以本仓库的语法手册和解析器为准。

## 文档维护约定

1. 一页围绕一个任务或参考主题，标题用中文，命令注明工作目录。文件使用 UTF-8、LF 和相对链接。
2. 界面操作使用「界面原文」，文件名、字段、参数和命令用代码格式。完整例谱用 `jianpu` 代码块，局部写法和错误示例用行内代码。
3. 同一规则只在一处详述。其他页面链接到对应文档。易变的版本号、服务清单和默认参数要给出来源。
4. 修改行为时同步修改手册和回归用例。已实施的方案、已关闭的问题和单次测试记录保存在提交历史或问题跟踪系统里。
5. 增删文档时同步维护本页、项目首页与引用它的测试。检查方法见[维护指南](maintenance.md)。
