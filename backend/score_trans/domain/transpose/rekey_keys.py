"""按小节追踪当前生效的调号，配对编辑前后的调号区间。"""

from __future__ import annotations

from .rekey_pitch import (
    _DEFAULT_KEY,
    _KEY_TOKEN,
    _is_lyric_or_text_line,
    _strip_inline_comment,
)


class _KeyToken:
    """文本中一个调号 token 的位置与取值。"""

    __slots__ = ("line", "start", "end", "key")

    def __init__(self, line: int, start: int, end: int, key: str) -> None:
        self.line = line
        self.start = start
        self.end = end
        self.key = key


class _Segment:
    """一段需要转调的区间：[起点, 终点) 以及新旧调号。"""

    __slots__ = ("start_line", "start_col", "end_line", "end_col", "old_key", "new_key")

    def __init__(
        self,
        start_line: int,
        start_col: int,
        end_line: int,
        end_col: int,
        old_key: str,
        new_key: str,
    ) -> None:
        self.start_line = start_line
        self.start_col = start_col
        self.end_line = end_line
        self.end_col = end_col
        self.old_key = old_key
        self.new_key = new_key


def _find_key_tokens(text: str) -> list[_KeyToken]:
    """返回所有调号 token（已归一化行尾的文本）。

    调号须是独立 token（前后为行首/空白/小节线），因此能识别独占一行的 1=G
    与紧跟 | 之后的 1=G。行内注释与歌词/文本行中的 1=X 字样不算调号。
    """
    tokens: list[_KeyToken] = []
    for line_index, raw_line in enumerate(text.split("\n")):
        line = _strip_inline_comment(raw_line)
        if _is_lyric_or_text_line(line):
            continue
        for match in _KEY_TOKEN.finditer(line):
            start, end = match.start(), match.end()
            prev_ok = start == 0 or line[start - 1] in " \t|"
            next_ok = end == len(line) or line[end] in " \t|"
            if prev_ok and next_ok:
                tokens.append(_KeyToken(line_index, start, end, match.group(1)))
    return tokens


def _governing_key_map(normalized: str) -> tuple[list[str], list[list[str]]]:
    """剥掉调号 token，返回 (剩余各行文本, 各行每个剩余字符的管辖调)。

    顺序扫描等价于解析器的 current_key 状态机(parse/jianpu_text.py:769,977)：
    遇到调号就换调，其后每个音符都受它管辖，直到下一个调号。文本开头到第一个
    调号之间用 _DEFAULT_KEY。

    剥离规则：去掉调号 token 本身，以及紧跟其后的一个空格(若有)。吞掉这个空格是
    必需的——否则「| 1=D 5 6」与「| 5 6」剥完剩下的内容不等长，纯调号编辑的门控
    会误判。换行不剥，独占一行的调号剥完留下空行，由调用方只比对非空行来忽略。
    """
    masked_lines: list[str] = []
    key_lines: list[list[str]] = []
    current = _DEFAULT_KEY
    for line in normalized.split("\n"):
        pieces: list[str] = []
        keys: list[str] = []
        cursor = 0
        for token in _find_key_tokens(line):
            pieces.append(line[cursor : token.start])
            keys.extend([current] * (token.start - cursor))
            current = token.key
            cursor = token.end
            if cursor < len(line) and line[cursor] == " ":
                cursor += 1
        pieces.append(line[cursor:])
        keys.extend([current] * (len(line) - cursor))
        masked_lines.append("".join(pieces))
        key_lines.append(keys)
    return masked_lines, key_lines


def _content_columns(line: str) -> list[int]:
    """Map content characters while excluding key tokens and visual whitespace."""
    skipped: set[int] = set()
    for token in _find_key_tokens(line):
        skipped.update(range(token.start, token.end))
        if token.end < len(line) and line[token.end] == " ":
            skipped.add(token.end)
    return [
        index
        for index, character in enumerate(line)
        if index not in skipped and not character.isspace()
    ]


