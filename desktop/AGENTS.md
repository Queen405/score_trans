# Score Trans 桌面端开发约定

[文档目录](../docs/README.md) · [开发环境](../docs/development.md) · [架构](../docs/architecture.md) · [回归指南](../docs/maintenance.md)

适用于 `desktop/`。以下源码路径相对本目录。命令使用 Git Bash，Python 后端使用主仓库的 `.venv`。依赖与版本以 [package.json](package.json) 和 [pnpm-lock.yaml](pnpm-lock.yaml) 为准。

## 职责与入口

先读[完成条件](../docs/code-review.md)和[开发规范](../docs/coding-standards.md)。在仓库根目录执行统一检查。新增功能先找现有页面、组合函数与状态持有者，避免用第二份可写状态同步当前源页。

| 位置 | 职责 |
| --- | --- |
| [主进程](src/main/) | 窗口、后端启动与停止、目录配置、文件系统、更新检查 |
| [IPC](src/shared/ipc.ts) 与[预加载](src/preload/index.ts) | 定义通道与类型，经 `contextBridge` 暴露 `window.api` |
| [应用根组件](src/renderer/src/App.vue) | 组装标题栏、导航、视图、日志与助手 |
| [页面](src/renderer/src/views/) 与[组件](src/renderer/src/components/) | 展示和用户交互 |
| [组合函数](src/renderer/src/composables/) | 管理操作时序、请求取消、监听、计时器与资源释放 |
| [状态](src/renderer/src/stores/) | 工作区、批次、源页、设置和跨组件共享状态 |
| [API](src/renderer/src/api/) 与[模型](src/renderer/src/models/) | 封装本地请求，提供生成类型与业务类型 |
| [工具函数](src/renderer/src/utils/) | 文本、小节、时值、定位等可独立验证的计算 |

## 视图和应用生命周期

- 使用 Vue 3 Composition API、`<script setup lang="ts">`、Pinia 和 Naive UI。每个组件显式导入自己模板使用的 Naive UI 组件。拆分模板后也要核对短横线标签对应的导入。
- 新页面放入 `src/renderer/src/views/`，同步修改 `App.vue` 的 `navItems` 和[导航控制](src/renderer/src/composables/app/useAppNavigation.ts)中的 `AppTab`。保留设置草稿、待提交编辑和关闭前保存流程。
- 切页使用 `v-show` 保持工作台、助手和后台任务的状态。系统配色、窗口控制和退出请求由 [app 组合函数](src/renderer/src/composables/app/)分别管理。
- 自定义标题栏经 `window.api` 调用窗口操作。新增系统能力时同步修改 IPC 类型、预加载和主进程处理器。主进程校验外部地址、文件路径和请求参数。渲染进程不直接访问 Electron 或 Node 文件系统。

## 请求与异常

- 每个公开请求只绑定一个接口。声明参数、返回类型、地址和取消信号。不要在 API 中创建任务会话、维护保存队列、修改 Store、操作 DOM 或调用提示组件。
- 鉴权、传输错误、流式分帧和连接级超时属于通信基础设施。任务重试、先后顺序、取消单个订阅者和结果应用由控制层负责。共享连接不能因单个页面卸载而中断其他等待者。
- 组件只保留展示和局部交互。异步流程放到组合函数或负责该状态的 Store。工具函数通过参数接收数据和依赖，不直接导入业务 Store。类型依赖使用 `import type`。

- 业务请求通过 `src/renderer/src/api/` 中的类型化封装。复用 [client.ts](src/renderer/src/api/client.ts) 的鉴权、上传和媒体请求。封装返回 `ApiResult<T>`，用 `data` 与 `error` 表达结果，不直接向调用方抛出请求异常。
- 组件、组合函数和 store 可在已有的 `try/catch` 边界使用 `requireData`。通过 `useMessage()` 展示用户可理解的错误，保留必要的日志。异步操作明确维护加载和失败状态。
- `getFileURL` 只构造地址。图片与 iframe 等媒体先通过鉴权接口取 Blob，再创建对象 URL。换源和卸载时释放旧 URL、取消请求并检查迟到的异步结果。
- Electron 从 `window.api.getBackendConnection()` 提供地址和令牌。独立浏览器调试才使用配套的 `VITE_BACKEND_URL` 与 `VITE_BACKEND_TOKEN`。
- 修改后端请求或响应后运行 `pnpm generate:api-types`。不要手改 `models/openapi.ts`。由 `contracts.ts`、`types.ts` 提供业务别名与前端专用类型。

运行日志保存消息键、参数和已脱敏的技术详情，在显示和复制时按当前语言格式化。界面消息使用 `notice`、`errorNotice` 和 `present`。后端词条见 [messages.json](src/renderer/src/i18n/messages.json)。完整约定见[架构文档](../docs/architecture.md)。

## 工作区和编辑

- `workspace.ts` 提供工作台操作，`workspacePages.ts` 管理源页，`workspaceBatches.ts` 管理批次。从当前源页派生显示字段，避免复制当前页到另一份可写状态。
- `useRecognition` 负责提交和恢复任务。按 `result.kind` 区分识别结果，用源页顺序组织多页转换。用户在请求期间修改正文后，旧响应不能覆盖修改。
- `useDocumentEditing` 同步正文，`useMeasureJournal` 保存局部修改，`useWorkspaceCommands` 协调保存。局部确认、保存和重开沿用既有版面。主动重渲染才重新分页。交互预览要保留可用小节和错误定位。
- `settings.ts` 处理加载和草稿提交，`settingsDraft.ts` 转换草稿，`settingsStorage.ts` 区分使用中的目录与等待重启的目录。
- 简谱语法变化须同步解析器、写出、编辑器、项目文档、双语帮助、官网、助手、视觉转写和 QQ Bot。逐项按[维护指南](../docs/maintenance.md)检查。

## 开发与检查

完成[仓库初始化](../docs/development.md)后，在 `desktop/` 运行 `pnpm dev`。Electron 自动启动后端。工作树需具备项目虚拟环境和完整开发配置。

```bash
pnpm lint
pnpm typecheck
pnpm check:api-types
pnpm test:utils
pnpm test:release-tools
pnpm build
pnpm test:file-cache
pnpm test:workspace
```

[工具测试入口](scripts/run-unit-tests.mjs)发现顶层 `scripts/test-*.mjs`，其中发布、文件缓存和真实 COS 测试有独立执行条件。优先用[源模块加载器](scripts/lib/load-source.mjs)测试真实逻辑。工作台测试用 Edge 与临时后端验证编辑、保存、重开和重渲染。

## 打包与更新

[更新检查](src/main/updater.ts)在主进程异步读取远端清单，失败时保持应用可用。`latest.json` 是构建输入。版本必须与 `package.json` 和发布标签一致。`pnpm upload:cos` 只处理版本化安装包，生产清单由串行发布任务更新。演练使用模拟 COS。恢复方式与凭据边界见[发布手册](../RELEASE.md)。
