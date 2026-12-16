"""把主音、倚音、装饰和连线写入同一个音符节点。"""

from __future__ import annotations
from .notations import _append_notations, _append_tied
from dataclasses import dataclass

import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import (
    Event,
    GracePosition,
    JianpuPitch,
)
from .note_values import (
    _append_pitch_xml,
    _fraction_to_type,
    _musicxml_accidental_name,
    _notated_duration,
    _tuplet_normal_notes,
)


@dataclass(frozen=True, slots=True)
class OutputLane:
    voice: str | None = None
    staff: str | None = None


def _append_grace_xml(
    parent: ET.Element,
    pitches: list[JianpuPitch],
    position: GracePosition,
    measure_key: str,
    lane: OutputLane,
) -> None:
    output_voice, output_staff = lane.voice, lane.staff
    count = len(pitches)
    for index, pitch in enumerate(pitches):
        note = ET.SubElement(parent, "note")
        grace_attributes = {
            (
                "steal-time-previous" if position == "after" else "steal-time-following"
            ): "25"
        }
        ET.SubElement(note, "grace", grace_attributes)
        written_alter = _append_pitch_xml(note, pitch, measure_key)
        if output_voice:
            ET.SubElement(note, "voice").text = output_voice
        ET.SubElement(note, "type").text = "16th"
        _accidental(note, pitch, written_alter)
        if output_staff:
            ET.SubElement(note, "staff").text = output_staff
        if count > 1:
            _grace_beams(note, index, count)


@dataclass(frozen=True, slots=True)
class NoteTiming:
    key: str
    divisions: int


def _append_event_xml(
    parent: ET.Element,
    event: Event,
    timing: NoteTiming,
    lane: OutputLane,
    *,
    suppress_dynamic: bool = False,
) -> None:
    measure_key, divisions = timing.key, timing.divisions
    if event.grace_before and event.kind == "note":
        _append_grace_xml(parent, event.grace_before, "before", measure_key, lane)
    pitches = event.pitches or [None]
    for index, pitch in enumerate(pitches):
        note, written_alter = _note_head(parent, event, pitch, index, measure_key)
        _rhythm(note, event, divisions, lane.voice)
        if index == 0:
            _beams(note, event)
        _accidental(note, pitch, written_alter)
        _time_modification(note, event)
        if lane.staff:
            ET.SubElement(note, "staff").text = lane.staff
        _chord_marks(note, event, index, suppress_dynamic)

    if event.grace_after and event.kind == "note":
        _append_grace_xml(parent, event.grace_after, "after", measure_key, lane)


def _append_lyrics(note: ET.Element, event: Event) -> None:
    lyrics = dict(event.lyrics)
    if event.lyric and 1 not in lyrics:
        lyrics[1] = event.lyric
    for verse, text in sorted(lyrics.items()):
        lyric = ET.SubElement(note, "lyric", {"number": str(verse)})
        if text.endswith("-") and len(text) > 1:
            ET.SubElement(lyric, "syllabic").text = "begin"
            text = text[:-1]
        ET.SubElement(lyric, "text").text = text


def complete_syllables(part: ET.Element) -> None:
    """按谱表、声线和歌词行连接跨小节英文音节。"""
    active: set[tuple[str, str, str]] = set()
    for note in part.iter("note"):
        for lyric in note.findall("lyric"):
            _syllable(note, lyric, active)


def _accidental(
    note: ET.Element, pitch: JianpuPitch | None, written_alter: Fraction | None
) -> None:
    if (
        pitch is not None
        and pitch.accidental_text is not None
        and written_alter is not None
    ):
        accidental_name = _musicxml_accidental_name(
            pitch.accidental_text,
            written_alter,
        )
        if accidental_name is not None:
            ET.SubElement(note, "accidental").text = accidental_name


def _note_head(
    parent: ET.Element,
    event: Event,
    pitch: JianpuPitch | None,
    index: int,
    measure_key: str,
) -> tuple[ET.Element, Fraction | None]:
    note = ET.SubElement(parent, "note")
    if event.kind == "rest" and event.hidden:
        note.set("print-object", "no")
    if index > 0:
        ET.SubElement(note, "chord")
    if event.kind == "rest" or pitch is None:
        rest_attributes = {"measure": "yes"} if event.measure_rest else {}
        ET.SubElement(note, "rest", rest_attributes)
        written_alter: Fraction | None = None
    else:
        written_alter = _append_pitch_xml(note, pitch, measure_key)
    return note, written_alter


def _rhythm(
    note: ET.Element, event: Event, divisions: int, output_voice: str | None
) -> None:
    duration_units = max(1, int(event.duration * divisions))
    ET.SubElement(note, "duration").text = str(duration_units)
    if event.tie_start:
        ET.SubElement(note, "tie", {"type": "start"})
    if event.tie_stop:
        ET.SubElement(note, "tie", {"type": "stop"})
    if output_voice:
        ET.SubElement(note, "voice").text = output_voice
    note_type, dot_count = _fraction_to_type(_notated_duration(event))
    ET.SubElement(note, "type").text = note_type
    for _dot in range(dot_count):
        ET.SubElement(note, "dot")


def _beams(note: ET.Element, event: Event) -> None:
    seen_beams: set[tuple[str, str]] = set()
    for beam in event.beams:
        key = (beam.number, beam.status)
        if key in seen_beams:
            continue
        seen_beams.add(key)
        ET.SubElement(
            note,
            "beam",
            {"number": beam.number},
        ).text = beam.status


def _time_modification(note: ET.Element, event: Event) -> None:
    if event.tuplet_count:
        normal_notes = event.tuplet_normal_count or _tuplet_normal_notes(
            event.tuplet_count
        )
        if normal_notes != event.tuplet_count:
            time_mod = ET.SubElement(note, "time-modification")
            ET.SubElement(time_mod, "actual-notes").text = str(event.tuplet_count)
            ET.SubElement(time_mod, "normal-notes").text = str(normal_notes)


def _syllable(
    note: ET.Element, lyric: ET.Element, active: set[tuple[str, str, str]]
) -> None:
    key = (
        note.findtext("staff", "1"),
        note.findtext("voice", "1"),
        lyric.get("number", "1"),
    )
    syllable = lyric.find("syllabic")
    if syllable is None:
        syllable = ET.Element("syllabic")
        syllable.text = "end" if key in active else "single"
        lyric.insert(0, syllable)
        active.discard(key)
    else:
        syllable.text = "middle" if key in active else "begin"
        active.add(key)


def _grace_beams(note: ET.Element, index: int, count: int) -> None:
    status = "begin" if index == 0 else "end" if index == count - 1 else "continue"
    for number in ("1", "2"):
        ET.SubElement(note, "beam", {"number": number}).text = status


def _chord_marks(
    note: ET.Element, event: Event, index: int, suppress_dynamic: bool
) -> None:
    if index == 0:
        _append_notations(note, event, suppress_dynamic=suppress_dynamic)
    elif event.tie_stop or event.tie_start:
        _append_tied(ET.SubElement(note, "notations"), event)
    if index == 0 and event.kind == "note":
        _append_lyrics(note, event)
