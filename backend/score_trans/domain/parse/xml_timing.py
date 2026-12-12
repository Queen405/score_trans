"""MusicXML 的原始游标以 divisions 计时。连音组修正时值后，回退和前进仍按原位置查找。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction

from ...models.score import (
    Event,
    TupletSpan,
)
from ..jianpu_tokens import is_notatable_duration
from ..xml_utils import (
    _q,
    _text,
)
from .xml_pitch import _musicxml_note_type_duration
from .xml_tuplets import (
    _InferredTupletNote,
)


@dataclass(slots=True)
class MeasureClock:
    raw: Fraction = Fraction(0)
    cursor: Fraction = Fraction(0)
    spans: list[tuple[Fraction, Fraction, Fraction, Fraction]] = field(
        default_factory=list
    )

    def move(self, duration: Fraction, *, backward: bool) -> None:
        self.raw = (
            max(Fraction(0), self.raw - duration) if backward else self.raw + duration
        )
        self.cursor = self._normalized_time(self.raw)

    def advance(self, raw_duration: Fraction, duration: Fraction) -> None:
        raw_end = self.raw + raw_duration
        normal_end = self.cursor + duration
        if raw_duration > 0:
            self.spans.append((self.raw, raw_end, self.cursor, normal_end))
        self.raw, self.cursor = raw_end, normal_end

    def _normalized_time(self, raw_position: Fraction) -> Fraction:
        for raw_start, raw_end, normal_start, normal_end in self.spans:
            if raw_position == raw_start:
                return normal_start
            if raw_position == raw_end:
                return normal_end
            if raw_start < raw_position < raw_end:
                ratio = (raw_position - raw_start) / (raw_end - raw_start)
                return normal_start + ratio * (normal_end - normal_start)
        return raw_position


def apply_note_duration(
    note: ET.Element,
    ns: str,
    event: Event,
    inferred_tuplet: _InferredTupletNote | None,
) -> None:
    """先读显式比例，再应用推断结果。只有 XML 仍记录谱面时值时才换算发声时值。"""
    time_modification = note.find(_q(ns, "time-modification"))
    if time_modification is not None:
        actual_notes = _text(time_modification.find(_q(ns, "actual-notes")))
        if actual_notes and actual_notes.isdigit():
            event.tuplet_count = int(actual_notes)
        normal_notes = _text(time_modification.find(_q(ns, "normal-notes")))
        if normal_notes and normal_notes.isdigit():
            event.tuplet_normal_count = int(normal_notes)
        notated_duration = _musicxml_note_type_duration(note, ns)
        if (
            event.tuplet_count
            and event.tuplet_normal_count
            and notated_duration is not None
            and event.duration == notated_duration
        ):
            event.duration = notated_duration * Fraction(
                event.tuplet_normal_count,
                event.tuplet_count,
            )
    if inferred_tuplet is not None:
        event.tuplet_id = inferred_tuplet.group_id
        event.tuplet_count = inferred_tuplet.count
        event.tuplet_normal_count = inferred_tuplet.normal_count
        event.tuplet_index = inferred_tuplet.index
        event.tuplet_start = inferred_tuplet.index == 0
        event.tuplet_stop = inferred_tuplet.index == inferred_tuplet.count - 1
        event.tuplet_spans = [
            TupletSpan(
                id=inferred_tuplet.group_id,
                start=event.tuplet_start,
                stop=event.tuplet_stop,
            )
        ]
    if (
        event.tuplet_count
        and event.tuplet_normal_count
        and event.tuplet_count != event.tuplet_normal_count
        and event.duration > 0
    ):
        notated_if_sounded = event.duration * Fraction(
            event.tuplet_count, event.tuplet_normal_count
        )
        if not is_notatable_duration(notated_if_sounded) and is_notatable_duration(
            event.duration
        ):
            event.duration = event.duration * Fraction(
                event.tuplet_normal_count, event.tuplet_count
            )
