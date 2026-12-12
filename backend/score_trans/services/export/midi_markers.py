"""生成播放器读取的来源标记。谱面时间用于定位，演奏时间包含反复展开后的每次访问。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from fractions import Fraction

from score_trans.config.settings import (
    MIDI_TICKS_PER_BEAT,
)

from ...domain.playback_timeline import (
    to_tick,
)
from ...models.playback import (
    MeasureVisit,
    MidiNoteWindow,
    PlaybackEvent,
    PlaybackTextSource,
)

Marker = tuple[int, dict[str, object]]
_TICKS_PER_BEAT = MIDI_TICKS_PER_BEAT


def document_marker(source: PlaybackTextSource | None) -> Marker:
    return 0, {
        "kind": "document",
        "version": 2,
        "source_kind": "text" if source is not None else "score",
        "text_hash": source.text_hash if source is not None else None,
    }


@dataclass(slots=True)
class MeasureMarkers:
    """同拍的和弦与不同声部只产生一个定位标记，但各音符的来源区间仍然独立。"""

    ranges: dict[Fraction, set[tuple[int, int]]] = field(default_factory=dict)
    events: dict[Fraction, list[dict[str, object]]] = field(default_factory=dict)

    def add(
        self, onset: Fraction, interval: PlaybackEvent, windows: list[MidiNoteWindow]
    ) -> None:
        payload = asdict(interval)
        payload.pop("start_tick")
        attacks = sorted(
            {w.start_tick for w in windows if w.start_tick != interval.start_tick}
        )
        if attacks:
            payload["attack_ticks"] = attacks
        payload["ranges"] = [{"start": a, "end": b} for a, b in interval.ranges]
        self.events.setdefault(onset, []).append(payload)
        self.ranges.setdefault(onset, set()).update(interval.ranges)

    def markers(self, visit: MeasureVisit, groups: dict[Fraction, int]) -> list[Marker]:
        start_tick = to_tick(visit.performance_start, _TICKS_PER_BEAT)
        end_tick = to_tick(visit.performance_start + visit.duration, _TICKS_PER_BEAT)
        if end_tick <= start_tick:
            return []
        marker_events: list[Marker] = []
        marker_events.append(
            (
                start_tick,
                {
                    "kind": "measure",
                    "score_tick": to_tick(visit.score_start, _TICKS_PER_BEAT),
                    "end_tick": end_tick,
                    "source_index": visit.source_index,
                },
            )
        )
        for onset, source_ranges in sorted(self.ranges.items()):
            marker_events.append(
                (
                    to_tick(visit.performance_start + onset, _TICKS_PER_BEAT),
                    {
                        "kind": "onset",
                        "score_tick": to_tick(
                            visit.score_start + onset, _TICKS_PER_BEAT
                        ),
                        "score_group": groups[visit.score_start + onset],
                        "events": self.events[onset],
                        "ranges": [
                            {"start": start, "end": end}
                            for start, end in sorted(source_ranges)
                        ],
                    },
                )
            )
        return marker_events