def _changed_segments(
    old_tokens: list[_KeyToken],
    new_tokens: list[_KeyToken],
    text: str,
) -> tuple[list[_Segment], bool]:
    """比对新旧调号序列，返回 (需转调的区间, 调号序列是否被改动过)。

    按 LCS 对齐而非下标配对：在中途插入调号时，下标配对会把「插入位置之后的
    段落」误判为原属后一个调号，用错旧调。

    第二个返回值用于区分「调号根本没变」与「调号变了但定不出区间」（删除调号、
    或插入调号时旧文本尚无生效调号）。两者都产出空区间，但只有后者需要提示用户。
    """
    line_lengths = [len(line) for line in text.split("\n")]
    segments: list[_Segment] = []
    saw_key_edit = False
    # 走查对齐结果时记录「旧文本中此刻生效的调号」，用于新增调号的旧调来源。
    effective_old_key = ""
    for operation, old_index, new_index in _align_keys(
        [token.key for token in old_tokens], [token.key for token in new_tokens]
    ):
        if operation == "equal":
            effective_old_key = old_tokens[old_index].key
            continue
        saw_key_edit = True
        if operation == "delete":
            effective_old_key = old_tokens[old_index].key
            continue
        old_key = (
            old_tokens[old_index].key if operation == "replace" else effective_old_key
        )
        new_key = new_tokens[new_index].key
        if operation == "replace":
            effective_old_key = old_tokens[old_index].key
        if old_key and old_key != new_key:
            segments.append(
                _segment_for(new_tokens, new_index, old_key, new_key, line_lengths)
            )
    return segments, saw_key_edit


def _segment_for(
    new_tokens: list[_KeyToken],
    index: int,
    old_key: str,
    new_key: str,
    line_lengths: list[int],
) -> _Segment:
    token = new_tokens[index]
    if index + 1 < len(new_tokens):
        following = new_tokens[index + 1]
        return _Segment(
            token.line, token.end, following.line, following.start, old_key, new_key
        )
    last_line = len(line_lengths) - 1
    return _Segment(
        token.line, token.end, last_line, line_lengths[last_line], old_key, new_key
    )


def _align_keys(old_keys: list[str], new_keys: list[str]) -> list[tuple[str, int, int]]:
    """对齐两个调号序列，返回 (操作, 旧下标, 新下标) 序列。

    操作为 equal / replace / insert / delete。

    调号数量相同时按下标逐位配对：数量不变意味着没有 token 被增删，因此第 i 个
    调号必然对应第 i 个调号。这不是启发式，而是编辑器场景的定量事实——必须优先于
    LCS，因为文档里出现重复调号时（多段/多页乐谱每段都写 1=C 是常态），LCS 会把
    「改回一个与别处相同的调」错配成 delete+insert：
        old=[D, C] new=[C, C] → LCS 把 old[1] 配给 new[0]，得到
        delete(0) / equal(1,0) / insert(2)，位置 0 的真实 replace 就消失了，
        而 insert 在位置 0 没有生效旧调，最终一个区间都产出不了。
    这正是「从 C 转到别的调后再也转不回 C」的原因。

    数量不同时才用 LCS：此时确有 token 增删，值匹配是唯一可用的锚点。连续的
    delete+insert 块按位置配成 replace，多出的部分保留为 insert 或 delete。
    """
    if len(old_keys) == len(new_keys):
        return [
            ("equal" if old_key == new_key else "replace", index, index)
            for index, (old_key, new_key) in enumerate(zip(old_keys, new_keys))
        ]
    matched = _lcs_pairs(old_keys, new_keys)
    operations: list[tuple[str, int, int]] = []
    old_cursor = 0
    new_cursor = 0
    for old_index, new_index in [*matched, (len(old_keys), len(new_keys))]:
        deleted = list(range(old_cursor, old_index))
        inserted = list(range(new_cursor, new_index))
        paired = min(len(deleted), len(inserted))
        for offset in range(paired):
            operations.append(("replace", deleted[offset], inserted[offset]))
        for extra in deleted[paired:]:
            operations.append(("delete", extra, -1))
        for extra in inserted[paired:]:
            operations.append(("insert", -1, extra))
        if old_index < len(old_keys) and new_index < len(new_keys):
            operations.append(("equal", old_index, new_index))
        old_cursor = old_index + 1
        new_cursor = new_index + 1
    return operations


def _lcs_pairs(old_keys: list[str], new_keys: list[str]) -> list[tuple[int, int]]:
    """返回最长公共子序列的下标配对。"""
    rows, columns = len(old_keys), len(new_keys)
    table = [[0] * (columns + 1) for _ in range(rows + 1)]
    for row in range(rows - 1, -1, -1):
        for column in range(columns - 1, -1, -1):
            if old_keys[row] == new_keys[column]:
                table[row][column] = table[row + 1][column + 1] + 1
            else:
                table[row][column] = max(table[row + 1][column], table[row][column + 1])
    pairs: list[tuple[int, int]] = []
    row = column = 0
    while row < rows and column < columns:
        if old_keys[row] == new_keys[column]:
            pairs.append((row, column))
            row += 1
            column += 1
        elif table[row + 1][column] >= table[row][column + 1]:
            row += 1
        else:
            column += 1
    return pairs
