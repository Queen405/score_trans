# Score Trans 许可文件与源码索引

本页按仓库和安装包中的实际位置列出许可材料。各组件的授权范围、版权声明和分发条件见对应原文。安装包内的本页文件名为 `LICENSING.md`。

## 仓库中的声明

Score Trans 原创部分采用 **AGPL-3.0-or-later**，即 GNU AGPL 第 3 版或任何后续版本。项目允许使用、修改和再分发，在法律允许的范围内不提供担保。此前已获得的许可继续有效。

| 范围 | 许可与说明 |
|---|---|
| 桌面端、后端、文档和构建工具的原创部分 | [AGPL 全文](../LICENSE)、[版权声明](../NOTICE)、[第 7 条附加条款](../ADDITIONAL_TERMS.md) |
| 桌面软件与 Python 包 | [桌面许可](../desktop/LICENSE)、[后端许可](../backend/LICENSE)、[后端声明](../backend/NOTICE) |
| 独立官网 | 原创代码和手册采用 AGPL-3.0-or-later，官网页脚提供本站源码和署名条款 |
| 修改版 Audiveris | 保留上游 [AGPL 许可](../third_party/audiveris/LICENSE)与[修改记录](../third_party/audiveris/MODIFICATIONS.md) |

分发修改版时，保留适用的版权、许可、无担保声明和合理署名，显著标明修改及日期。按第 5、6 条为受许可约束的作品提供对应源码，包括构建和安装所需的脚本。若修改后的程序支持远程网络交互，按第 13 条显著提供让远程用户免费取得该版本对应源码的途径。

署名条款适用于其中指定的原创材料。第三方库、字体、录音、标准文件和测试素材保留各自的许可和权利，详见[第三方声明](../THIRD_PARTY_NOTICES.md)。不能仅凭项目许可证再许可这些材料。

## 查找对应版本的源码

1. 确定安装包或应用显示的版本，例如 `X.Y.Z`。
2. 在[源码标签](https://github.com/Queen405/score_trans/tags)中查找同名的 `vX.Y.Z`，并与[发布页](https://github.com/Queen405/score_trans/releases)核对。
3. 查阅该版本的 `backend/`、`third_party/audiveris/`、`build-app.py` 和构建工作流。需要核对修改内容时，使用该标签下的 `MODIFICATIONS.md`。

## 安装包中的位置

以下路径相对于应用的 `resources` 目录。即使在没有仓库相对链接的离线环境中，也可以按文件名查找。

| 相对路径 | 内容 |
| --- | --- |
| `LICENSE` | GNU AGPL 第 3 版原文 |
| `NOTICE`、`ADDITIONAL_TERMS.md` | 原作者、项目来源及署名条款 |
| `LICENSING.md`、`THIRD_PARTY_NOTICES.md` | 本索引及第三方声明 |
| `backend/LICENSE`、`backend/NOTICE` | 后端许可证及声明 |
| `backend/PyMuPDF-COPYING` | 打包时收集的 PyMuPDF 许可文件 |
| `third_party/audiveris/LICENSE`、`third_party/audiveris/MODIFICATIONS.md` | Audiveris 许可及本项目修改记录 |

## 维护与核对

更换依赖或调整分发内容时，对照原始许可文件检查第三方声明、修改记录、对应源码入口和随包资源。需要了解 AGPL 关于修改、再分发或网络交互的条款时，直接查阅上表中的完整许可证，尤其是第 13 节。

[构建脚本](../build-app.py)收集许可文件，[桌面打包配置](../desktop/electron-builder.yml)将其放入应用资源。交付前按[打包验收](packaging.md)检查最终安装结果。
