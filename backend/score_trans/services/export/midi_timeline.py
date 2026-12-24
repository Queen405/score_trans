"""展开反复并确定每个音符的发声窗口。轨道与定位标记从同一次遍历生成。"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from score_trans.config.settings import MIDI_TICKS_PER_BEAT

from ...domain.notation.constants import KEY_TO_TONIC, MAJOR_SCALE
from ...domain.playback.midi_ornaments import MidiTiming, midi_note_windows
from ...domain.playback.playback_timeline import (
    event_onsets,
    playback_visits,
    score_onset_groups,
    score_parts,
    to_tick,
)
from ...models.playback import (
    MeasureVisit,
    MidiNoteWindow,
    PlaybackEvent,
    PlaybackTextSource,
)
from ...models.score import DEFAULT_TEMPO, Event, JianpuPitch, JianpuScore, Measure
from .midi_markers import Marker, MeasureMarkers, document_marker

_TICKS_PER_BEAT = MIDI_TICKS_PER_BEAT


@dataclass(slots=True)
class MidiTrack:
    score: JianpuScore
    notes: list[tuple[Event, list[MidiNoteWindow]]] = field(default_factory=list)


@dataclass(slots=True)
class MidiTimeline:
    tracks: list[MidiTrack]
    markers: list[Marker]
    tempo_changes: list[tuple[int, int]]
    final_tick: int


def _pitch_to_midi(pitch: JianpuPitch, key: str) -> int:
    if pitch.midi is not None:
        midi = pitch.midi
    else:
        tonic = KEY_TO_TONIC.get(key, 0)
        base_semitone = MAJOR_SCALE[pitch.degree - 1] if 1 <= pitch.degree <= 7 else 0
        midi = 60 + tonic + base_semitone + pitch.accidental + pitch.octave * 12
    if midi.denominator != 1:
        raise ValueError("MIDI 导出暂不支持微音程：需要 pitch bend 通道分配")
    return int(midi)


def _midi_pitches(pitches: list[JianpuPitch], key: str) -> list[int]:
    return [max(0, min(127, _pitch_to_midi(pitch, key))) for pitch in pitches]


def merge_scores_by_part(scores: list[JianpuScore]) -> list[JianpuScore]:
    """按每个源页内的分谱顺序合并轨道。"""
    return [
        replace(part[0], measures=[m for score in part for m in score.measures])
        for part in score_parts(scores)
    ]


def _validate_pitches(scores: list[JianpuScore]) -> None:
    # 即使反复跳过了某个小节，也必须对整谱执行相同的微音程校验。
    for score in scores:
        for measure in score.measures:
            for event in measure.events:
                for pitch in (
                    *event.pitches,
                    *event.grace_before,
                    *event.grace_after,
                ):
                    _pitch_to_midi(
                        pitch,
                        getattr(measure, "target_key", score.target_key),
                    )


def _schedule_measure(
    track: MidiTrack,
    markers: MeasureMarkers,
    measure: Measure,
    *,
    visit: MeasureVisit,
    visit_index: int,
    part_index: int,
    bpm: int,
    text_source: PlaybackTextSource | None,
) -> None:
    for event_index, (onset, event) in enumerate(event_onsets(measure)):
        if event.kind != "note" or not event.pitches:
            continue
        source_range = text_source.event_ranges.get(id(event)) if text_source else None
        event_ranges = (source_range,) if source_range is not None else ()
        start = to_tick(visit.performance_start + onset, _TICKS_PER_BEAT)
        end = max(
            start + 1,
            to_tick(
                visit.performance_start + onset + event.duration,
                _TICKS_PER_BEAT,
            ),
        )
        interval = PlaybackEvent(
            f"{visit_index}:{part_index}:{event_index}",
            part_index,
            event.staff,
            event.voice or "1",
            start,
            end,
            event_ranges,
        )
        windows = midi_note_windows(
            event,
            _midi_pitches(event.pitches, measure.target_key),
            _midi_pitches(event.grace_before, measure.target_key),
            _midi_pitches(event.grace_after, measure.target_key),
            MidiTiming(start, end, bpm, _TICKS_PER_BEAT),
        )
        track.notes.append((event, windows))
        markers.add(onset, interval, windows)


def _source_tempo_map(
    cells: list[list[Measure | None]], initial: int
) -> list[tuple[int, bool]]:
    """线性谱面中的速度与是否显式声明；继承值不算新的声明。"""
    result: list[tuple[int, bool]] = []
    tempo = initial
    for index, cell in enumerate(cells):
        measure = cell[0]
        explicit = index == 0
        if measure is not None:
            explicit = (
                explicit
                or measure.tempo_declared
                or (measure.tempo is not None and measure.tempo != tempo)
            )
            tempo = measure.tempo or tempo
        result.append((tempo, explicit))
    return result


def build_timeline(
    scores: list[JianpuScore], text_source: PlaybackTextSource | None
) -> MidiTimeline:
    rendered_scores = merge_scores_by_part(scores) if scores else [JianpuScore()]
    _validate_pitches(rendered_scores)
    measure_count = max((len(s.measures) for s in rendered_scores), default=0)
    cells = [
        [s.measures[i] if i < len(s.measures) else None for s in rendered_scores]
        for i in range(measure_count)
    ]
    visits = playback_visits(cells)
    groups = score_onset_groups(cells)
    source_tempos = _source_tempo_map(cells, rendered_scores[0].tempo or DEFAULT_TEMPO)

    tracks = [MidiTrack(score) for score in rendered_scores]
    changes = []
    markers = [document_marker(text_source)]
    current_bpm = rendered_scores[0].tempo or DEFAULT_TEMPO
    final_tick = 0
    for visit_index, visit in enumerate(visits):
        start = to_tick(visit.performance_start, _TICKS_PER_BEAT)
        final_tick = to_tick(visit.performance_start + visit.duration, _TICKS_PER_BEAT)
        if final_tick <= start:
            continue
        bpm, explicit_tempo = source_tempos[visit.source_index]
        cell = cells[visit.source_index]
        if cell[0] is not None and explicit_tempo and bpm != current_bpm:
            changes.append((start, bpm))
            current_bpm = bpm
        group = MeasureMarkers()
        for part_index, measure in enumerate(cell):
            if measure is not None:
                _schedule_measure(
                    tracks[part_index],
                    group,
                    measure,
                    visit=visit,
                    visit_index=visit_index,
                    part_index=part_index,
                    bpm=bpm,
                    text_source=text_source,
                )
        markers.extend(group.markers(visit, groups))
    return MidiTimeline(tracks, markers, changes, final_tick)
