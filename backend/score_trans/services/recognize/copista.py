"""One serialized ONNX worker per backend. No inference libraries in the app process."""

from __future__ import annotations
import atexit
import json
import os
from pathlib import Path
from queue import Queue, Empty
import subprocess
import sys
import threading
from ...models.common.errors import ExternalToolError
from ...models.common.messages import msg
from ...models.settings.config import ToolConfig
from ...models.tasks.entities import OmrObservation, OmrObserver


def command(parts: dict[str, Path]) -> list[str]:
    python = parts["python"] / (
        "python.exe" if sys.platform == "win32" else "bin/python3"
    )
    return [
        str(python),
        "-I",
        "-B",
        "-u",
        str(parts["core"] / "worker.py"),
        str(parts["models"]),
        str(parts["common"]),
        str(parts["ort"]),
        str(parts.get("cuda", "")),
    ]


def _read(proc: subprocess.Popen[str], messages: Queue[str]) -> None:
    if proc.stdout:
        for line in proc.stdout:
            messages.put(line)
    messages.put("")


class Worker:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.process: subprocess.Popen[str] | None = None
        self.timer: threading.Timer | None = None
        self.supports_floor = False
        self.supports_settings = False
        self.messages: Queue[str] = Queue()

    def _stop(self) -> None:
        if self.timer:
            self.timer.cancel()
        if self.process:
            self.process.kill()
            self.process.wait()
            self.process = None

    def close(self) -> None:
        with self.lock:
            self._stop()

    def _start(self, args: list[str], out: Path) -> None:
        self._stop()
        self.messages = Queue()
        with (out / "worker.log").open("wb") as log:
            proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
                encoding="utf8",
                cwd=out,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env={
                    k: v
                    for k, v in os.environ.items()
                    if not k.startswith(("SCORE_TRANS_", "PYTHON"))
                },
            )
        self.process = proc
        threading.Thread(target=_read, args=(proc, self.messages), daemon=True).start()

    def _event(self, timeout: int) -> dict:
        line = self.messages.get(timeout=timeout)
        if not line:
            raise ExternalToolError("Copista 进程退出，请检查引擎安装和运行日志")
        event = json.loads(line)
        if "error" in event:
            raise ExternalToolError(f"Copista: {event['error']}")
        return event

    def _ready(self, timeout: int, observer: OmrObserver | None) -> None:
        event = self._event(timeout)
        if event.get("stage") != "ready":
            raise ExternalToolError("Copista 启动握手失败")
        self.supports_floor = event.get("candidate_floor", False)
        self.supports_settings = event.get("settings", False)
        if observer:
            observer(OmrObservation("ready", msg("progress.copista.ready"), None, 16))

    def _validate_options(self, options: ToolConfig) -> None:
        if (
            options.copista_candidates
            and options.copista_candidate_floor != 1
            and not self.supports_floor
        ):
            raise ExternalToolError("请更新 Copista 引擎以调整候选阈值")
        if not self.supports_settings and (
            options.copista_confidence != 5
            or options.copista_candidates
            or options.copista_attention
        ):
            raise ExternalToolError("请更新 Copista 引擎以使用识别设置")

    def _receive(self, out: Path, observer: OmrObserver | None, timeout: int) -> None:
        while (stage := self._event(timeout)["stage"]) != "done":
            progress = {
                "detect": 24,
                "refine": 32,
                "context": 38,
                "final": 44,
            }[stage]
            if observer:
                image = out / (stage + ".png")
                observer(
                    OmrObservation(
                        stage,
                        msg(f"progress.copista.{stage}"),
                        image if image.is_file() else None,
                        progress,
                    )
                )

    def recognize(
        self,
        args: list[str],
        source: Path,
        out: Path,
        version: str,
        observer: OmrObserver | None,
        timeout: int = 120,
        *,
        config: ToolConfig | None = None,
    ) -> Path:
        options = config or ToolConfig()
        out.mkdir(parents=True, exist_ok=True)
        with self.lock:
            if self.timer:
                self.timer.cancel()
            try:
                if (
                    not self.process
                    or self.process.args != args
                    or self.process.poll() is not None
                ):
                    self._start(args, out)
                    self._ready(timeout, observer)
                self._validate_options(options)
                if self.process is None or self.process.stdin is None:
                    raise ExternalToolError("Copista 启动失败")
                self.process.stdin.write(
                    json.dumps(
                        dict(
                            input=str(source.resolve()),
                            directory=str(out.resolve()),
                            version=version,
                            confidence=options.copista_confidence,
                            candidate_floor=options.copista_candidate_floor,
                            candidates=options.copista_candidates,
                            attention=options.copista_attention,
                        )
                    )
                    + "\n"
                )
                self.process.stdin.flush()
                self._receive(out, observer, timeout)
            except (OSError, ValueError, Empty) as exc:
                self._stop()
                raise ExternalToolError(f"Copista: {exc or 'timeout'}") from exc
            except Exception:
                self._stop()
                raise
            self.timer = threading.Timer(300, self.close)
            self.timer.daemon = True
            self.timer.start()
        return out / "score.musicxml"


worker = Worker()
atexit.register(worker.close)
