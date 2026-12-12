# 打包指南

打包仅在 CI 中运行，入口为 .github/workflows/package.yml。
build-app.py 生成 build-resources/（冻结后端、Audiveris 分发、Java 25 运行时），
随后 electron-builder 创建 Windows x64 NSIS 和 macOS arm64 DMG。

## 构建与质量门禁

- uv sync --extra build --locked 安装构建依赖；Java 来自 setup-java。
- 前端使用 pnpm install --frozen-lockfile，执行构建后再打包。
- 质量门禁包含 Python 测试/lint/格式、前端 lint/类型/工具测试，
  pnpm check:api-types 和 pnpm test:release-tools。
- OpenAPI 导出和 COS 上传脚本必须随仓库检出，不能放入忽略规则。
- 平台安装与冒烟失败时不上传可发布安装包；诊断产物始终尝试保存 3 天。
- 安装包产物仅保留 1 天：它们只在同一次运行内交给 release job，
  随后发布到 GitHub Release 与 COS 作为持久副本，避免占用 Actions 存储配额。

## 随安装包分发的资源

- Windows 和 macOS 都用各自的 Temurin JDK 25 编译 Audiveris，再用同一 JDK 的
  `jlink` 生成 `third_party/jre/jdk`。保留中英文区域数据、模块的 `legal/`
  和发行版提供的 `NOTICE`。安装器统一压缩，`--compress=zip-0` 避免先逐个压缩
  Java 类导致外层 ZIP 变大。安装后识谱无需另装 Java 或联网下载模块。
- 升级 Audiveris 或 Java 时，在 Audiveris 分发的 `lib` 目录中运行
  `jdeps --multi-release 25 --ignore-missing-deps --print-module-deps --class-path '*' audiveris.jar`，
  对照 `build-app.py` 中的 `_AUDIVERIS_MODULES` 复核静态依赖。动态服务需单独验证，
  尤其是读写 `.omr` 时使用的 `jdk.zipfs`。
- Vite 将三个入口使用的 JS 依赖和第三方声明写到 `out/`。这些依赖和发布工具列在
  `devDependencies`，避免将同一份库的源码再次打进 `app.asar`。若主进程或 preload
  新增需要运行时加载的外部模块，应列在 `dependencies` 并验证打包后的启动流程。
- 构建时优先读取 npm 包的许可证文件。对未附正文的包，按名称和版本从
  `desktop/licenses/` 加入声明，来源见 `THIRD_PARTY_NOTICES.md`。升级这些依赖时需复核
  包内文件和上游授权信息。缺少许可证正文时构建会失败。
- Electron 仅保留英文和简体中文。Windows 校验 `en-US.pak` 和 `zh-CN.pak`。
  macOS 的 `electronLanguages` 过滤应用的 `Contents/Resources/*.lproj` 标记，
  `scripts/prune-mac-locales.mjs` 在打包后、生成 DMG 前同步裁剪 Electron Framework
  的语言目录。安装验证检查两处都只有 `en.lproj` 和 `zh_CN.lproj`，并且框架中两个
  `locale.pak` 文件均非空。
- PyInstaller 排除未提供上传入口的 AVIF 插件和解码库。若增加图片格式，同步检查
  `pyinstaller.spec` 和 `tools/smoke_package.py` 中的编解码测试。

## 最终产物验证

Windows 使用 tools/smoke_installer.py，静默安装后检查最终 resources，
再启动实际 Score Trans.exe；重装后再次启动，最后卸载并检查用户数据保留。
安装器退出码非零或超时直接失败，禁止使用旧文件存在或 7z 解包结果放行。
安装/重装超时 600 秒，卸载超时 300 秒；只清理本次启动的进程树。

Windows NSIS 使用 `useZip: true` 时必须同时设置 `differentialPackage: false`。
electron-builder 25.1.8 默认开启差分包，会生成 7z 载荷，但 `useZip` 仍选择 ZIP
解压器，导致 `Error opening ZIP file`；错误弹窗会使静默安装一直等到超时。
当前更新流程下载完整安装器，不依赖差分包或 blockmap。
`pnpm test:utils` 中的归档测试会调用锁定的打包器生成小文件归档，
检查真实文件头与安装器解压方式一致，避免只检查配置而漏掉打包器的覆盖行为。

Windows 安装阶段即时记录 PID、时间、耗时和退出码，每 30 秒采集安装目录的
文件数量、总大小和最近变更文件。超时清理前，tools/installer_diagnostics.py
额外采集本次安装器进程树及其窗口/控件文本（包含隐藏的错误弹窗）。
诊断使用独立的 Python 子进程，正常采集预算最多 10 秒；若采集超时，
分别限时 5 秒清理诊断进程树和回收父进程，并保留已经产生的输出。
采集或清理失败不会覆盖原始安装错误，不会将超时安装判定为成功。

这些记录写入 desktop/smoke-reports/install.jsonl、reinstall.jsonl、uninstall.jsonl，
并同步输出到 installer.log。可在失败的 Actions 运行摘要页下载
package-diagnostics-windows 附件；重点检查 timeout 后的 snapshot 或 diagnostic-error，
其中 output 保留诊断子进程输出。未记录的阶段表示尚未执行到该步骤。

若安装器以 Windows 异常码退出（例如 `0xC0000005`），额外读取 Application
日志中的事件 1000，筛选最近两分钟内与本次 PID 匹配的记录，并短暂重试以等待
错误报告写入。`crash_events` 保存应用名、故障模块名/路径、异常码和故障偏移；
只输出相关字段，不导出整个事件日志。若系统未生成记录，输出空列表；读取失败
则记录 `crash_event_error`。原始安装器退出码仍决定失败，不因诊断结果改变。

