# Score Trans 许可文件与源码索引

本页按仓库和安装包中的实际位置列出许可材料。各组件的授权范围、版权声明和分发条件见对应原文。安装包内的本页文件名为 `LICENSING.md`。

## 仓库中的声明

| 范围 | 仓库声明 | 许可与说明 |
| --- | --- | --- |
| 桌面端原创代码 | MIT | [桌面端许可证](../desktop/LICENSE) |
| 独立官网原创代码 | MIT | [仓库许可声明](../LICENSE)与官网仓库根目录的 `LICENSE` |
| Python 后端 | AGPL-3.0-or-later | [后端许可证](../backend/LICENSE)与[后端声明](../backend/NOTICE) |
| 随附的 Audiveris 修改版 | AGPL-3.0-or-later | [许可证](../third_party/audiveris/LICENSE)与[修改和构建记录](../third_party/audiveris/MODIFICATIONS.md) |
| 文档、脚本、工具等原创文件 | MIT | [仓库许可声明及 MIT 原文](../LICENSE) |

字体、音频、库、标准文件和测试素材各有来源，查阅具体文件的声明。仓库根目录的许可证说明了按目录划分的范围。后端使用 PyMuPDF，应用还随包分发修改版 Audiveris。详见[第三方声明](../THIRD_PARTY_NOTICES.md)。

## 查找对应版本的源码

1. 确定安装包或应用显示的版本，例如 `X.Y.Z`。
2. 在[源码标签](https://github.com/Queen405/score_trans/tags)中查找同名的 `vX.Y.Z`，并与[发布页](https://github.com/Queen405/score_trans/releases)核对。
3. 查阅该版本的 `backend/`、`third_party/audiveris/`、`build-app.py` 和构建工作流。需要核对修改内容时，使用该标签下的 `MODIFICATIONS.md`。

## 安装包中的位置

以下路径相对于应用的 `resources` 目录。即使在没有仓库相对链接的离线环境中，也可以按文件名查找。

| 相对路径 | 内容 |
| --- | --- |
| `LICENSE` | 仓库分目录声明和 MIT 原文 |
| `LICENSING.md`、`THIRD_PARTY_NOTICES.md` | 本索引及第三方声明 |
| `backend/LICENSE`、`backend/NOTICE` | 后端许可证及声明 |
| `backend/PyMuPDF-COPYING` | 打包时收集的 PyMuPDF 许可文件 |
| `third_party/audiveris/LICENSE`、`third_party/audiveris/MODIFICATIONS.md` | Audiveris 许可及本项目修改记录 |

## 维护与核对

更换依赖或调整分发内容时，对照原始许可文件检查第三方声明、修改记录、对应源码入口和随包资源。需要了解 AGPL 关于修改、再分发或网络交互的条款时，直接查阅上表中的完整许可证，尤其是第 13 节。

[构建脚本](../build-app.py)收集许可文件，[桌面打包配置](../desktop/electron-builder.yml)将其放入应用资源。交付前按[打包验收](packaging.md)检查最终安装结果。
