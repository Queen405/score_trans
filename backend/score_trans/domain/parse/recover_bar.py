"""为错误小节保留边界与原文坐标，供预览回到对应位置。"""

from __future__ import annotations

from fractions import Fraction

from .finish_measure import flush_measure
from .notation_types import (
    _Token,
)
from .score_state import ScoreState, remember_measure_token


def recover_measure(state: ScoreState, boundary: _Token | None) -> None:
    """已出错的整小节只留下一个有来源范围的占位。"""
    state.errors.connections_uncertain = True
    for event, slide_start, direction in state.errors.slide_undo:
        event.slide_start = slide_start
        event.slide_direction = direction
    state.errors.slide_undo.clear()
    state.bar.events = []
    state.bar.blocks = []
    state.bar.lane = 1
    state.bar.events_in_current_lane = 0
    state.bar.cursor = Fraction(0)
    state.pending.dynamic = None
    state.pending.articulations.clear()
    state.pending.ornaments.clear()
    state.pending.technical.clear()
    state.pending.grace.clear()
    state.pending.grace_token = None
    state.pending.trill_start = False
    state.pending.trill_stop = False
    state.pending.trill_token = None
    state.pending.slide = False
    state.pending.slide_token = None
    state.links.open_slur_by_lane.clear()
    state.links.open_tie_by_lane.clear()
    state.links.last_pitched_by_lane.clear()
    state.repeat.repeat_applied_backward = False
    flush_measure(state, preserve_empty=True, boundary_token=boundary)
    state.errors.discarding = False


def recover_boundary(state: ScoreState, token: _Token, token_index: int) -> None:
    raw = token.value
    recover_measure(state, token)
    if raw == "|:":
        state.repeat.next_repeat_start = True
        state.repeat.used_ending_numbers.clear()
        remember_measure_token(state, token)
    elif raw == ":|":
        state.score.measures[-1].repeat_end = True
        if state.repeat.open_ending is not None:
            # 镜像正常路径：:| 闭合跨遮蔽区开着的房子。
            state.score.measures[-1].ending_stop = state.repeat.open_ending
            state.repeat.open_ending = None
            state.repeat.auto_closed_ending_index = token_index
        state.repeat.skip_empty_bar_after_repeat_end = True
