"""词元只携带文档内累计小节号，用于解析失败时定位错误。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ...notation.jianpu_tokens import multi_rest_count
from ..notation_types import _ENDING_CLOSE_TOKENS, _ENDING_OPEN_PATTERN


@dataclass(slots=True)
class MeasureCursor:
    current_measure: int = 1
    pending_repeat: int = 1
    saw_token_since_bar: bool = False
    skip_empty: bool = False
    repeat_applied_backward: bool = False
    after_repeat_start: bool = False
    has_measures: bool = False

    def advance(self, raw_token: str) -> None:
        if raw_token.startswith("|*"):
            self.current_measure += multi_rest_count(raw_token) or 1
            self.pending_repeat = 1
            self.has_measures = True
            self.saw_token_since_bar = self.skip_empty = self.after_repeat_start = (
                self.repeat_applied_backward
            ) = False
        elif raw_token in {"|", "||", "|:", ":|"}:
            self._advance_bar(raw_token)
        elif re.fullmatch(r"\*\d+", raw_token):
            repeat_n = max(1, int(raw_token[1:]))
            if (
                not self.saw_token_since_bar
                and self.has_measures
                and not self.after_repeat_start
            ):
                # backward：覆盖上一小节的反复次数（扩展占号，不新增小节）。
                self.current_measure += repeat_n - 1
                self.repeat_applied_backward = True
            else:
                self.pending_repeat = repeat_n
        elif (
            _ENDING_OPEN_PATTERN.fullmatch(raw_token)
            or raw_token in _ENDING_CLOSE_TOKENS
        ):
            # 房子标记不占小节内容（对齐主解析：:| 之后 {1.} | 的空小节同样被吞并）。
            pass
        else:
            self.saw_token_since_bar = True

    def _advance_bar(self, raw_token: str) -> None:
        # 对齐 flush_measure：有内容才推进 pending_repeat 个号；空小节按规则吞并。
        if self.saw_token_since_bar:
            self.current_measure += self.pending_repeat
            self.has_measures = True
            self.after_repeat_start = False
        elif self.repeat_applied_backward:
            # backward *N 之后的空小节被吞掉，不再推进。
            self.repeat_applied_backward = False
        elif raw_token in {"|", "||"} and not self.skip_empty:
            # 非 :| 之后的空小节保留为整小节休止，占 1 个号。
            self.current_measure += 1
            self.has_measures = True
            self.after_repeat_start = False
        # |: / :| 自身的空 flush 不产生小节。
        self.pending_repeat = 1
        self.saw_token_since_bar = False
        if raw_token == "|:":
            self.after_repeat_start = True
            self.skip_empty = False
        elif raw_token == ":|":
            self.skip_empty = True
        else:
            self.skip_empty = False
