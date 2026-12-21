"""外部程序流式输出与同步输出的错误契约必须一致。"""

from __future__ import annotations

import sys

import pytest
from score_trans.models.common.errors import ExternalToolError
from score_trans.services.recognize.process import _run


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("exit_code", [0, 7])
def test_process_captures_both_streams(streaming: bool, exit_code: int) -> None:
    script = (
        "import sys; print('音符'); print('诊断', file=sys.stderr); "
        f"sys.exit({exit_code})"
    )
    command = [sys.executable, "-X", "utf8", "-c", script]
    lines: list[str] = []
    callback = lines.append if streaming else None
    if exit_code:
        with pytest.raises(ExternalToolError) as caught:
            _run(command, on_line=callback)
        result = caught.value
        assert "诊断" not in str(result)
    else:
        result = _run(command, on_line=callback)
    assert result.stdout == "音符\n"
    assert result.stderr == "诊断\n"
    assert lines == (["音符"] if streaming else [])
