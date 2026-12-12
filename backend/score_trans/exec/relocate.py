"""启动前执行已确认的存储目录变更，完成后退出。"""

from __future__ import annotations

import sys
from pathlib import Path

from ..services.storage.relocation import apply_change


def relocate(config: str) -> None:
    apply_change(Path(config))


if __name__ == "__main__":
    relocate(sys.argv[1])
