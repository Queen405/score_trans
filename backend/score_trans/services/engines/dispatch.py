from __future__ import annotations
from pathlib import Path
from dataclasses import replace
import sys
from ...models.settings.config import ToolConfig
from ...models.common.errors import ExternalToolError
from ...models.tasks.entities import OmrObserver
from ..recognize.copista import worker, command
from ..recognize.audiveris_service import AudiverisService
from .registry import acquire, parts, default_engine


def recognize(
    audiveris: AudiverisService,
    source: str | Path,
    out: str | Path,
    config: ToolConfig,
    *,
    observer: OmrObserver | None = None,
) -> Path:
    key = config.omr_engine or default_engine()
    with acquire(key) as release:
        if release:
            components = parts(release, key)
            if key != "audiveris":
                return worker.recognize(
                    command(components),
                    Path(source),
                    Path(out),
                    release.version,
                    observer,
                    config=config,
                )
            config = replace(
                config,
                audiveris_path=str(components["core"] / "lib/audiveris.jar"),
                java_home=str(components["java"]),
            )
        elif key != "audiveris" or getattr(sys, "frozen", False):
            raise ExternalToolError(f"请先安装识别引擎 {key}")
        kwargs = {"observer": observer} if observer else {}
        return audiveris.recognize(source, out, config, **kwargs)
