from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from ..common.messages import LocalizedMessage

SyntaxSeverity = Literal["error", "warning"]


class SyntaxDiagnostic(BaseModel):
    id: str
    description: LocalizedMessage = Field(alias="message")

    line: int = Field(description="1-based source line for display")
    column: int = Field(description="1-based code-point column for display only")
    start: int = Field(description="UTF-16 code-unit start offset for editor selection")
    end: int = Field(description="UTF-16 code-unit end offset for editor selection")
    severity: SyntaxSeverity = "error"
    measure: str | None = Field(
        default=None,
        description="关联小节的显示编号（仅小节级诊断提供）",
    )

    @property
    def message(self) -> str:
        """Internal text for parser exceptions and AI context only."""
        return diagnostic_text(self.description)


class SyntaxValidateRequest(BaseModel):
    jianpu_text: str
    purpose: Literal["editor", "publication"] = "editor"
    editor_session_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="同一编辑器的交互校验只处理最新请求。正式输出忽略此字段。",
    )


class LyricLineSummary(BaseModel):
    verse: int
    words: int


class SyntaxValidateResponse(BaseModel):
    diagnostics: list[SyntaxDiagnostic]
    lyrics: list[LyricLineSummary] = Field(default_factory=list)


def diagnostic_text(description: LocalizedMessage) -> str:
    """Render the parser's stable Chinese diagnostic independently of UI locale."""
    template = _DIAGNOSTICS.get(description.key)
    if template is None:
        return description.detail or "简谱语法错误"
    return re.sub(
        r"\{(\w+)\}", lambda m: str(description.params.get(m[1], m[0])), template
    )


