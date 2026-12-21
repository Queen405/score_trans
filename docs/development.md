# 从源码运行 Score Trans

[文档目录](README.md) · [配置与存储](environment.md) · [回归检查](maintenance.md)

只想使用应用时，请直接[安装桌面版](../README.md)。本页命令默认在主仓库根目录、Windows Git Bash 中执行。macOS 将 `.venv/Scripts/python.exe` 换为 `.venv/bin/python`，并使用本机的临时目录和 JDK 路径。

## 1. 准备工具

| 工具 | 本项目使用方式 | 依据 |
| --- | --- | --- |
| Python 与 uv | Python 最低 3.11，建议与 CI 一样使用 3.13。根目录使用独立 `.venv` | [Python 项目配置](../pyproject.toml)和 [CI](../.github/workflows/ci.yml) |
| Node.js 与 pnpm | 使用 Node.js 22 系列。pnpm 版本以 `packageManager` 为准 | [桌面端包配置](../desktop/package.json) |
| JDK 25 | 从源码运行 Audiveris 需要。手工简谱和纯文本测试可先独立验证 | [识别命令](../backend/score_trans/services/recognize/audiveris_command.py) |
| Edge | Windows 工作台流程使用无头浏览器与临时后端 | [端到端测试](../desktop/scripts/workspace-smoke.mjs) |

## 2. 安装已锁定的依赖

```bash
uv sync --python 3.13 --extra test --locked
(cd desktop && pnpm install --frozen-lockfile)
```

后端源码位于 `backend/`。开发时始终使用当前检出的虚拟环境。多个工作树可以分别安装依赖和配置。

## 3. 准备配置

下面的命令只在根目录和配置目录均没有 `.env` 时创建根目录文件。它复制示例中的必需字段，生成独立后端的临时开发令牌，并清空模型密钥占位值。已有配置请对照[配置参考](environment.md)自行核对。不要把 `.env` 提交到仓库。

```bash
.venv/Scripts/python.exe - <<'PY'
from pathlib import Path
from secrets import token_urlsafe

config = Path("backend/score_trans/config")
target = Path(".env")
if target.exists() or (config / ".env").exists():
    print("已有本地配置，保留原文件")
else:
    rows = []
    for line in (config / "env.example").read_text(encoding="utf-8").splitlines():
        key = line.partition("=")[0]
        if key == "SCORE_TRANS_API_TOKEN":
            line = key + "=" + token_urlsafe(32)
        elif key.startswith("SCORE_TRANS_") and key.endswith("_API_KEY"):
            line = key + "="
        rows.append(line)
    with target.open("x", encoding="utf-8") as stream:
        stream.write("\n".join(rows) + "\n")
PY
```

本地 OMR 还需要把 `SCORE_TRANS_JAVA_HOME` 指向 JDK 25 根目录。请将示例路径换为本机位置。

```bash
export SCORE_TRANS_JAVA_HOME="E:/ENV/JAVA/JDK25"
"$SCORE_TRANS_JAVA_HOME/bin/java.exe" -version
```

首次使用仓库中的 Audiveris 构建入口时，需为 Gradle 准备依赖。只检查简谱编辑和排版时可以跳过 OMR。

## 4. 启动桌面端

```bash
(cd desktop && pnpm dev)
```

Electron 从工作树的 `.venv` 启动 FastAPI，选择本地端口并向渲染进程提供连接信息。正常情况下只需这一条启动命令。进入「工作台」，用[首页两小节](../README.md)确认编辑、预览和试听可用。

**多工作树隔离**

不同工作树仍可能使用同一份应用数据。需要隔离时，优先运行下面的独立后端或工作台自动化测试。仅改变 Electron 用户目录并不会自动改变默认业务数据目录。

## 5. 单独验证后端

以下示例在一个终端中启动独立后端。它将数据和缓存放进新的临时目录，不使用日常历史库。先完成第 3 步并确认配置文件中的必需字段齐全。

```bash
mkdir -p D:/tmp/score_trans/experiments
work="$(mktemp -d D:/tmp/score_trans/experiments/api-XXXXXXXX)"
export SCORE_TRANS_DATA_DIR="$work/data"
export SCORE_TRANS_CACHE_DIR="$work/cache"
export SCORE_TRANS_WORKDIR="$work/cache"
export PYTHONPATH=backend
export SCORE_TRANS_API_AUTH_DISABLED=0
export SCORE_TRANS_API_TOKEN="$(.venv/Scripts/python.exe -c 'import secrets; print(secrets.token_urlsafe(32))')"
.venv/Scripts/python.exe -m uvicorn score_trans.api.app:create_app --factory --host 127.0.0.1 --port 19200
```

另开终端执行 `curl --fail http://127.0.0.1:19200/health`，应返回 `{"status":"ok"}`。其他业务请求需要同一进程的令牌。独立浏览器调试时，将 `VITE_BACKEND_URL` 和 `VITE_BACKEND_TOKEN` 设为对应地址和令牌，再启动渲染端。退出调试用 Ctrl+C。

## 6. 提交前检查

先在根目录运行 `.venv/Scripts/python.exe -B tools/check.py --changed`，范围和 Hook 配置见[统一检查](code-review.md)。下列命令用于单独排查。每次 pytest 运行使用新目录，避免重用其他工作树的测试目录。测试依赖中的 Ruff 版本与[质量工作流](../.github/workflows/ci.yml)一致。

```bash
mkdir -p D:/tmp/score_trans/tests
base="$(mktemp -d D:/tmp/score_trans/tests/pytest-XXXXXXXX)"
.venv/Scripts/python.exe -m pytest --basetemp="$base/run"
uvx ruff@0.16.4 check backend tests tools build-app.py
uvx ruff@0.16.4 format --check backend tests tools build-app.py
```

桌面端检查在 `desktop/` 中执行。两个依赖构建结果的测试放在 `pnpm build` 之后。

```bash
cd desktop
pnpm lint
pnpm check:api-types
pnpm typecheck
pnpm test:release-tools
pnpm test:utils
pnpm build
pnpm test:file-cache
pnpm test:workspace
```

修改了 API 输入或输出时，先在 `desktop/` 运行 `pnpm generate:api-types` 并检查生成差异。`pnpm check:api-types` 用于验证生成类型与当前后端契约一致。按功能选择的回归用例见[维护与回归指南](maintenance.md)。
