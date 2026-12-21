from __future__ import annotations
import xml.etree.ElementTree as ET
from ....models.score import (
    Event,
)
from ...notation.performance_marks import event_mark_ids, get_performance_mark


def _append_notations(
    note: ET.Element,
    event: Event,
    *,
    suppress_dynamic: bool = False,
) -> None:
    marks = _event_marks(event)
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
    _links(notations, event)
    _tuplets(notations, event)

    _marks(notations, marks)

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


def _links(notations: ET.Element, event: Event) -> None:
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


def _tuplets(notations: ET.Element, event: Event) -> None:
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


def _marks(notations: ET.Element, marks: list[str]) -> None:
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


def _event_marks(event: Event) -> list[str]:
    articulations = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    marks = event_mark_ids(
        articulations,
        list(event.ornaments),
        list(event.technical),
    )
    return marks
