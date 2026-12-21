# 配置与存储

[文档目录](README.md) · [开发环境](development.md) · [识别参数](recognition.md)

## 修改配置前先找来源

| 想改变的内容 | 应该查看的位置 |
| --- | --- |
| 当前用户的识别、模型或排版选项 | 桌面「设置」和当前批次的排版覆盖 |
| 新安装时的初始设置 | [published_defaults.json](../backend/score_trans/config/published_defaults.json) 与 [settings_defaults](../backend/score_trans/services/settings/defaults.py) |
| 后端进程使用的变量 | [env.example](../backend/score_trans/config/env.example)、[配置读取](../backend/score_trans/config/settings.py) |
| 当前数据目录、缓存目录与重启后的目标目录 | [Electron 存储配置](../desktop/src/main/storage.ts) |
| 安装包的内置资源 | [打包与验收](packaging.md) |

以 Java 堆为例，`env.example` 中的 `3g` 是进程配置示例，新安装时保存的 `audiveris_max_heap` 初值为 `2g`。用户已保存的值会参与运行配置的构造。不要仅凭示例文件判断某台机器上的实际值。

## 环境文件与生效时机

1. [加载器](../backend/score_trans/utils/env.py)先找 `backend/score_trans/config/.env`，不存在时再找根目录 `.env`，正常启动只取其中一份。
2. 默认保留进程中已有的环境变量。非空的 `SCORE_TRANS_DISABLE_DOTENV` 会跳过默认文件查找。显式传入文件路径的加载调用有独立用途，例如测试初始化。
3. 变量在导入配置模块时读取。修改后重启后端。`.env` 使用逐行 `KEY=value`，可以用成对引号包住值，路径推荐用正斜杠。
4. [桌面启动器](../desktop/src/main/backend.ts)为子进程注入数据目录、缓存目录、随机令牌和允许来源，并启用鉴权。独立启动命令见[开发环境](development.md)。

## 服务与请求限制

| 变量 | 含义 |
| --- | --- |
| `SCORE_TRANS_API_TITLE`、`SCORE_TRANS_API_VERSION` | API 文档标题和接口版本。安装包版本由桌面端维护 |
| `SCORE_TRANS_API_TOKEN` | 独立服务的随机令牌，启用鉴权时至少 32 个字符。请求使用 `Authorization: Bearer <令牌>` |
| `SCORE_TRANS_API_AUTH_DISABLED` | 测试可显式关闭鉴权，正常运行保持 `0` |
| `SCORE_TRANS_CORS_ORIGINS` | 允许的浏览器来源，按逗号分隔。开发时核对主机和端口 |
| `SCORE_TRANS_MAX_UPLOAD_FILE_BYTES` | 单文件上限，默认 268435456 字节 |
| `SCORE_TRANS_MAX_UPLOAD_REQUEST_BYTES` | 一次上传请求总上限，默认 536870912 字节 |
| `SCORE_TRANS_UPDATE_MANIFEST_URL` | 桌面主进程读取的更新清单地址覆盖，适用于镜像或隔离测试 |

`GET /health` 用于检查进程存活，无需令牌。正常的业务请求，包括文件、缩略图和事件流，都要带鉴权信息。浏览器的 CORS 预检单独处理。详见[鉴权实现](../backend/score_trans/api/auth.py)。

## 目录与持久化

| 位置 | 默认位置或内容 | 管理方式 |
| --- | --- | --- |
| Electron 用户目录 | 含 `storage-paths.json` | `SCORE_TRANS_ELECTRON_USER_DATA_DIR` 可指定绝对路径 |
| 数据根目录 | 用户主目录下的 `.score_trans` | 独立后端用 `SCORE_TRANS_DATA_DIR` |
| 数据库目录 | 数据根目录下的 `work/` | `history.db`、`settings.db`、`ai_chat.db`、`tasks.db` |
| 缓存根目录 | 默认在数据根目录的 `cache/` | 独立后端用 `SCORE_TRANS_CACHE_DIR` |
| 后端工作目录 | 默认指向缓存根目录，存放上传文件和识别输出 | `SCORE_TRANS_WORKDIR` 可指定工作位置。普通相对路径从缓存根目录解析 |

桌面端启动时读取当前目录配置，设置中也可能已有等待重启的目标目录。切换目录时使用应用内的存储设置，按提示重启后检查历史、原图及渲染页是否都能打开。数据库记录中的文件 ID 引用实际文件，只复制一个数据库无法完整恢复乐谱。备份前应退出应用，保留对应的数据、缓存及目录配置。

### 安装版目录切换

