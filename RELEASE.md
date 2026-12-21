# Score Trans 发布手册

[文档目录](docs/README.md) · [打包与验收](docs/packaging.md) · [许可材料](docs/licensing.md)

发布单位是同一提交生成的 Windows x64 与 macOS arm64 安装包、更新清单和校验文件。生产发布入口为 [Package and release](.github/workflows/package.yml)。本地验证、构建、对外发布是三个独立动作。

## 1. 选择入口

正式打包和发布仅在公开仓库 `Queen405/score_trans` 执行。开发仓库的默认分支不自动打包或发布。每次发布前核对两端同步基线和公开范围，审查中间历史，逐条保留提交、作者与提交者、原始日期和时区、完整提交信息、文件树及合并关系。禁止压缩成源码快照。核验后只快进推送到公开仓库的 `main`，记录两端对应的提交 SHA。


| 场景 | 操作 | 结果 |
| --- | --- | --- |
| 只验证代码 | 在工作分支推送或发起合并请求 | [CI](.github/workflows/ci.yml) 执行质量检查 |
| 验证两个平台的安装包 | 在普通工作分支手动选择 `build` | 质量检查和两平台构建，普通工作分支不执行发布任务 |
| 发布新版本 | 准备新的 `X.Y.Z` 后合入默认分支，或在默认分支手动选择 `build` | 构建成功后按该提交自动创建或核对版本标签并发布 |
| 按标签发布 | 推送与版本相符的 `vX.Y.Z` 标签 | 执行相同的质量与平台检查，通过后由标签触发交付 |
| 恢复已有快照 | 在默认分支选择 `resume`，填写原 `release_tag` | 复核已有快照并继续交付，跳过构建 |

**默认分支上的手动 `build` 会触发正式发布。** 只做演练时使用普通工作分支和模拟服务。对同一个新版本只选择一种正常发布入口。

## 2. 发布前核对

1. 将 [desktop/package.json](desktop/package.json) 与 [desktop/latest.json](desktop/latest.json) 中的 `version` 设为同一个三段数字版本。更新说明记录用户可见的变化、影响范围和需要注意的限制。
2. 检查标签与构建提交。已经使用的版本不能指向另一份提交。内容有变动时使用新版本，保留已公开的旧资产。
3. 检查[构建资源](build-app.py)、[第三方声明](THIRD_PARTY_NOTICES.md)、[Audiveris 修改记录](third_party/audiveris/MODIFICATIONS.md)和对应源码。
4. 在仓库根目录运行下列本地验证。`validate` 输出按目标平台构造的清单，模拟 COS 测试不需要生产密钥。

```bash
.venv/Scripts/python.exe tools/release.py validate
(cd desktop && pnpm test:release-tools)
```

版本占用检查由工作流在具备仓库访问权限时执行。本地验证通过不能证明远端版本可用。

## 3. 跟踪交付

[串行交付工作流](.github/workflows/release.yml)使用 `score-trans-release` 并发组。实际步骤见[发布程序](tools/release.py)与 [COS 上传程序](desktop/scripts/upload-cos.mjs)。

1. 从同一次构建取回 `score-trans-windows-x64` 和 `score-trans-mac-arm64`，核对文件名、版本和构建提交。
2. 构造 `latest.json` 中的 Windows 地址 `url` 和 macOS 地址 `urlMac`。`release-metadata.json` 记录版本、标签与 `source_sha`。
3. 上传两个安装包、清单和来源记录。最后上传 `SHA256SUMS.txt`，将完整快照作为后续恢复的依据。
4. 重新读取并校验快照。先公开 GitHub 归档，再交付 COS 上带版本号的两个安装包，回读验证文件。
5. 确认没有更高版本后，推广 COS 的 `download/latest.json`，再更新 GitHub Latest。低版本允许保留归档，不能覆盖更高版本的更新入口。

GitHub 可能把资产名中的空格改成点号。恢复程序会按预期安装包名称匹配资产，遇到未知名称或重复匹配时中止。COS 上同名文件内容一致可复用，内容冲突必须先查清原因。

## 4. 中断后如何恢复

先记录失败的工作流、版本标签、提交 SHA 和最后一个成功阶段。GitHub 上已经看得到版本时，COS 交付仍有可能未完成。

| 失败位置 | 处理方式 |
| --- | --- |
| 质量检查、平台构建或安装验收 | 查看对应任务与诊断附件。尚未形成快照时，修正问题后重新走构建流程 |
| 草稿缺少部分文件或校验清单 | 核对原提交和原任务，按同一来源重试正常交付。`resume` 需要可验证的完整快照 |
| 已有完整草稿或公开归档，COS 上传、核验或更新入口失败 | 在默认分支执行 `resume`，指定原标签 |
| SHA 不匹配、标签移动、目标地址变化或同名文件校验失败 | 停止推广，查明来源差异。保留已有资产和当前更新入口 |
| 已存在更高版本 | 核对归档是否完整，保持新的更新入口 |

在 GitHub Actions 打开 **Package and release → Run workflow**，选择仓库默认分支，`mode` 选择 `resume`，`release_tag` 填写包括 `v` 的完整标签。恢复后同时核对两个平台与更新清单。不要通过手工覆盖清单、删除公开资产或移动标签来恢复。

## 5. 配置与权限

| 名称 | 用途 |
| --- | --- |
| `GH_TOKEN` | 使用发布任务的 GitHub 令牌。交付任务具有 `contents: write` 权限 |
| `TENCENTCLOUD_SECRET_ID`、`TENCENTCLOUD_SECRET_KEY` | 仓库密钥，供交付任务访问 COS |
| `COS_BUCKET` | 默认 `score-trans-1320022301` |
| `COS_REGION` | 默认 `ap-beijing` |
| `COS_PREFIX` | 默认 `download` |

发布目标在快照中已经确定。恢复时保持同一组目标参数。`pnpm upload:cos` 只上传版本化安装包。生产更新清单由交付工作流维护。模拟上传可使用 `pnpm upload:cos:dry`。不要把真实密钥写入命令示例、客户端或日志。

## 6. 发布后验收

- 比较标签、构建 SHA、GitHub 资产、校验清单和 COS 的两个下载地址。对照 `SHA256SUMS.txt` 核实实际安装包。
- 核对[桌面更新检查](desktop/src/main/updater.ts)使用的清单。隔离测试可通过 `SCORE_TRANS_UPDATE_MANIFEST_URL` 指向测试地址。
- 官网从 COS 清单读取最新版本。独立官网的历史说明和手册需要在官网仓库更新并单独部署。确认中文和英文下载入口都显示正确的平台。

## 数据升级发布门禁

按 [存储升级说明](docs/storage-upgrade.md) 检查数据库和原谱的兼容性。双平台构建在一次性运行器下载低于候选版本的最近正式版并验证 SHA256SUMS。旧版生成实际谱面，测试夹具加入合成历史、对话、设置、导出和引擎注册记录。候选版两次打开同一资料库，核对内容、路径、组件文件和备份。Windows 执行 NSIS 覆盖安装、重装及主动卸载，macOS 使用 DMG 应用和同一测试资料库。测试组件仅用于验证注册与文件保留，实际引擎另做运行验证。任何关键检查失败都应停止发布，切勿在用户机器执行安装器生命周期脚本。
