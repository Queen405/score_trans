# 安装包构建与验收

[文档目录](README.md) · [发布与恢复](../RELEASE.md) · [许可文件](licensing.md)

本页说明如何判断构建结果能否交付。正式构建由 [Package and release](../.github/workflows/package.yml) 编排。发布触发条件、版本与恢复操作只在发布手册中维护。

## 构建顺序

| 阶段 | 执行内容 | 通过条件 |
| --- | --- | --- |
| [质量检查](../.github/workflows/ci.yml) | Python 检查与测试、OpenAPI 一致性、桌面类型、工具测试、构建和隔离工作台 | 所有必需检查通过，发布任务另查版本占用 |
| [Windows](../.github/workflows/build-windows.yml) | 构建后端与运行时、桌面端打包、安装和复装 | Windows x64 的 NSIS 安装包在实际安装后通过检查 |
| [macOS](../.github/workflows/build-mac.yml) | 构建原生运行时、桌面端打包、挂载和复制应用 | Apple Silicon 的 DMG 中的应用通过检查 |
| [交付](../.github/workflows/release.yml) | 读取同一轮的两个平台安装包 | 两个平台都通过后才能形成发布快照 |

## 平台任务准备了什么

[build-app.py](../build-app.py) 校验发布设置，按 [PyInstaller 配置](../pyinstaller.spec)冻结 Python 后端，准备 Audiveris 的运行文件、使用 jlink 生成的 Java 25 运行环境与许可材料。构建输入是版本控制中的示例、发布默认值及锁定依赖。个人数据目录、服务密钥和本地 `.env` 不应进入安装包。

桌面构建生成 `desktop/out/`。[electron-builder.yml](../desktop/electron-builder.yml) 将 `build-resources/` 中的资源打入应用，安装包输出到 `desktop/dist-electron/`。两平台均使用 `--publish never`，把对外发布留给后续任务。

| 输出 | 应核对的位置 |
| --- | --- |
| Windows | `Score Trans Setup X.Y.Z.exe`，安装后检查应用目录下的 `resources/` |
| macOS | `Score Trans-X.Y.Z-arm64.dmg`，检查复制后的 `Score Trans.app/Contents/Resources/` |
| 两个平台 | 后端可执行文件、Java、Audiveris 库、字体及[许可文件清单](licensing.md) |

Windows NSIS 的 `useZip: true` 与 `differentialPackage: false` 配套使用。更改压缩设置时同时检查真实载荷的文件头和安装器使用的解压方式。当前更新渠道分发完整安装器。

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
  `devDependencies`，避免将同一份库的源码再次打进 `app.asar`。当前预加载层直接使用 Electron 的接口，没有打入第三方 npm 模块时会在对应声明中明确记录。若主进程或 preload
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

## 验收实际安装结果

### Windows

[安装测试](../tools/smoke_installer.py)执行静默安装，启动已安装程序并检查运行时，随后重装、再次启动、卸载并核对用户数据保留。安装失败或超时应查看原始退出码、对应阶段的进程记录和窗口诊断。仅凭解压目录中存在文件无法证明安装成功。

### macOS

[DMG 测试](../tools/smoke_mac.py)挂载磁盘映像，将应用复制到临时目录，检查复制后的资源和程序入口，完成后卸载映像。构建目标为 arm64，当前未配置开发者签名和公证。

### 两个平台共同检查

[运行时检查](../tools/smoke_package.py)校验 Java 模块与打包资源，覆盖后端健康检查、SVG、PDF、MIDI、PNG、JPEG、WebP、TIFF、BMP 的上传旋转与回读，以及真实图片识别。桌面程序启动后检查后端进程及其端口，退出时确认进程和端口已释放。Windows 上启动命令的外层进程可能与 Electron 主进程不同，诊断时按实际进程树核对。

特别检查包含中文、空格和逗号的路径。打包版 [Audiveris 启动逻辑](../backend/score_trans/services/recognize/external_tools.py)通过 UTF-8 参数文件传递应用参数。修改参数传递方式后，要用实际识别检查输出文件名和路径是否完整。

## 故障定位

| 现象 | 首先核对 |
| --- | --- |
| 资源装配失败 | 发布默认值、服务配置、冻结依赖、Java 目录与许可文件是否齐全 |
| 安装超时或异常退出 | `desktop/smoke-reports/installer.log`、对应的 `install.jsonl`、`reinstall.jsonl` 或 `uninstall.jsonl`，以及[安装诊断工具](../tools/installer_diagnostics.py)采集的快照 |
| 打开后无响应 | 后端子进程、健康检查、Java 与 Audiveris 运行时路径 |
| 更新检查失败 | 区分安装包运行问题、远端交付问题与版本清单问题，按[发布手册](../RELEASE.md)处理 |

平台工作流尝试保留诊断附件 3 天，通过验收的安装包附件保留 1 天，用于当次交付。长期分发由 GitHub Release 与 COS 承担。
