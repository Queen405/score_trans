"""演奏记号目录，顺序决定语法帮助和模型提示中的展示顺序。"""

from .mark_types import MarkCategory as MarkCategory, PerformanceMark as PerformanceMark
from .marks_common import COMMON_MARKS
from .marks_strings import STRINGS_MARKS
from .marks_plucked import PLUCKED_MARKS

PERFORMANCE_MARKS: tuple[PerformanceMark, ...] = (
    COMMON_MARKS + STRINGS_MARKS + PLUCKED_MARKS
)
