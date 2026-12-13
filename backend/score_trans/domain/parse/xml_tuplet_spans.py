"""在同一谱表和声线内配对 MusicXML 连音组，允许嵌套与跨小节。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field

from ...models.score import Event, TupletSpan
from ..xml_utils import _q, _text, measure_children


def _tuplet_markers(note: ET.Element, ns: str) -> Iterator[ET.Element]:
    return note.iterfind(f"{_q(ns, 'notations')}/{_q(ns, 'tuplet')}")


def _markers(
    part: ET.Element, ns: str
) -> Iterator[tuple[tuple[str, str, str], ET.Element]]:
    for measure in part.findall(_q(ns, "measure")):
        for note in measure_children(measure, ns):
            if note.tag != _q(ns, "note"):
                continue
            if (
                note.find(_q(ns, "grace")) is not None
                or note.find(_q(ns, "chord")) is not None
            ):
                continue
            for marker in _tuplet_markers(note, ns):
                staff = _text(note.find(_q(ns, "staff"))) or "1"
                voice = _text(note.find(_q(ns, "voice"))) or "1"
                yield (staff, voice, marker.get("number") or "1"), marker


@dataclass(slots=True)
class TupletState:
    """预先配对边界，避免缺失的终点把整个分谱余下的音符变成连音。"""

    stops: dict[ET.Element, ET.Element]
    active: dict[tuple[str, str], dict[ET.Element, TupletSpan]] = field(
        default_factory=dict
    )

    @classmethod
    def from_part(cls, part: ET.Element, ns: str) -> TupletState:
        pending: dict[tuple[str, str, str], list[ET.Element]] = {}
        stops: dict[ET.Element, ET.Element] = {}
        for key, marker in _markers(part, ns):
            if marker.get("type") == "start":
                pending.setdefault(key, []).append(marker)
            elif marker.get("type") == "stop" and pending.get(key):
                stops[pending[key].pop()] = marker
        return cls(stops)

    def apply(
        self,
        event: Event,
        note: ET.Element,
        ns: str,
        measure_number: str,
    ) -> None:
        lane = (event.staff or "1", event.voice or "1")
        opened = self.active.setdefault(lane, {})
        spans = {
            stop: TupletSpan(id=span.id, number=span.number)
            for stop, span in opened.items()
        }
        event.tuplet_spans = list(spans.values())
        for marker in _tuplet_markers(note, ns):
            if marker.get("type") == "start":
                number = marker.get("number") or "1"
                group_id = (
                    f"{measure_number}:{number}:{event.start}:{len(event.tuplet_spans)}"
                    f":{lane[0]}:{lane[1]}"
                )
                stop = self.stops.get(marker)
                # 单和弦连音组可能只写了起点。保留本音的时值，不推测后续音符。
                span = TupletSpan(
                    id=group_id, number=number, start=True, stop=stop is None
                )
                event.tuplet_spans.append(span)
                if stop is not None:
                    spans[stop] = opened[stop] = span
            elif marker in spans:
                spans[marker].stop = True
                del opened[marker]
        _sync_primary_tuplet(event)


def _sync_primary_tuplet(event: Event) -> None:
    if not event.tuplet_spans:
        return
    # 简谱只表达一层连音，优先保留当前边界，组内音符使用最内层。
    primary = next((sp for sp in event.tuplet_spans if sp.start), None)
    if primary is None:
        primary = next((sp for sp in event.tuplet_spans if sp.stop), None)
    if primary is None:
        primary = event.tuplet_spans[-1]
    event.tuplet_id = primary.id
    event.tuplet_start = primary.start
    event.tuplet_stop = primary.stop
