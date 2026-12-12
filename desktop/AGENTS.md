# AGENTS.md — Desktop (Electron + Vue 3)

## Stack

- **Electron 43** + **Vue 3.5** (Composition API, `<script setup>`) + **TypeScript**
- **Pinia** (Composition API style `defineStore`) + **Naive UI** + **@vicons/ionicons5**
- **electron-vite** 构建，**electron-builder** 打包（Windows x64 和 macOS arm64）
- **pnpm** 包管理

## Directory Structure

```
desktop/src/
  main/               Electron 主进程
    index.ts           窗口创建、IPC handler、app 生命周期
    backend.ts         BackendProcess：启动 FastAPI 后端（开发用 uvicorn，生产用 exe）
  shared/ipc.ts       主进程、预加载和渲染端共享的通道与数据类型
  preload/
    index.ts           contextBridge 暴露 window.api（最小化/最大化/关闭、获取后端 URL、选择目录）
  renderer/src/
    main.ts            createApp + Pinia（无 Naive UI 全局注册，组件按需 import）
    App.vue            根组件：自定义标题栏、侧边栏导航、日志抽屉
    api/               按模块封装的 fetch 客户端（client.ts, convert.ts, pipeline.ts, render.ts, export.ts, ai.ts, history.ts, settings.ts）
    stores/            Pinia stores（workspace.ts, settings.ts, assistant.ts, log.ts）
    views/             页面组件（RecognizeView, ConvertView, SyntaxView, SettingsView）
    components/        通用组件（FileUploader, JianpuEditor, PublicationPreview, OriginalPreview, LogPanel, JianpuPlayer, SyntaxDiagnosticPanel）
    models/openapi.ts  从 FastAPI OpenAPI 自动生成的原始类型（不要手工编辑）
    models/contracts.ts 后端契约的语义化类型别名
    models/types.ts    重导出后端契约，并保留少量纯前端类型
    composables/       可复用组合函数
    utils/             工具函数（ocrText.ts 等）
```

## Key Patterns

### Naive UI 组件导入
**Naive UI 不做全局注册**，每个 `.vue` 文件按需 import：
```ts
import { NButton, NIcon, NCode, NInputNumber, useMessage } from 'naive-ui'
```
添加新页面时，务必在 `<script setup>` 中 import 所有用到的 Naive UI 组件。

### API 调用
- 统一通过 `api/` 目录下的封装函数，不要直接 `fetch`
- `api/client.ts` 提供 `apiFetch<T>()`、`authenticatedFetch()`、`fetchFileBlob()`、`uploadFile()`
- `getFileURL()` 只构造内部地址，不能直接交给 `<img>`、`<iframe>`、`Image` 或原生 `fetch`；媒体必须先通过 `fetchFileBlob()` 获取，再使用可回收的 object URL
- 异步 API wrapper 返回 `ApiResult<T>`（`{ data, error }`），wrapper 本身不得抛异常
- 页面和 Store 可在现有 `try/catch` 工作流边界使用 `requireData()` 解包，再通过 Naive UI `useMessage()` 展示错误
- Electron 从 `window.api.getBackendConnection()` 获取进程内 URL/token；独立开发浏览器使用匹配的 `VITE_BACKEND_URL` / `VITE_BACKEND_TOKEN`
- 修改 Pydantic 请求/响应模型后运行 `pnpm generate:api-types`；CI 使用 `pnpm check:api-types` 检测契约漂移

### Pinia Store 约定

- `workspace.ts` 对外提供工作台操作。`workspacePages.ts` 持有源页，`workspaceBatches.ts` 持有批次。当前页字段从源页派生，禁止维护第二份当前页副本。
- `settings.ts` 处理加载和 `applyDraft()`。`settingsStorage.ts` 区分已生效和待重启的目录。`settingsDraft.ts` 负责草稿转换。
- `useWorkspaceCommands`、`useDocumentEditing`、`useMeasureJournal` 分别控制保存、编辑同步和小节记录。局部确认与重开沿用现有版面。交互预览必须保留可显示的小节和错误定位。
- `useRecognition` 管理提交与恢复。按 `result.kind` 校验任务类型。并发识别的结果仍按源页次序转换。

