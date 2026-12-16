"""把主音、倚音、装饰和连线写入同一个音符节点。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import (
    Event,
    GracePosition,
    JianpuPitch,
)
from ...notation.performance_marks import event_mark_ids, get_performance_mark
from .note_values import (
    _append_pitch_xml,
    _fraction_to_type,
    _musicxml_accidental_name,
    _notated_duration,
    _tuplet_normal_notes,
)


def _append_grace_xml(
    parent: ET.Element,
    pitches: list[JianpuPitch],
    position: GracePosition,
    measure_key: str,
    *,
    output_voice: str | None,
    output_staff: str | None,
) -> None:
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
        if pitch.accidental_text is not None and written_alter is not None:
            accidental_name = _musicxml_accidental_name(
                pitch.accidental_text, written_alter
            )
            if accidental_name is not None:
                ET.SubElement(note, "accidental").text = accidental_name
        if output_staff:
            ET.SubElement(note, "staff").text = output_staff
        if count > 1:
            status = (
                "begin" if index == 0 else "end" if index == count - 1 else "continue"
            )
            for number in ("1", "2"):
                ET.SubElement(note, "beam", {"number": number}).text = status


def _append_event_xml(
    parent: ET.Element,
    event: Event,
    measure_key: str,
    divisions: int,
    *,
    suppress_dynamic: bool = False,
    output_voice: str | None = None,
    output_staff: str | None = None,
) -> None:
    if event.grace_before and event.kind == "note":
        _append_grace_xml(
            parent,
            event.grace_before,
            "before",
            measure_key,
            output_voice=output_voice,
            output_staff=output_staff,
        )
    pitches = event.pitches or [None]
    for index, pitch in enumerate(pitches):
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
        if index == 0:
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
        if event.tuplet_count:
            normal_notes = event.tuplet_normal_count or _tuplet_normal_notes(
                event.tuplet_count
            )
            if normal_notes != event.tuplet_count:
                time_mod = ET.SubElement(note, "time-modification")
                ET.SubElement(time_mod, "actual-notes").text = str(event.tuplet_count)
                ET.SubElement(time_mod, "normal-notes").text = str(normal_notes)
        if output_staff:
            ET.SubElement(note, "staff").text = output_staff
        if index == 0:
            _append_notations(note, event, suppress_dynamic=suppress_dynamic)
        elif event.tie_stop or event.tie_start:
            _append_tied(ET.SubElement(note, "notations"), event)
        if index == 0 and event.kind == "note":
            _append_lyrics(note, event)

    if event.grace_after and event.kind == "note":
        _append_grace_xml(
            parent,
            event.grace_after,
            "after",
            measure_key,
            output_voice=output_voice,
            output_staff=output_staff,
        )


def _append_notations(
    note: ET.Element,
    event: Event,
    *,
    suppress_dynamic: bool = False,
) -> None:
    articulations = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    marks = event_mark_ids(
        articulations,
        list(event.ornaments),
        list(event.technical),
    )
    if not any(
        (
            marks,
            event.tie_start,
            event.tie_stop,
            event.slur_start,
            event.slur_stop,
            event.slide_start,
            event.slide_stop,
            event.trill_start,
            event.trill_stop,
            event.tuplet_start,
            event.tuplet_stop,
            event.tuplet_spans,
            event.dynamic if not suppress_dynamic else None,
        )
    ):
        return

    notations = ET.SubElement(note, "notations")
    _append_tied(notations, event)
    if event.slur_stop:
        ET.SubElement(notations, "slur", {"type": "stop"})
    if event.slur_start:
        ET.SubElement(notations, "slur", {"type": "start"})
    if event.slide_stop:
        ET.SubElement(notations, "slide", {"type": "stop"})
    if event.slide_start:
        ET.SubElement(notations, "slide", {"type": "start"})
    if event.trill_stop:
        ET.SubElement(notations, "wavy-line", {"type": "stop"})
    if event.trill_start:
        ET.SubElement(notations, "wavy-line", {"type": "start"})
    if event.tuplet_spans:
        for span in event.tuplet_spans:
            if span.start:
                ET.SubElement(
                    notations,
                    "tuplet",
                    {"type": "start", "number": span.number},
                )
        for span in reversed(event.tuplet_spans):
            if span.stop:
                ET.SubElement(
                    notations,
                    "tuplet",
                    {"type": "stop", "number": span.number},
                )
    else:
        if event.tuplet_start:
            ET.SubElement(notations, "tuplet", {"type": "start"})
        if event.tuplet_stop:
            ET.SubElement(notations, "tuplet", {"type": "stop"})

    groups: dict[str, ET.Element] = {}
    for mark_id in marks:
        mark = get_performance_mark(mark_id)
        if mark is None or mark.musicxml_section is None:
            continue
        if mark.musicxml_section == "notations":
            direction = {"ascending-arpeggio": "up", "reverse-arpeggio": "down"}.get(
                mark.id
            )
            attributes = {"direction": direction} if direction else {}
            ET.SubElement(notations, mark.musicxml_name or mark.id, attributes)
            continue
        group = groups.get(mark.musicxml_section)
        if group is None:
            group = ET.SubElement(notations, mark.musicxml_section)
            groups[mark.musicxml_section] = group
        _append_mark_xml(group, mark_id)

    if event.dynamic and not suppress_dynamic:
        dynamics = ET.SubElement(notations, "dynamics")
        ET.SubElement(dynamics, event.dynamic)


def _append_tied(notations: ET.Element, event: Event) -> None:
    if event.tie_stop:
        ET.SubElement(notations, "tied", {"type": "stop"})
    if event.tie_start:
        ET.SubElement(notations, "tied", {"type": "start"})


def _append_mark_xml(parent: ET.Element, mark_id: str) -> None:
    mark = get_performance_mark(mark_id)
    if mark is None:
        return
    if mark.custom_musicxml:
        element_name = {
            "articulations": "other-articulation",
            "ornaments": "other-ornament",
        }.get(mark.musicxml_section or "", "other-technical")
        ET.SubElement(parent, element_name).text = mark.custom_musicxml
        return
    name = mark.musicxml_name or mark.id
    if mark_id == "tremolo":
        ET.SubElement(parent, "tremolo", {"type": "single"}).text = "3"
        return
    if mark_id in {"natural-harmonic", "artificial-harmonic"}:
        harmonic = ET.SubElement(parent, "harmonic")
        ET.SubElement(
            harmonic,
            "natural" if mark_id == "natural-harmonic" else "artificial",
        )
        return
    if mark_id.startswith("fingering-"):
        ET.SubElement(parent, "fingering").text = mark_id.rsplit("-", 1)[-1]
        return
    ET.SubElement(parent, name)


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
