"""Desktop maintenance commands run outside the request loop."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from ..services.storage.backups import create_backup
from ..services.storage.guard import protect
from ..services.storage.relocation import apply_change, switch_library

ACTION = os.getenv("SCORE_TRANS_MAINTENANCE", "")
VERSION = os.getenv("SCORE_TRANS_APP_VERSION", "")


def relocate(config: str) -> None:
    file = Path(config)
    if not ACTION:
        apply_change(file)
        return
    current = json.loads(file.read_bytes())
    if ACTION == "manual":
        create_backup(current, VERSION, "manual")
        return
    if ACTION == "switch":
        switch_library(file, current, VERSION)
        return
    missing = protect(current, VERSION, current.get("restore", ""))
    print(json.dumps({"missing": missing}))


if __name__ == "__main__":
    relocate(sys.argv[1])