### 页面导航

`composables/app/useAppNavigation.ts` 管理当前页、设置草稿和关闭请求。`App.vue` 使用 `activeTab` 和 `v-show` 切换识别、工作台、语法及设置。切换到其他页时，助手和后台任务继续运行。

### IPC 通信

`src/shared/ipc.ts` 约束通道、参数和返回类型。主进程校验外部 URL、路径、导出内容与关闭请求。预加载脚本通过 `contextBridge` 只暴露 `window.api`。渲染进程不直接调用 Electron。

## Adding a New View

1. 在 `views/` 创建 `XxxView.vue`，使用 `<script setup lang="ts">`
2. 在 `views/` 中按需 import Naive UI 组件（不要依赖全局注册）
3. 在 `App.vue` 的 `navItems` 数组中添加导航项，同步更新 `composables/app/useAppNavigation.ts` 中的 `AppTab` 类型
4. 如果需要后端 API，在 `api/` 下添加封装函数
5. 如果需要持久状态，在 `stores/` 下创建 Pinia store

## Common Pitfalls

- 模板内使用的 Naive UI 组件应在同一组件显式导入，特别注意拆分模板后的短横线标签。
- **窗口控制**：`frame: false` 自定义标题栏，`window.api.minimizeWindow()` 等通过 IPC 调用。
- **主题**：跟随系统 `prefers-color-scheme`，通过 `prefersDark` ref 切换 `theme-dark` / `theme-light` class。

## Build & Run

```bash
# 开发（需先启动后端）
cd desktop
pnpm dev

# 构建
pnpm build

# Lint
pnpm lint

# 类型检查
pnpm typecheck

# 前端纯函数/状态工具测试
pnpm test:utils

# 验证实际渲染页面和 Electron 文件缓存
pnpm build
pnpm test:workspace
pnpm test:file-cache

# 生成或校验后端 API 契约
pnpm generate:api-types
pnpm check:api-types
```

`pnpm test:utils` 自动发现顶层 `scripts/test-*.mjs`。优先用 `scripts/lib/load-source.mjs` 装载真实模块。`test:workspace` 在 Edge 中连接临时后端，覆盖局部编辑、保存、重开和主动重排。安装包冒烟与联网发布验证另行执行。

新语法要同时检查编辑器、双语帮助、独立官网、AI 助手、视觉转写、QQ Bot 和项目手册。详见 [模块维护指南](../docs/refactoring-plan.md)。

## Release / 发版流程

发布流程见根目录 `RELEASE.md`，打包细节见 `docs/packaging.md`。

- 新客户端从腾讯云 COS（`score-trans-1320022301.cos.ap-beijing.myqcloud.com`）的 `download/latest.json` 获取更新信息，默认地址位于 `src/main/updater.ts`。
- `desktop/latest.json` 是发布输入，必须与 `package.json` 保持 `x.y.z` 版本一致；其中 `url` 字段应指向 COS 安装包直链。
- `tools/release.py` 生成并校验不可变草稿快照、上传验证 COS 安装包、公开归档，最后按版本顺序推广更新清单。GitHub 和 COS 使用同一份清单。
- 发布失败后从默认分支手动运行 Package and release，选择 `resume` 和原 tag；恢复复用原产物，不覆盖公开资产。`pnpm upload:cos` 默认仅上传版本化安装包，清单只能由串行发布任务推广。
- `pnpm test:release-tools` 使用模拟 COS 验证上传、失败恢复和版本保护；不得用生产更新清单演练故障。
- `SCORE_TRANS_ELECTRON_USER_DATA_DIR` 必须为绝对路径，可用于隔离 Electron 用户目录；业务数据目录仍来自 storage-paths.json。
- 工作分支中的 manifest 不用于新客户端的更新通知，避免提前公布未完成构建。
- 可用 `SCORE_TRANS_UPDATE_MANIFEST_URL` 配置镜像或本地测试地址。
- 更新检查继续使用主进程异步 IPC；连接失败不阻塞应用，不引入同步网络调用。
