"""识别跨小节休止，核验每个谱表的跨度。"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ...models.score import (
    JianpuScore,
    Measure,
)
from ..endings import ending_spans
from ..jianpu_tokens import MAX_MULTI_REST_MEASURES
from ..xml_utils import (
    _local_name,
    _q,
    _text,
)


def _read_multi_rest_groups(
    xml_parts: list[ET.Element], ns: str, scores: list[JianpuScore]
) -> None:
    """Keep explicit MusicXML groups only when they cover a shared silent span."""
    part_measures = [part.findall(_q(ns, "measure")) for part in xml_parts]
    declarations: dict[int, set[int]] = {}
    path = "/".join(
        _q(ns, name) for name in ("attributes", "measure-style", "multiple-rest")
    )
    for measures in part_measures:
        for index, measure in enumerate(measures):
            for style in measure.findall(path):
                value = _text(style) or ""
                count = (
                    int(value)
                    if value.isascii() and value.isdigit() and len(value) <= 4
                    else 0
                )
                declarations.setdefault(index, set()).add(count)

    if not declarations:
        return
    endings = [span for score in scores for span in ending_spans(list(score.measures))]
    for index, counts in declarations.items():
        if len(counts) != 1:
            continue
        count = next(iter(counts))
        end = index + count
        if not 2 <= count <= MAX_MULTI_REST_MEASURES or any(
            other != index
            and any(
                length > 0 and other < end and index < other + length
                for length in lengths
            )
            for other, lengths in declarations.items()
        ):
            continue
        if any(len(measures) < end for measures in part_measures):
            continue
        if any(span.start < end and index <= span.stop for span in endings):
            continue
        if any(
            not _plain_xml_rest_measure(measure, ns, first=offset == 0)
            for measures in part_measures
            for offset, measure in enumerate(measures[index:end])
        ):
            continue
        if any(
            not _plain_rest_span(score.measures[index:end], count) for score in scores
        ):
            continue
        if len({score.measures[index].duration for score in scores}) != 1:
            continue
        for score in scores:
            score.measures[index].multi_rest_count = count


def _plain_xml_rest_measure(measure: ET.Element, ns: str, *, first: bool) -> bool:
    for child in measure:
        name = _local_name(child.tag)
        if name == "note":
            if child.find(_q(ns, "rest")) is None or any(
                _local_name(item.tag)
                not in {"rest", "duration", "voice", "type", "dot", "staff"}
                for item in child
            ):
                return False
        elif name == "backup":
            continue
        elif name == "barline" and all(
            _local_name(item.tag) == "bar-style" and _text(item) in {"regular", "none"}
            for item in child
        ):
            continue
        elif name == "attributes":
            if not first and any(
                _local_name(item.tag) != "divisions" for item in child
            ):
                return False
        elif first and name == "print":
            continue
        elif first and name == "sound" and set(child.attrib) == {"tempo"}:
            continue
        elif (
            first
            and name == "direction"
            and all(
                (
                    _local_name(item.tag) == "direction-type"
                    and len(item) == 1
                    and item.find(_q(ns, "metronome")) is not None
                )
                or (_local_name(item.tag) == "sound" and set(item.attrib) == {"tempo"})
                for item in child
            )
        ):
            continue
        else:
            return False
    return True


def _plain_rest_span(measures: list[Measure], count: int) -> bool:
    if len(measures) != count:
        return False
    first = measures[0]
    return all(
        (m.beats_per_measure, m.beat_type, m.source_key, m.tempo)
        == (first.beats_per_measure, first.beat_type, first.source_key, first.tempo)
        and not (
            m.repeat_start
            or m.repeat_end
            or m.section_end
            or m.ending_start
            or m.ending_stop
            or m.ending_discontinue
            or m.validation_errors
        )
        and all(
            block.role == "measure_number"
            or (
                m is first
                and block.role == "expression"
                and re.fullmatch(r"[♩♪♫𝅝𝅗𝅥𝅘𝅥𝅘𝅥𝅮𝅘𝅥𝅯]·?\s*=\s*\d+", block.text)
                and first.tempo_declared
            )
            for block in m.text_blocks
        )
        and m.events
        and len({(event.staff, event.voice) for event in m.events}) == len(m.events)
        and all(
            event.kind == "rest"
            and (event.start or 0) == 0
            and event.duration == m.duration
            for event in m.events
        )
        for m in measures
    )