_DIAGNOSTICS = {
    "diagnostic.beforePart": "第一个分谱标记之前不能包含简谱正文",
    "diagnostic.chordEmpty": "和弦不能为空，请写成 [1+3+5]",
    "diagnostic.chordSlide": "古筝有时值滑音 ^lh 只能连接两个单音，不能连接和弦",
    "diagnostic.chordBlockEnd": "和弦块缺少结束符 /（请用独立的 / 收尾）",
    "diagnostic.chordBlockDuplicate": "每个分谱只允许一个 /C: 和弦块",
    "diagnostic.chordBlockLine": "和弦块 /C: 必须单独写在一行",
    "diagnostic.chordBlockTail": "和弦块结束符 / 后不能跟随其他正文内容",
    "diagnostic.chordBraces": "和弦标签花括号格式错误，正确写法如 {C}、q{Am7}",
    "diagnostic.chordToken": "和弦词项无效：{value}，请写和弦名如 {C}、q{Am7} 或纯推进 0",
    "diagnostic.chordFraction": "和弦推进时间必须是正分数，例如 1/3$0$ 或 1/3${Am7}$",
    "diagnostic.chordLanes": "每个和弦小节的 & 分隔行数必须一致",
    "diagnostic.chordOverflow": "和弦块的小节段数不能超过该分谱的旋律小节数",
    "diagnostic.chordOut": "和弦起点超出小节范围，请检查拍位与前缀",
    "diagnostic.context.instrument": "此前乐器模式设置无效，当前预览沿用最近有效设置（未设置时使用默认值）。",
    "diagnostic.context.key": "此前调号设置无效，当前预览沿用最近有效设置（未设置时使用默认值）。",
    "diagnostic.context.meter": "此前拍号设置无效，当前预览沿用最近有效设置（未设置时使用默认值）。",
    "diagnostic.context.tempo": "此前速度设置无效，当前预览沿用最近有效设置（未设置时使用默认值）。",
    "diagnostic.dot": "时值前缀后的附点 `{value}` 非法，附点必须写在音级之后，例如 h4'. 而不是 h.4'",
    "diagnostic.rangePair": "范围记号 {value} 起止不匹配或超出小节，请检查同一声线的起止位置。",
    "diagnostic.dynamic": "不支持的力度标记：{value}，请使用 \\p、\\mp、\\f、\\ff 等",
    "diagnostic.emptyLane": "声线分隔符 & 之后的第 {lane} 声线不能为空",
    "diagnostic.endingAdjacent": "房子标记 {value} 之前没有任何小节内容：相邻的两栋房子之间至少要有一个小节。",
    "diagnostic.endingClose": "闭房子标记 {value} 必须紧跟在小节线之后（闭合刚结束的小节），不能写在小节内容中间。",
    "diagnostic.endingDuplicate": "房子编号 {number} 在同一反复组内重复；请改用递增编号，或在 || 之后开始新的段落。",
    "diagnostic.endingEmpty": "房子标记 {value} 后没有任何小节内容。",
    "diagnostic.endingFormat": "房子标记格式无效：{value}，正确写法如 {1.}、{2.}；显式闭合用 {.} 或 {~.}。",
    "diagnostic.endingMismatch": "第 {measure} 小节各声部的跳房子标记不一致",
    "diagnostic.endingNotOpen": "闭房子标记 {value} 之前没有开着的房子。",
    "diagnostic.endingPosition": "房子标记 {value} 必须写在小节第一个音符之前，请把它移到小节开头或紧跟在小节线 | 之后。",
    "diagnostic.graceDuplicate": "同一个音符的同侧倚音须合并为一组",
    "diagnostic.graceEmpty": "倚音不能为空，请写成 ^q{2}、^q{2,3} 或 ^h{2,3}",
    "diagnostic.graceLegacy": "旧 ^zy 装饰音缺少独立音高，请改用 ^q{2}、^q{2,3} 或 ^h{2,3}",
    "diagnostic.graceRest": "倚音标记后必须跟随音符，不能跟随休止符",
    "diagnostic.graceTarget": "倚音标记后必须跟随一个主音",
    "diagnostic.graceVoice": "倚音标记后必须跟随同一声线的主音",
    "diagnostic.instrument": "不支持的乐器模式 {value}，请使用 {options}",
    "diagnostic.keyPosition": "调号 {value} 必须写在该小节音符之前，不能写在音符后面。请把调号移到小节开头或紧跟在小节线 | 之后。",
    "diagnostic.laneBoundary": "无法确定错误声线的小节边界",
    "diagnostic.laneFirst": "声线分隔符 & 不能出现在小节开头，请先写第 1 声线的内容",
    "diagnostic.laneOverflow": "第 {lane} 声线超拍：实际 {actual}，小节时值 {target}。请检查 & 分隔的每条声线时长不超过小节总时值。",
    "diagnostic.laneRecovery": "错误声线中存在无法安全恢复的谱面结构",
    "diagnostic.laneRepeated": "声线分隔符 & 不能连续出现，每条声线至少一个事件",
    "diagnostic.lyricAlignment": "此前小节有语法错误，歌词对齐无法确定，当前预览暂不显示歌词。",
    "diagnostic.lyricBlock": "旧歌词语法已移除；歌词统一写在一个 /L: .../ 块中",
    "diagnostic.lyricBraces": "歌词花括号格式错误，正确写法如 h{Twinkle}、q{star}",
    "diagnostic.lyricDuplicate": "只允许一个 /L: 歌词块",
    "diagnostic.lyricEmpty": "歌词块不能为空",
    "diagnostic.lyricEnd": "歌词块缺少结束符 /",
    "diagnostic.lyricFraction": "歌词分数时值必须是正分数，例如 1/3${la}$ 或 1/3$0$",
    "diagnostic.lyricLanes": "每个歌词小节必须有相同数量的 & 分隔流",
    "diagnostic.lyricLine": "歌词块必须单独写在一行",
    "diagnostic.lyricOut": "歌词时值超出小节范围，请检查该词的时值。",
    "diagnostic.lyricOverflow": "歌词小节数不能超过谱面小节数",
    "diagnostic.lyricPrefix": "无效的歌词时值前缀「{prefix}」",
    "diagnostic.lyricSlash": "歌词正文不能包含保留符号 /",
    "diagnostic.lyricTail": "歌词块必须放在简谱正文之后，结束符 / 后不能有内容",
    "diagnostic.mark": "不支持的演奏标记：{value}",
    "diagnostic.markChord": "演奏标记 ^{token}（{label}）后必须跟随和弦，例如 [3+5]",
    "diagnostic.markNote": "{label}演奏标记 ^{token} 后必须跟随音符",
    "diagnostic.measureMark": "不支持的小节级演奏标记：{value}。请使用 (^l)、(^.)、(^>)、(^r)、(^f)",
    "diagnostic.measureMarkPosition": "小节级演奏标记 {value} 必须写在当前小节第一个音符或休止符之前。",
    "diagnostic.meter": "拍号无效：{value}，分子分母必须为正整数",
    "diagnostic.meterPosition": "拍号 {value} 必须写在该小节音符之前，不能写在音符后面。请把拍号移到小节开头或紧跟在小节线 | 之后。",
    "diagnostic.missingLyric": "歌词时值前缀后缺少歌词；空拍请使用 q0、s0 等写法",
    "diagnostic.missingPart": '第 {page} 页缺少分谱标记，请在该页 // @page 之后添加 // @part 1 name="声部名称"',
    "diagnostic.multiRestCount": "多小节休止的小节数须为 2–{limit}",
    "diagnostic.multiRestEnd": "多小节休止不能承载反复结束标记",
    "diagnostic.multiRestFormat": "多小节休止须写成 w0 |*N，各声线须同时全小节休止",
    "diagnostic.multiRestLyrics": "多小节休止范围内不能有歌词",
    "diagnostic.multiRestParts": "各声部须在相同小节使用相同长度的多小节休止",
    "diagnostic.multiRestRepeat": "多小节休止不能叠加小节反复次数",
    "diagnostic.nestedRepeat": "反复开始 |: 出现在跳房子内：当前版本播放时按线性展开，不做跳跃。",
    "diagnostic.oldLyrics": "旧歌词语法已移除，请使用 /L: .../ 歌词块",
    "diagnostic.overfull": "超拍：实际 {actual} 拍，目标 {target} 拍",
    "diagnostic.pageFormat": '分页标记格式无效，请使用 // @page 1 或 // @page 1 name="文件名"',
    "diagnostic.pageJson": "分页标记名称不是有效 JSON 字符串",
    "diagnostic.pageName": "分页标记名称必须是字符串",
    "diagnostic.pageOrder": "分页标记序号不连续：期望 @page {expected}，实际 @page {actual}",
    "diagnostic.pagePartCounts": "第 {page} 页各声部小节数量不一致：{counts}",
    "diagnostic.pagePartCountsMissing": "第 {page} 页各声部小节数量不一致：{counts}（{part}从第 {first} 小节起缺失）",
    "diagnostic.pageQuotes": '分页标记格式无效，请使用 // @page 1 或 // @page 1 name="文件名"，名称中的引号需要写成 \\"',
    "diagnostic.partCounts": "各声部小节数量不一致：{counts}",
    "diagnostic.partCountsMissing": "各声部小节数量不一致：{counts}（{part}从第 {first} 小节起缺失）",
    "diagnostic.groupNumber": "分组编号必须是非负整数，0 表示独立。",
    "diagnostic.groupConflict": "同一分谱在全曲只能指定一个组号，请检查其他页的声明。",
    "diagnostic.groupTrackOrder": "同组声部的跨页排列顺序不一致，请对照其他页面调整声部顺序。",
    "diagnostic.groupOrder": "同组分谱必须相邻，后续组号必须递增。请同时检查跨页继承的组号。",
    "diagnostic.partFormat": '分谱标记格式无效，名称后可选填 group=1。请使用 // @part 1 name="声部名称"',
    "diagnostic.partJson": "第 {index} 个分谱名称不是有效 JSON 字符串",
    "diagnostic.partName": "第 {index} 个分谱名称必须是字符串",
    "diagnostic.partOrder": "分谱标记序号不连续：期望 @part {expected}，实际 @part {actual}",
    "diagnostic.partQuotes": '分谱标记格式无效，名称后可选填 group=1。请使用 // @part 1 name="声部名称"，名称中的引号需要写成 \\"',
    "diagnostic.previewMissingPart": "当前页面缺少分谱标记，无法确定当前预览的声部。",
    "diagnostic.previewPage": "分页标记格式无效，无法确定当前预览的页面。",
    "diagnostic.previewPart": "分谱标记格式无效，无法确定当前预览的声部。",
    "diagnostic.restAlone": "全小节休止符 w0 必须独占当前声线，不能与其他音符或休止符混用",
    "diagnostic.restSuffix": "全小节休止符 w0 必须保持独立，不能加附点、延长线、延音线或圆滑线",
    "diagnostic.slidePitch": "古筝有时值滑音 ^lh 的起止音高不能相同",
    "diagnostic.slideRest": "连线滑音 ^lh 后必须跟随音符，不能跟休止符",
    "diagnostic.slideStart": "连线滑音 ^lh 前没有可连接的起始音",
    "diagnostic.slideTarget": "连线滑音 ^lh 后必须跟随目标音符",
    "diagnostic.slideVoice": "连线滑音 ^lh 不能跨声线连接",
    "diagnostic.slurStart": "此前小节有语法错误，连音线的起点不可确定",
    "diagnostic.tempo": "tempo 必须是 {minimum} 到 {maximum} 之间的整数：{value}",
    "diagnostic.tempoPosition": "速度 {value} 必须写在该小节音符之前，不能写在音符后面。请把速度移到小节开头或紧跟在小节线 | 之后。",
    "diagnostic.tieStart": "此前小节有语法错误，延音线的起点不可确定",
    "diagnostic.token": "不支持的简谱 token：{value}，请使用 1-7、0、#1、qs1、q1、[1+3+5] 等新语法",
    "diagnostic.trillTarget": "长颤音起止标记后必须跟随一个音符",
    "diagnostic.truncated": "语法错误过多，仅显示前 {count} 条",
    "diagnostic.tupletDuration": "连音组总时值必须大于零",
    "diagnostic.tupletEmpty": "连音组不能为空",
    "diagnostic.tupletEnd": "连音组缺少结束标记 $",
    "diagnostic.tupletFraction": "连音组总时值必须是正分数，例如 2/3$1 2$",
    "diagnostic.tupletLane": "连音组内不允许声线分隔符 &，声线切换只能在小节顶层进行",
    "diagnostic.tupletRest": "全小节休止符不能写在连音组内",
    "diagnostic.tupletTarget": "连音组标记 {value} 后面必须跟随音符或休止符",
    "diagnostic.underfull": "少拍：实际 {actual} 拍，目标 {target} 拍",
}
