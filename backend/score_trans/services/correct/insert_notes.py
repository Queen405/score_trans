"""将识别候选插入目标声线，处理多小节休止和同起拍和弦。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from copy import deepcopy
from fractions import Fraction

from ...utils.warnings import localized_warning
from .note_columns import _AnchorContext, _chord_notes, _Column
from .note_values import (
    _insert_note_child,
    _replace_note_type_and_duration,
    _same_pitch_in_column,
    _sync_note_text_from,
)
from .xml_locator import _ancestor, _local_name, _q

logger = logging.getLogger(__name__)


def _is_hidden_measure_rest(ns: str, note: ET.Element) -> bool:
    if note.get("print-object") != "no":
        return False
    rest = note.find(_q(ns, "rest"))
    return rest is not None and rest.get("measure") == "yes"


def _multiple_rest(measure: ET.Element, ns: str) -> ET.Element | None:
    return measure.find(
        f"{_q(ns, 'attributes')}/{_q(ns, 'measure-style')}/{_q(ns, 'multiple-rest')}"
    )


def _set_multiple_rest(measure: ET.Element, ns: str, count: int) -> None:
    attributes = measure.find(_q(ns, "attributes"))
    if attributes is None:
        attributes = ET.Element(_q(ns, "attributes"))
        measure.insert(0, attributes)
    style = attributes.find(_q(ns, "measure-style"))
    if style is None:
        style = ET.SubElement(attributes, _q(ns, "measure-style"))
    multiple = style.find(_q(ns, "multiple-rest"))
    if count <= 1:
        if multiple is not None:
            style.remove(multiple)
        if len(style) == 0:
            attributes.remove(style)
        if len(attributes) == 0:
            measure.remove(attributes)
        return
    if multiple is None:
        multiple = ET.SubElement(style, _q(ns, "multiple-rest"))
    multiple.text = str(count)


def _split_multiple_rest_for_insertion(
    root: ET.Element, ns: str, measure: ET.Element
) -> None:
    part = _ancestor(root, measure, _q(ns, "part"))
    if part is None:
        return
    measures = part.findall(_q(ns, "measure"))
    try:
        target_index = measures.index(measure)
    except ValueError:
        return
    for start_index in range(target_index, -1, -1):
        multiple = _multiple_rest(measures[start_index], ns)
        if multiple is None:
            continue
        try:
            count = int(multiple.text or "")
        except ValueError:
            return
        offset = target_index - start_index
        if count <= 1 or not 0 <= offset < count:
            return
        chain = measures[start_index : start_index + count]
        if len(chain) != count or any(
            not all(
                _is_hidden_measure_rest(ns, note)
                for note in item.findall(_q(ns, "note"))
            )
            for item in chain
        ):
            return
        suffix = count - offset - 1
        _set_multiple_rest(measures[start_index], ns, offset)
        if suffix > 1 and target_index + 1 < len(measures):
            _set_multiple_rest(measures[target_index + 1], ns, suffix)
        return


def _prepare_measure_for_pitch_insertion(
    root: ET.Element, ns: str, measure: ET.Element
) -> None:
    hidden_rests = [
        note
        for note in measure.findall(_q(ns, "note"))
        if _is_hidden_measure_rest(ns, note)
    ]
    if not hidden_rests:
        return
    _split_multiple_rest_for_insertion(root, ns, measure)
    for note in hidden_rests:
        measure.remove(note)


def _insert_note_at_glyph_position(
    root: ET.Element,
    ns: str,
    measure: ET.Element,
    note: ET.Element,
    context: _AnchorContext,
    *,
    merge_into_chord: bool,
) -> str:
    """把新音符放进最接近 glyph 的位置，返回实际采用的分支（便于测试与日志）。"""
    nearest_voice = context.voice
    nearest_staff = context.staff
    column = min(
        context.columns,
        key=lambda item: abs(item.center - context.glyph_x),
        default=None,
    )
    same_column = (
        column is not None and abs(column.center - context.glyph_x) <= context.tolerance
    )

    if same_column and column is not None:
        if not merge_into_chord:
            # 休止符不能进和弦组：插到组首之前，避免 follower 挂到休止符上
            measure.insert(list(measure).index(column.head), note)
            return "before_column"
        if column.voice == nearest_voice and column.staff == nearest_staff:
            if _append_chord_member(root, ns, measure, column, note):
                return "chord"
            if context.explicit_measure:
                return "skipped_duplicate"

    if not context.explicit_measure:
        localized_warning(
            logger,
            "warning.missingMeasure",
            "候选 %s 缺少精确小节定位，已跳过独立插入；请重新识别后再应用",
            id=note.get("id", "?"),
        )
        return "skipped_missing_measure"

    if any(_local_name(child.tag) in {"backup", "forward"} for child in measure):
        if context.explicit_measure:
            localized_warning(
                logger,
                "warning.multiSkip",
                "小节 %s 含多声部时间轴，已跳过无法安全定位的新音符",
                measure=measure.get("number", "?"),
            )
            return "skipped_multivoice"
        localized_warning(
            logger,
            "warning.multiPosition",
            "小节 %s 含多声部时间轴，插入的漏检符号位置可能不准确",
            measure=measure.get("number", "?"),
        )

    right_columns = sorted(
        (
            item
            for item in context.columns
            if item.center > context.glyph_x + context.tolerance
        ),
        key=lambda item: item.center,
    )
    if right_columns:
        measure.insert(list(measure).index(right_columns[0].head), note)
        return "before_column"

    note_indices = [
        list(measure).index(item[1]) for item in context.anchors if item[2] is measure
    ]
    attribute_indices = [
        index
        for index, child in enumerate(measure)
        if _local_name(child.tag) == "attributes"
    ]
    default_index = max(attribute_indices, default=-1) + 1
    measure.insert(max(note_indices, default=default_index - 1) + 1, note)
    return "after_last"


def _append_chord_member(
    root: ET.Element,
    ns: str,
    measure: ET.Element,
    column: _Column,
    note: ET.Element,
) -> bool:
    """把新音符作为和弦成员追加到组尾之后。

    候选选择属于识别层修正：用户选择的音符头时值应反映到生成的简谱。
    因此遇到和弦头时值不一致时，沿用用户选择的 ``note`` 时值同步整个
    和弦列，而不是静默改回和弦头并给出误导性的“已按和弦头写入”警告。
    """
    head = column.head
    if _same_pitch_in_column(root, ns, column, note):
        localized_warning(
            logger,
            "warning.duplicatePitch",
            "未识别音符 %s 与和弦头同音高，跳过插入",
            id=note.get("id", "?"),
        )
        return False

    selected_type = (note.findtext(_q(ns, "type")) or "").strip()
    if selected_type:
        # MusicXML 的和弦成员共享 onset；为让简谱文本体现用户选择的
        # 候选时值，同步这一列的所有 note。这里不做小节节拍校验，语法
        # 检查仍由右侧编辑器负责。
        for chord_note in _chord_notes(root, ns, head):
            current_type = (chord_note.findtext(_q(ns, "type")) or "").strip()
            if current_type and current_type != selected_type:
                _replace_note_type_and_duration(
                    root, chord_note, ns, current_type, selected_type
                )
        head_duration = (head.findtext(_q(ns, "duration")) or "").strip()
        if head_duration and Fraction(head_duration) > 0:
            duration = note.find(_q(ns, "duration"))
            if duration is not None:
                duration.text = head_duration
        type_element = note.find(_q(ns, "type"))
        if type_element is None:
            type_element = ET.Element(_q(ns, "type"))
            note.append(type_element)
        type_element.text = selected_type
        for tag in ("dot", "time-modification"):
            for child in list(note.findall(_q(ns, tag))):
                note.remove(child)
            for child in head.findall(_q(ns, tag)):
                clone = deepcopy(child)
                _insert_note_child(
                    note,
                    ns,
                    clone,
                    {
                        "accidental",
                        "time-modification",
                        "stem",
                        "notehead",
                        "staff",
                        "beam",
                        "notations",
                        "lyric",
                    },
                )

    _sync_note_text_from(ns, note, head, "voice", _NOTE_VOICE_SUCCESSORS)
    _sync_note_text_from(ns, note, head, "staff", _NOTE_STAFF_SUCCESSORS)

    # <chord/> 必须是 note 的第一个子元素，且紧跟组尾
    note.insert(0, ET.Element(_q(ns, "chord")))
    measure.insert(list(measure).index(column.tail) + 1, note)
    return True


_NOTE_VOICE_SUCCESSORS = {
    "type",
    "dot",
    "accidental",
    "time-modification",
    "stem",
    "notehead",
    "notehead-text",
    "staff",
    "beam",
    "notations",
    "lyric",
    "play",
    "listen",
}


_NOTE_STAFF_SUCCESSORS = {"beam", "notations", "lyric", "play", "listen"}
