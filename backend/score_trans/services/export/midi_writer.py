"""按轨道写入 MIDI。延音链不跨轨道，倚音使用独立轨道，防止播放器重排定位标记。"""

from __future__ import annotations

import json
from pathlib import Path

import mido

from score_trans.config.settings import (
    MIDI_DEFAULT_VELOCITY,
    MIDI_TICKS_PER_BEAT,
)

from ...domain.notation.measure_meter import effective_meter
from ...models.common.errors import NoPlayableNotesError
from ...models.playback import MidiNoteWindow, PlaybackTextSource
from ...models.score import DEFAULT_TEMPO, Event, JianpuScore
from .midi_timeline import MidiTimeline, build_timeline

_TICKS_PER_BEAT = MIDI_TICKS_PER_BEAT
_MIDI_GRACE_CHANNEL = 1  # Principal notes use channel 0.
_TimedMidiMessage = tuple[int, int, mido.Message | mido.MetaMessage]
# note, staff, voice -> (current note-off tick, message index)
_ActiveTies = dict[tuple[int, str | None, str], tuple[int, int]]


def _midi_time_signature_denominator(beat_type: int) -> int:
    """MIDI time_signature 的 denominator 必须是 2 的幂（1,2,4,8,16,32）。

    简谱的 beat_type 通常是 2/4/8/16，直接用；非标准值回退到最近的 2 的幂。
    """
    for power in (1, 2, 4, 8, 16, 32):
        if beat_type == power:
            return power
    for power in (1, 2, 4, 8, 16, 32):
        if beat_type <= power:
            return power
    return 32


def _append_midi_event_messages(
    messages: list[_TimedMidiMessage],
    grace_messages: list[_TimedMidiMessage],
    *,
    event: Event,
    windows: list[MidiNoteWindow],
    active_ties: _ActiveTies,
) -> None:
    """Emit one attack per tie chain while retaining per-event source metadata."""
    for window in windows:
        note, start, end = window.pitch, window.start_tick, window.end_tick
        channel = _MIDI_GRACE_CHANNEL if window.grace else 0
        tie_key = (note, event.staff, event.voice or "1")
        pending = None if window.grace else active_ties.get(tie_key)
        if event.tie_stop and pending is not None and pending[0] == start:
            # The previous note-off was already appended. Move it to the end of
            # the tie chain instead of emitting another note-on for this event.
            _previous_end, off_index = pending
            _tick, priority, off_message = messages[off_index]
            messages[off_index] = (end, priority, off_message)
            if event.tie_start:
                active_ties[tie_key] = (end, off_index)
            else:
                del active_ties[tie_key]
            continue

        if not window.grace:
            active_ties.pop(tie_key, None)
        destination = grace_messages if window.grace else messages
        destination.append(
            (
                start,
                2,
                mido.Message(
                    "note_on",
                    channel=channel,
                    note=note,
                    velocity=MIDI_DEFAULT_VELOCITY,
                ),
            )
        )
        destination.append(
            (end, 1, mido.Message("note_off", channel=channel, note=note, velocity=0))
        )
        if event.tie_start and not window.grace:
            active_ties[tie_key] = (end, len(messages) - 1)


def _write_midi_track_messages(
    track: mido.MidiTrack, messages: list[_TimedMidiMessage], end_tick: int
) -> None:
    cursor = 0
    for tick, _, message in sorted(messages, key=lambda item: (item[0], item[1])):
        track.append(message.copy(time=tick - cursor))
        cursor = tick
    track.append(mido.MetaMessage("end_of_track", time=max(0, end_tick - cursor)))


def _time_signature_message(numerator: int, beat_type: int) -> mido.MetaMessage:
    return mido.MetaMessage(
        "time_signature",
        numerator=numerator,
        denominator=_midi_time_signature_denominator(beat_type),
        clocks_per_click=24,
        notated_32nd_notes_per_beat=8,
    )


def _initial_time_signature(score: JianpuScore) -> _TimedMidiMessage:
    first_measure = score.measures[0] if score.measures else None
    numerator, denominator = (
        effective_meter(first_measure)
        if first_measure is not None
        else (score.beats, score.beat_type)
    )
    return 0, 0, _time_signature_message(numerator, denominator)


def _first_track_metadata(timeline: MidiTimeline) -> list[_TimedMidiMessage]:
    score = timeline.tracks[0].score
    messages: list[_TimedMidiMessage] = []
    messages.extend(
        (
            tick,
            0,
            mido.MetaMessage(
                "marker",
                text="score-trans-playback:"
                + json.dumps(data, ensure_ascii=True, separators=(",", ":")),
            ),
        )
        for tick, data in timeline.markers
    )

    current_bpm = score.tempo or DEFAULT_TEMPO
    messages.append(
        (
            0,
            0,
            mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(current_bpm)),
        )
    )
    messages.append(_initial_time_signature(score))

    for tick, bpm in timeline.tempo_changes:
        messages.append(
            (tick, 0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm)))
        )
    for tick, beats, beat_type in timeline.time_changes:
        messages.append((tick, 0, _time_signature_message(beats, beat_type)))
    return messages


def write_midi(
    scores: list[JianpuScore],
    output_path: Path,
    *,
    text_source: PlaybackTextSource | None,
    require_playable_notes: bool,
) -> Path:
    timeline = build_timeline(scores, text_source)
    if require_playable_notes and not any(track.notes for track in timeline.tracks):
        raise NoPlayableNotesError("没有可试听的音符")
    mid = mido.MidiFile(ticks_per_beat=_TICKS_PER_BEAT)
    grace_messages: list[_TimedMidiMessage] = []
    for part_index, part in enumerate(timeline.tracks):
        score = part.score
        track = mido.MidiTrack()
        mid.tracks.append(track)
        track_name = score.part_name or f"Part {part_index + 1}"
        try:
            track_name.encode("latin-1")
        except UnicodeEncodeError:
            track_name = f"Part {part_index + 1}"
        track.append(mido.MetaMessage("track_name", name=track_name, time=0))

        messages = _first_track_metadata(timeline) if part_index == 0 else []
        active_ties: _ActiveTies = {}
        for event, windows in part.notes:
            _append_midi_event_messages(
                messages,
                grace_messages,
                event=event,
                windows=windows,
                active_ties=active_ties,
            )
        _write_midi_track_messages(track, messages, timeline.final_tick)

    if grace_messages:
        # Keep each track on one channel. Otherwise the player splits the
        # first track and its delta-based score markers shift in time.
        track = mido.MidiTrack([mido.MetaMessage("track_name", name="Grace notes")])
        _write_midi_track_messages(track, grace_messages, timeline.final_tick)
        mid.tracks.append(track)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    mid.save(str(output_path))
    return output_path
