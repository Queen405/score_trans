from __future__ import annotations

from ...models.playback import MidiNoteWindow
from ...models.score import Event
from ..notation.performance_marks import event_mark_ids

_ARPEGGIO_STEP_MS = 50


def midi_note_windows(
    event: Event,
    pitches: list[int],
    before: list[int],
    after: list[int],
    *,
    start: int,
    end: int,
    bpm: int,
    ppq: int,
) -> list[MidiNoteWindow]:
    """Expand playback ornaments inside their notated event's time window."""
    duration = end - start
    # Tied notes retain their original endpoints; the exporter puts grace
    # notes on a separate channel so even an identical pitch can overlap.
    tied = event.tie_start or event.tie_stop
    grace_count = len(before) + len(after)
    grace_step = (
        min(
            max(1, round(ppq * bpm * 45 / 60_000)),
            (duration // 3) // grace_count,
        )
        if grace_count
        else 0
    )

    principal_start = start if event.tie_stop else start + len(before) * grace_step
    principal_end = end if tied else end - len(after) * grace_step
    marks = event_mark_ids(event.articulations, event.ornaments, event.technical)
    rolled = any(
        mark in marks for mark in ("arpeggio", "ascending-arpeggio", "reverse-arpeggio")
    )
    roll_step = 0
    if rolled and len(pitches) > 1 and not event.tie_stop:
        roll_step = min(
            max(1, round(ppq * bpm * _ARPEGGIO_STEP_MS / 60_000)),
            ((principal_end - principal_start) // 3) // (len(pitches) - 1),
        )
        if roll_step:
            pitches = sorted(pitches, reverse="reverse-arpeggio" in marks)

    windows = [
        MidiNoteWindow(pitch, principal_start + index * roll_step, principal_end)
        for index, pitch in enumerate(pitches)
    ]
    if grace_step:
        for notes, onset in ((before, start), (after, end - len(after) * grace_step)):
            for index, pitch in enumerate(notes):
                tick = onset + index * grace_step
                windows.append(
                    MidiNoteWindow(pitch, tick, tick + grace_step, grace=True)
                )
    return windows