Windows 安装版以程序目录下的 `UserData` 为默认根目录，macOS 以应用同级的 `ScoreTrans/UserData` 为默认根目录。默认数据、缓存、导出分别为 `data`、`cache`、`exports`。安装版的目录配置保存在 `electron/storage-paths.json`。引擎安装目录单独管理。开发环境继续使用自己的设置。

在「设置 → 转换与导出」选择目录。默认导出目录保存在当前设置库中，保存后立即生效。数据和缓存的修改先登记，下一次启动时由独立进程执行。1.2.2 安装版选择空数据目录时复制数据库及 originals 原谱。选择已有数据时指定含 work/history.db 的根目录，不合并两份历史。恢复 1.2.1 的库还要选择原来包含 uploads 的缓存目录。参见[数据升级与恢复](storage-upgrade.md)。

从 1.1.1 升级的用户可能仍持有结构版本 12 的数据库。显式打开旧目录时支持版本 12 至 20，校验表结构后先备份再添加缺失字段，原有谱面文本保持不变。未知版本、校验失败或目标冲突时不切换。测试见 `tests/test_storage_change.py`。仅当明确停止支持这些历史库并提供独立恢复工具时再移除此升级入口。

## Audiveris、PDF 与 MIDI

安装版在「引擎与存储」中下载安装 Audiveris 及其 Java 25 运行时。源码开发时，`SCORE_TRANS_JAVA_HOME` 指向 JDK 25 根目录，Windows 下应包含 `bin/java.exe`。`SCORE_TRANS_AUDIVERIS` 用于指定识别入口。设置中已有的有效路径会参与优先选择。默认探测顺序见 [SettingsService](../backend/score_trans/services/settings/settings_service.py)。

| 变量 | 用途 |
| --- | --- |
| `SCORE_TRANS_AUDIVERIS_MAX_HEAP` | Java 堆上限，允许 `1g`、`2g`、`3g`、`4g` |
| `SCORE_TRANS_AUDIVERIS_MAX_PIXEL_COUNT` | 图像像素管理，影响缩放预算 |
| `SCORE_TRANS_AUDIVERIS_BINARIZATION_THRESHOLD` | 二值化阈值，`0` 使用自动模式 |
| `SCORE_TRANS_AUDIVERIS_AUTO_UPSCALE`、`SCORE_TRANS_AUDIVERIS_MIN_IMAGE_EDGE` | 低分辨率图像自动放大与目标长边 |
| `SCORE_TRANS_PDF_RENDER_DPI`、`SCORE_TRANS_UPLOAD_PDF_DPI` | PDF 渲染与上传拆页的分辨率。拆页设置为自动时使用上传 DPI |
| `SCORE_TRANS_MIDI_TICKS_PER_BEAT`、`SCORE_TRANS_MIDI_DEFAULT_VELOCITY` | 每四分音符的 tick 数和默认力度。示例配置为 480、80 |

高级启动参数使用 `SCORE_TRANS_AUDIVERIS_` 前缀。`STEP`、`SHEETS` 限定步骤与页范围，`FORCE`、`SAVE`、`SWAP`、`TRANSCRIBE` 控制运行选项，`CONSTANTS` 传入以分号分隔的常量，`EXTRA_ARGS` 提供额外参数。排查时一次只改一项，检查[命令构造](../backend/score_trans/services/recognize/audiveris_command.py)与实际日志。

## 模型服务

完整示例包括必需的服务配置字段。即使只运行本地转换，也要保留配置模块要求的非密钥字段。新安装时三个密钥的初值均为空。请通过本地设置配置实际密钥，避免写入仓库、工单或截图。

| 服务 | 变量前缀 | 该服务专有的常用后缀 |
| --- | --- | --- |
| 文字识别 | `SCORE_TRANS_OCR_` | `FALLBACK_MODEL`、`TIMEOUT`、`TEMPERATURE` |
| 视觉转写 | `SCORE_TRANS_AI_` | `TIMEOUT`、`TEMPERATURE`、`SYSTEM_MSG` |
| 工作台助手 | `SCORE_TRANS_ASSISTANT_` | 使用助手的独立配置与提示词 |

三组都使用 `PROVIDER`、`PROVIDER_PROFILES`、`BASE_URL`、`MODEL`、`API_KEY` 和 `MAX_TOKENS`。例如 `SCORE_TRANS_AI_MODEL` 指向视觉转写模型。视觉转写和助手优先使用所选服务配置中的 `max_tokens`，随后读取对应环境值。提示词定义见 [ai_prompt.yaml](../backend/score_trans/config/ai_prompt.yaml)。
