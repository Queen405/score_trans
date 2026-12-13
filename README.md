# Score Trans

Score Trans 是一款五线谱与简谱互转的桌面应用。你可以导入扫描件、PDF 或 MusicXML，也可以直接输入简谱。工作台把原谱、可编辑的正文和排好版的谱面放在一起，方便逐小节核对。

[下载安装包](https://github.com/Queen405/score_trans/releases) · [使用手册](docs/getting-started.md) · [文档目录](docs/README.md) · [反馈问题](https://github.com/Queen405/score_trans/issues)

## 安装

| 系统 | 选择的文件 | 安装方式 |
| --- | --- | --- |
| Windows x64 | `Score Trans Setup <版本>.exe` | 运行安装程序 |
| macOS Apple Silicon | `Score Trans-<版本>-arm64.dmg` | 打开磁盘映像，将应用拖入「应用程序」 |

安装包包含本地后端和识别所需的 Java 运行环境。安装包尚未签名，遇到系统提示时请先核对下载来源与发布页上的校验值。

## 用两小节试一试

打开「工作台」→「新建简谱」，把下面的内容粘贴到编辑器。

```jianpu
title=初次练习
1=C
4/4
1 2 3 4 | 5 6 h5 |
```

第一小节有四个四分音符，第二小节的最后一个音持续两拍。查看谱面，试听两小节，再用「导出」生成 PDF。更多写法见[简谱语法](docs/jianpu-syntax.md)。

## 从现有乐谱开始

在「识别」中添加原谱，检查页序与方向，再选择识别方式。已有 MusicXML 时可直接导入。扫描件建议先试一页，核对调拍、重复记号和声部，再批量处理。

- 本地五线谱识别使用内置 Audiveris。手写简谱、转换、排版与试听可以在本地进行。
- 文字识别、AI 视觉转写和工作台助手会按配置调用模型服务，可能发送原谱图片、正文或对话内容。处理未公开的乐谱前，请先确认服务配置。详见[识别方式与数据流](docs/recognition.md)。
- 桌面端可导出多页 PDF、当前页 PNG、MusicXML 和 MIDI。简谱文本可以从编辑器复制。

## 参与开发

改动前阅读[开发规范](docs/coding-standards.md)，提交前执行[统一检查并审查差异](docs/code-review.md)。

从[开发环境](docs/development.md)开始。提交前按[维护与回归指南](docs/maintenance.md)选择检查项。模块分工见 [MVC 架构](docs/architecture.md)和[代码导航](docs/file-by-file.md)。安装包与更新渠道由[发布流程](RELEASE.md)管理。

## 许可与来源

Score Trans 原创部分采用 [AGPL-3.0-or-later](LICENSE)。请保留 [Queen405 的署名和项目来源](NOTICE)，遵守[第 7 条附加条款](ADDITIONAL_TERMS.md)。分发修改版时请标明修改及日期，并按许可提供对应源码。通过网络提供修改版交互服务时，应向远程用户显著提供免费获取对应源码的途径。

第三方组件保留各自许可。详见[许可及源码索引](docs/licensing.md)和[第三方声明](THIRD_PARTY_NOTICES.md)。