macOS 使用 tools/smoke_mac.py，挂载实际 DMG，以 ditto 复制 .app 到临时目录，
测试复制后的 resources 与 Contents/MacOS/Score Trans，并在 finally 中卸载镜像。

tools/smoke_package.py 检查 Java 模块和打包资源，验证健康检查、SVG、PDF、MIDI、
PNG、JPEG、WebP、TIFF、BMP 的上传旋转与回读，以及真实图片识别，
包含中文、空格、逗号工作路径，不依赖外部乐谱样例。
安装目录使用可被内置 Java 正常识别的路径；不覆盖 HOME/USERPROFILE。

Windows 非 UTF-8 代码页下，Java 启动器可能把命令行中的中文转换为 `?`。
打包版 Audiveris 的应用参数通过临时 UTF-8 参数文件传递，每行一个原始参数，
保留路径中的中文、空格和逗号。`-Dfile.encoding=UTF-8` 与 `--disable-@files`
确保由 Audiveris 的 args4j 读取文件，避免 Java 启动器提前展开。
以输出目录作为工作目录，仅将相对 ASCII 参数文件名放入命令行；
成功或失败均清理临时文件。中文工作路径的真实识别冒烟检查继续保留。

desktop/scripts/smoke-desktop.mjs 使用锁定的 playwright-core 驱动实际打包程序，
不下载浏览器、不启动开发服务器。检查主界面、preload、版本 IPC、
渲染进程到后端的认证调用，以及 Electron/后端进程和端口的正常关闭。
启动与检查预算 90 秒，退出等待 15 秒，外层看门狗 120 秒。
只在一次性 GitHub-hosted runner 上运行。

桌面冒烟的 Windows 子进程检查使用 `tools/installer_diagnostics.py --processes-only`
调用原生进程快照 API，由外层 Python 通过 `--python` 传入当前虚拟环境解释器；
不依赖 PowerShell/WMI。macOS 继续使用 `ps`。两端都要求只有一个直属后端子进程，
并继续检查应用退出后后端进程与端口均已关闭。
Windows 下 Playwright 会通过 `cmd.exe` 启动 Electron，因此其 `process().pid`
可能是启动壳的 PID。检查通过 `application.evaluate(() => process.pid)` 取得
Electron 主进程 PID，再查找其直属后端；`application-processes.json` 保存启动壳、
Electron 与后端的 PID。退出后分别断言三个进程均已结束。
工具测试使用真实 Playwright 启动隐藏的 Electron 测试窗口，覆盖这一层启动壳。
查询预算 10 秒，输出直接写入文件，超时仅清理查询进程树。
每个冒烟阶段的目录保存 `process-query.json`、`process-query.stdout.log` 和
`process-query.stderr.log`，分别提供状态、查询结果和错误输出；这些文件随现有
诊断附件上传。`result.json` 同时记录触发冒烟失败的错误信息。

SCORE_TRANS_ELECTRON_USER_DATA_DIR 可指定绝对 Electron 用户目录；
冒烟测试预先写入 storage-paths.json，将业务数据和缓存隔离到临时目录。
该变量不改变默认用户存储行为，不暴露认证 token。
日志、结果与截图写入 desktop/smoke-reports/，禁止保存含认证头的网络追踪。

## 许可证与声明文件

`build-app.py` 的 `stage_compliance_files()` 在 `build-resources/` 中布置以下文件，
并由 `desktop/electron-builder.yml` 的 `extraResources` 复制到安装包 `resources/`：

- `LICENSE`、`THIRD_PARTY_NOTICES.md`、`LICENSING.md`
- `backend/LICENSE`、`backend/NOTICE`、`backend/PyMuPDF-COPYING`
- `third_party/audiveris/LICENSE`、`third_party/audiveris/MODIFICATIONS.md`

任一源文件缺失时构建直接失败。安装包包含 AGPL-3.0-or-later 的后端与修改版
Audiveris，发布标签必须包含与安装包一致的完整源码；不要把许可证文件从打包
流程中移除，也不要把整个安装包描述为纯 MIT。

## 发布与恢复

默认分支（main）推送或手动运行 build 后，必须先通过质量门禁与 Windows/macOS
两个平台的打包和安装冒烟。发布任务下载同一次运行的两个安装包，在共享发布锁内
校验版本、产物和配置，再为该构建提交创建带注释的 vX.Y.Z tag。
已有 tag 仅允许指向相同提交；不同提交必须升级版本，不能覆盖 tag。
手动推送版本 tag 仍支持发布；手动运行功能分支和单平台工作流只打包。

发布工作流统一生成清单与校验文件，上传并回读校验完整 GitHub 草稿，先公开
GitHub Release，再上传 Windows .exe 与 macOS arm64 .dmg 到腾讯云 COS。
两个 COS 安装包公开下载的哈希都通过后，才按版本规则推广 latest.json 和 GitHub
Latest。旧版本可以归档，不能覆盖最新版；COS 上传失败可从已公开的快照恢复。
失败后从默认分支运行 Package and release，选择 resume 和既有 tag，
复用原始快照恢复，不重打包、不覆盖公开资产。

COS 上传工具默认只上传版本化安装包；不要在公开 Release 后手动写 latest.json。
website 的下载按钮按本地版本常量拼接相同 COS 文件名，不读取 latest.json；
网站目录被 Git 忽略，新版本的网站展示需另行更新部署。配置、网站接入、恢复条件
和隔离环境演练要求见 [RELEASE.md](../RELEASE.md)。

签名、公证、交互式安装以及跨历史版本迁移仍需独立发布验收。
