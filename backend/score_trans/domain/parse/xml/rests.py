"""只折叠所有谱表共同休止的区间，反复边界处保留每个物理小节。"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass

from ....models.score import JianpuScore, Measure, TextBlock
from ...notation.endings import EndingSpan, ending_spans
from ...notation.jianpu_tokens import MAX_MULTI_REST_MEASURES
from ...xml_utils import _local_name, _q, _text


@dataclass(frozen=True, slots=True)
class _RestRun:
    start: int
    end: int  # 不含右端

    @property
    def count(self) -> int:
        return self.end - self.start

    def overlaps(self, start: int, count: int) -> bool:
        return (
            count > 0
            and start != self.start
            and start < self.end
            and start + count > self.start
        )

    def contains_repeat(self, scores: list[JianpuScore]) -> bool:
        return any(
            s.measures[self.start].repeat_start or s.measures[self.end - 1].repeat_end
            for s in scores
        )


def _declared_count(style: ET.Element) -> int:
    value = _text(style) or ""
    valid = value.isascii() and value.isdigit() and len(value) <= 4
    return int(value) if valid else 0


def _declarations(parts: list[list[ET.Element]], ns: str) -> dict[int, set[int]]:
    declared: dict[int, set[int]] = {}
    path = "/".join(
        _q(ns, name) for name in ("attributes", "measure-style", "multiple-rest")
    )
    for measures in parts:
        for index, measure in enumerate(measures):
            for style in measure.findall(path):
                declared.setdefault(index, set()).add(_declared_count(style))
    return declared


def _runs(declared: dict[int, set[int]]) -> Iterator[_RestRun]:
    for index, counts in declared.items():
        if len(counts) != 1:
            continue
        count = next(iter(counts))
        if not 2 <= count <= MAX_MULTI_REST_MEASURES:
            continue
        run = _RestRun(index, index + count)
        if not any(
            run.overlaps(other, n) for other, values in declared.items() for n in values
        ):
            yield run


def _read_multi_rest_groups(
    xml_parts: list[ET.Element], ns: str, scores: list[JianpuScore]
) -> None:
    parts = [part.findall(_q(ns, "measure")) for part in xml_parts]
    declared = _declarations(parts, ns)
    if not declared or not scores:
        return
    endings = _ending_ranges(scores)
    for run in _runs(declared):
        if _overlaps_ending(run, endings):
            continue
        if not _shared_rest(run, scores) or not _plain_xml_run(run, parts, ns, scores):
            continue
        if run.contains_repeat(scores):
            # 简谱的多小节休止不能携带反复。将引擎隐藏的休止逐个写出，保留原反复次数。
            _show_repeated_bars(scores, run)
        else:
            for score in scores:
                score.measures[run.start].multi_rest_count = run.count


def _show_repeated_bars(scores: list[JianpuScore], run: _RestRun) -> None:
    for score in scores:
        for measure in score.measures[run.start : run.end]:
            for event in measure.events:
                event.hidden = False


def _shared_rest(run: _RestRun, scores: list[JianpuScore]) -> bool:
    if not all(
        _plain_rest_span(s.measures[run.start : run.end], run.count) for s in scores
    ):
        return False
    return len({s.measures[run.start].duration for s in scores}) == 1


def _plain_xml_run(
    run: _RestRun, parts: list[list[ET.Element]], ns: str, scores: list[JianpuScore]
) -> bool:
    if any(len(part) < run.end for part in parts):
        return False
    next_repeat = all(
        run.end < len(score.measures) and score.measures[run.end].repeat_start
        for score in scores
    )
    return all(
        _plain_xml_rest_measure(
            part[i],
            ns,
            first=i == run.start,
            last=i == run.end - 1,
            next_repeat=next_repeat,
        )
        for part in parts
        for i in range(run.start, run.end)
    )


def _barline_allowed(
    bar: ET.Element, ns: str, first: bool, last: bool, next_repeat: bool
) -> bool:
    left = first and bar.get("location") == "left"
    right = last and bar.get("location", "right") == "right"
    repeat = bar.find(_q(ns, "repeat"))
    styles = {"regular", "none"}
    if repeat is not None:
        direction = repeat.get("direction")
        if left and direction == "forward":
            styles.add("heavy-light")
        elif right and direction == "backward":
            styles.add("light-heavy")
        else:
            return False
    elif right and next_repeat:
        # 前段的右小节线与后一段的反复起点共用一个位置。
        styles.add("heavy-light")
    return _plain_barlines(bar, repeat, styles)


def _plain_barlines(
    bar: ET.Element, repeat: ET.Element | None, styles: set[str]
) -> bool:
    return all(
        item is repeat
        or (_local_name(item.tag) == "bar-style" and _text(item) in styles)
        for item in bar
    )


def _tempo_mark(child: ET.Element, ns: str) -> bool:
    name = _local_name(child.tag)
    if name == "sound":
        return set(child.attrib) == {"tempo"}
    if name != "direction":
        return False
    return all(
        (
            _local_name(item.tag) == "direction-type"
            and len(item) == 1
            and item.find(_q(ns, "metronome")) is not None
        )
        or (_local_name(item.tag) == "sound" and set(item.attrib) == {"tempo"})
        for item in child
    )


def _plain_content(child: ET.Element, ns: str, first: bool) -> bool:
    name = _local_name(child.tag)
    if name == "note":
        allowed = {"rest", "duration", "voice", "type", "dot", "staff"}
        return child.find(_q(ns, "rest")) is not None and all(
            _local_name(item.tag) in allowed for item in child
        )
    if name == "backup":
        return True
    if name == "attributes":
        return first or all(_local_name(item.tag) == "divisions" for item in child)
    return first and (name == "print" or _tempo_mark(child, ns))


def _plain_xml_rest_measure(
    measure: ET.Element, ns: str, *, first: bool, last: bool, next_repeat: bool
) -> bool:
    for child in measure:
        if _local_name(child.tag) == "barline":
            if not _barline_allowed(child, ns, first, last, next_repeat):
                return False
        elif not _plain_content(child, ns, first):
            return False
    return True


def _allowed_label(block: TextBlock, opening_tempo: bool) -> bool:
    if block.role == "measure_number":
        return True
    return (
        opening_tempo
        and block.role == "expression"
        and bool(re.fullmatch(r"[♩♪♫𝅝𝅗𝅥𝅘𝅥𝅘𝅥𝅮𝅘𝅥𝅯]·?\s*=\s*\d+", block.text))
    )


def _silent_measure(m: Measure, first: Measure) -> bool:
    if not m.events or len({(e.staff, e.voice) for e in m.events}) != len(m.events):
        return False
    opening_tempo = m is first and first.tempo_declared
    if not all(_allowed_label(b, opening_tempo) for b in m.text_blocks):
        return False
    return all(
        e.kind == "rest" and e.start in (None, 0) and e.duration == m.duration
        for e in m.events
    )


def _plain_rest_span(measures: list[Measure], count: int) -> bool:
    if len(measures) != count:
        return False
    first = measures[0]
    signature = (
        first.beats_per_measure,
        first.beat_type,
        first.source_key,
        first.tempo,
    )
    for m in measures:
        if (m.beats_per_measure, m.beat_type, m.source_key, m.tempo) != signature:
            return False
        if (m.repeat_start and m is not first) or (
            m.repeat_end and m is not measures[-1]
        ):
            return False
        if any(
            (
                m.section_end,
                m.ending_start,
                m.ending_stop,
                m.ending_discontinue,
                m.validation_errors,
            )
        ):
            return False
        if not _silent_measure(m, first):
            return False
    return True


def _ending_ranges(scores: list[JianpuScore]) -> list[EndingSpan]:
    endings = [span for s in scores for span in ending_spans(list(s.measures))]
    return endings


def _overlaps_ending(run: _RestRun, endings: list[EndingSpan]) -> bool:
    return any(span.start < run.end and run.start <= span.stop for span in endings)
