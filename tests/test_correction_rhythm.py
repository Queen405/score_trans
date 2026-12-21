from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import xml.etree.ElementTree as ET

import mido
import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml, musicxml_to_jianpu
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.services.correct.entity_service import CorrectableEntity
from score_trans.services.correct.musicxml_patch import (
    apply_candidate_selections,
    apply_deletions,
)
from score_trans.services.export.export_service import ExportService


def entity(tag: str, locator: str, shape: str = "", candidates=()) -> CorrectableEntity:
    return CorrectableEntity(
        locator,
        "1",
        1,
        tag,
        shape,
        0.9,
        (0, 0, 1, 1),
        False,
        "id",
        locator,
        "",
        candidates=candidates,
    )


def note(
    id: str,
    step: str = "C",
    duration: int = 1,
    kind: str = "quarter",
    voice: str = "1",
    mod: str = "",
    notation: str = "",
    dots: int = 0,
    rest: bool = False,
    chord: bool = False,
) -> str:
    pitch = (
        "<rest/>" if rest else f"<pitch><step>{step}</step><octave>4</octave></pitch>"
    )
    return (
        f'<note id="{id}">'
        + ("<chord/>" if chord else "")
        + pitch
        + f"<duration>{duration}</duration><voice>{voice}</voice><type>{kind}</type>"
        + "<dot/>" * dots
        + mod
        + (f"<notations>{notation}</notations>" if notation else "")
        + "</note>"
    )


def score(body: str, divisions: int = 12, next_body: str = "") -> str:
    return (
        '<score-partwise><part-list><score-part id="P1"><part-name>P</part-name>'
        '</score-part></part-list><part id="P1"><measure number="1">'
        f"<attributes><divisions>{divisions}</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
        + body
        + "</measure>"
        + (f'<measure number="2">{next_body}</measure>' if next_body else "")
        + "</part></score-partwise>"
    )


def modifier(actual: int = 3, normal: int = 2) -> str:
    return f"<time-modification><actual-notes>{actual}</actual-notes><normal-notes>{normal}</normal-notes></time-modification>"


def group(
    kind: str = "16th", duration: int = 2, locator: str = "tu-s1-i9", voice: str = "1"
) -> str:
    return "".join(
        note(
            f"st__n-s1-i{i + 1}__{locator}",
            step,
            duration,
            kind,
            voice,
            modifier(),
            '<tuplet type="start" number="1"/>'
            if i == 0
            else '<tuplet type="stop" number="1"/>'
            if i == 2
            else "",
        )
        for i, step in enumerate("CDE")
    )


def timings(xml: str, voice: str | None = None):
    return [
        (event.start, event.duration)
        for part in musicxml_to_scores(xml)
        for measure in part.measures
        for event in measure.events
        if event.kind == "note" and (voice is None or event.voice == voice)
    ]


@pytest.mark.parametrize(
    ("kind", "raw", "expected"),
    [
        ("16th", 2, Fraction(1, 4)),
        ("eighth", 4, Fraction(1, 2)),
        ("quarter", 8, Fraction(1)),
    ],
)
def test_triplet_delete_restores_nominal_duration(kind, raw, expected, tmp_path: Path):
    loc = "tu-s1-i9"
    e = entity("tuplet", loc, "TUPLET_THREE")
    xml = score(group(kind, raw) + note("last", "F", 12))
    changed = apply_deletions(xml, [loc], {loc: e})
    assert "<time-modification>" not in changed and "<tuplet " not in changed
    assert timings(changed) == [(i * expected, expected) for i in range(3)] + [
        (3 * expected, Fraction(1))
    ]
    text = musicxml_to_jianpu(changed)
    assert "1/6$" not in text
    assert timings(jianpu_to_musicxml(text)) == timings(changed)
    scores = [p.score for p in parse_jianpu_parts(text)]
    midi = mido.MidiFile(
        ExportService().export_midi_scores(scores, tmp_path / "out.mid")
    )
    tick = 0
    attacks = []
    for msg in midi.tracks[0]:
        tick += msg.time
        if msg.type == "note_on" and msg.velocity:
            attacks.append(tick)
    assert attacks == [round(i * expected * midi.ticks_per_beat) for i in range(4)]
    assert apply_deletions(xml, [], {loc: e}) == apply_deletions(xml, [], {})


def test_mixed_triplet_dots_and_backup_keep_other_voice_in_place():
    loc = "tu-s1-i9"
    e = entity("tuplet", loc, "TUPLET_THREE")
    body = (
        note(
            "a__" + loc,
            "C",
            6,
            "eighth",
            mod=modifier(),
            notation='<tuplet type="start"/>',
            dots=1,
        )
        + note(
            "b__" + loc,
            "D",
            2,
            "16th",
            mod=modifier(),
            notation='<tuplet type="stop"/>',
        )
        + note("later", "E", 12)
        + "<backup><duration>20</duration></backup>"
        + note("bass", "G", 12, voice="2")
        + "<forward><duration>6</duration><voice>2</voice></forward>"
        + note("bass2", "A", 6, "eighth", "2")
    )
    changed = apply_deletions(score(body), [loc], {loc: e})
    assert timings(changed, "1") == [
        (Fraction(0), Fraction(3, 4)),
        (Fraction(3, 4), Fraction(1, 4)),
        (Fraction(1), Fraction(1)),
    ]
    assert timings(changed, "2") == [
        (Fraction(0), Fraction(1)),
        (Fraction(3, 2), Fraction(1, 2)),
    ]
    assert ET.fromstring(changed).findtext(".//backup/duration") == "24"


def test_fractional_divisions_are_exact_and_restored_for_next_measure():
    loc = "tu-s1-i9"
    e = entity("tuplet", loc, "TUPLET_THREE")
    xml = score(group("eighth", 1), 3, note("next", "F", 3))
    changed = apply_deletions(xml, [loc], {loc: e})
    root = ET.fromstring(changed)
    first, second = root.findall(".//measure")
    assert first.findtext("attributes/divisions") == "6"
    assert [n.findtext("duration") for n in first.findall("note")] == ["3"] * 3
    assert second.findtext("attributes/divisions") == "3"
    assert second.findtext("note/duration") == "3"
    assert timings(changed)[-1] == (Fraction(0), Fraction(1))


def test_cross_voice_provenance_does_not_leave_ratio():
    loc = "tu-s1-i9"
    e = entity("tuplet", loc, "TUPLET_THREE")
    xml = score(
        note(
            "a__" + loc,
            "C",
            2,
            "16th",
            mod=modifier(),
            notation='<tuplet type="start"/>',
        )
        + "<backup><duration>2</duration></backup>"
        + note("b__" + loc, "D", 2, "16th", "2", modifier(), '<tuplet type="stop"/>')
        + "<backup><duration>2</duration></backup>"
        + note("unaffected", "E", 12, voice="3")
    )
    changed = apply_deletions(xml, [loc], {loc: e})
    assert "<time-modification>" not in changed
    assert (
        timings(changed, "1")
        == timings(changed, "2")
        == [(Fraction(0), Fraction(1, 4))]
    )
    assert timings(changed, "3") == [(Fraction(0), Fraction(1))]


def test_nested_tuplet_keeps_other_group_and_exact_ratio():
    outer = "tu-s1-i9"
    inner = "tu-s1-i10"
    start_outer = '<tuplet number="1" type="start"><tuplet-actual><tuplet-number>3</tuplet-number></tuplet-actual><tuplet-normal><tuplet-number>2</tuplet-number></tuplet-normal></tuplet>'
    start_inner = '<tuplet number="2" type="start"><tuplet-actual><tuplet-number>6</tuplet-number></tuplet-actual><tuplet-normal><tuplet-number>4</tuplet-number></tuplet-normal></tuplet>'
    xml = score(
        note("a__" + outer, "C", 6, "eighth", mod=modifier(), notation=start_outer)
        + note(
            "b__" + outer + "__" + inner,
            "D",
            4,
            "eighth",
            mod=modifier(18, 8),
            notation=start_inner,
        )
        + note(
            "c__" + outer + "__" + inner,
            "E",
            4,
            "eighth",
            mod=modifier(18, 8),
            notation='<tuplet type="stop" number="2"/>',
        )
        + note(
            "d__" + outer,
            "F",
            6,
            "eighth",
            mod=modifier(),
            notation='<tuplet type="stop" number="1"/>',
        ),
        18,
    )
    changed = apply_deletions(
        xml, [outer], {outer: entity("tuplet", outer, "TUPLET_THREE")}
    )
    root = ET.fromstring(changed)
    assert {t.get("number") for t in root.iter("tuplet")} == {"2"}
    assert [
        n.findtext("time-modification/actual-notes") for n in root.iter("note")
    ] == [None, "6", "6", None]
    assert [d for _, d in timings(changed)] == [
        Fraction(1, 2),
        Fraction(1, 3),
        Fraction(1, 3),
        Fraction(1, 2),
    ]


def test_ambiguous_tuplet_is_rejected_instead_of_partial_patch():
    loc = "tu-s1-i9"
    xml = score(
        note(
            "a__" + loc,
            "C",
            2,
            "16th",
            mod=modifier(),
            notation='<tuplet type="start"/>',
        )
        + note("unknown", "D", 2, "16th", mod=modifier())
    )
    with pytest.raises(ValueError, match="成员可能不完整"):
        apply_deletions(xml, [loc], {loc: entity("tuplet", loc, "TUPLET_THREE")})


def test_deleted_head_becomes_visible_rest_and_rest_deletion_preserves_other_lane():
    xml = score(
        note("head", "C", 12)
        + note("rest", "D", 12, rest=True)
        + note("later", "E", 12)
        + "<backup><duration>36</duration></backup>"
        + note("bass", "G", 12, voice="2")
    )
    entities = {"head": entity("head", "head"), "rest": entity("rest", "rest")}
    changed = apply_deletions(xml, ["head", "rest"], entities)
    assert timings(changed, "1") == [(Fraction(1), Fraction(1))]
    assert timings(changed, "2") == [(Fraction(0), Fraction(1))]
    text = musicxml_to_jianpu(changed)
    assert "0 3" in text
    assert timings(jianpu_to_musicxml(text)) == timings(changed)


def test_dot_removal_and_type_candidate_use_same_exact_timeline():
    xml = score(
        note("a__dot", "C", 3, "quarter", dots=1)
        + note("b", "D", 2)
        + "<backup><duration>5</duration></backup>"
        + note("bass", "G", 2, voice="2"),
        2,
    )
    dot = entity("augmentation-dot", "dot")
    changed = apply_deletions(xml, ["dot"], {"dot": dot})
    assert timings(changed, "1") == [
        (Fraction(0), Fraction(1)),
        (Fraction(1), Fraction(1)),
    ]
    assert timings(changed, "2") == [(Fraction(0), Fraction(1))]
    head = entity("head", "b", "NOTEHEAD_BLACK", (("NOTEHEAD_VOID", 0.7, "test"),))
    changed = apply_candidate_selections(
        changed, {"head": "NOTEHEAD_VOID"}, {"head": head}
    )
    assert timings(changed, "1") == [
        (Fraction(0), Fraction(1)),
        (Fraction(1), Fraction(2)),
    ]
    assert timings(changed, "2") == [(Fraction(0), Fraction(1))]


def test_rest_deletion_moves_tuplet_start_to_surviving_member():
    loc = "tu-s1-i9"
    xml = score(
        note(
            "rest__" + loc,
            duration=2,
            kind="16th",
            mod=modifier(),
            notation='<tuplet type="start"/>',
            rest=True,
        )
        + note("b__" + loc, "D", 2, "16th", mod=modifier())
        + note(
            "c__" + loc,
            "E",
            2,
            "16th",
            mod=modifier(),
            notation='<tuplet type="stop"/>',
        )
    )
    changed = apply_deletions(xml, ["rest"], {"rest": entity("rest", "rest")})
    root = ET.fromstring(changed)
    first = root.find(".//note")
    assert first.find("notations/tuplet").get("type") == "start"
    assert timings(changed) == [
        (Fraction(0), Fraction(1, 6)),
        (Fraction(1, 6), Fraction(1, 6)),
    ]


def test_deleted_sextuplet_is_not_reinferred_by_musicxml_parser():
    locator = "tu-s1-i9"
    body = ""
    for i, step in enumerate("CDEFGA"):
        status = "begin" if i == 0 else "end" if i == 5 else "continue"
        member = note(
            f"n{i}__{locator}",
            step,
            2,
            "16th",
            mod=modifier(6, 4),
            notation='<tuplet type="start"/>'
            if i == 0
            else '<tuplet type="stop"/>'
            if i == 5
            else "",
        )
        body += member.replace(
            "</note>",
            f'<beam number="1">{status}</beam><beam number="2">{status}</beam></note>',
        )
    xml = score(body).replace("<beats>4</beats>", "<beats>1</beats>")
    changed = apply_deletions(
        xml, [locator], {locator: entity("tuplet", locator, "TUPLET_SIX")}
    )
    assert [d for _, d in timings(changed)] == [Fraction(1, 4)] * 6
    assert "s1 s2 s3 s4 s5 s6" in musicxml_to_jianpu(changed)
    assert "$123456$" in musicxml_to_jianpu(xml)


def test_delete_tuplet_and_dot_in_either_order_restore_same_duration():
    locator = "tu-s1-i9"
    xml = score(
        note(
            "a__dot__" + locator,
            "C",
            6,
            "eighth",
            mod=modifier(),
            notation='<tuplet type="start"/>',
            dots=1,
        )
        + note(
            "b__" + locator,
            "D",
            2,
            "16th",
            mod=modifier(),
            notation='<tuplet type="stop"/>',
        )
    )
    entities = {
        "dot": entity("augmentation-dot", "dot"),
        locator: entity("tuplet", locator, "TUPLET_THREE"),
    }
    a = apply_deletions(xml, ["dot", locator], entities)
    b = apply_deletions(xml, [locator, "dot"], entities)
    assert a == b
    assert [duration for _, duration in timings(a)] == [Fraction(1, 2), Fraction(1, 4)]


def test_delete_chord_leader_preserves_tuplet_boundary_and_other_pitch():
    locator = "tu-s1-i9"
    xml = score(
        note(
            "head__" + locator,
            "C",
            2,
            "16th",
            mod=modifier(),
            notation='<tuplet type="start"/>',
        )
        + note("follower__" + locator, "E", 2, "16th", mod=modifier(), chord=True)
        + note(
            "other__" + locator,
            "D",
            2,
            "16th",
            mod=modifier(),
            notation='<tuplet type="stop"/>',
        )
    )
    changed = apply_deletions(xml, ["head"], {"head": entity("head", "head")})
    root = ET.fromstring(changed)
    first = root.find(".//note")
    assert first.find("chord") is None
    assert first.findtext("pitch/step") == "E"
    assert first.find("notations/tuplet").get("type") == "start"
    assert timings(changed) == [
        (Fraction(0), Fraction(1, 6)),
        (Fraction(1, 6), Fraction(1, 6)),
    ]


def test_rest_candidate_fractional_units_are_not_rounded():
    xml = score(
        note("rest", duration=3, rest=True) + note("next", "D", 3),
        3,
        note("nextbar", "E", 3),
    )
    e = entity("rest", "rest", "QUARTER_REST", (("EIGHTH_REST", 0.7, "test"),))
    changed = apply_candidate_selections(xml, {"rest": "EIGHTH_REST"}, {"rest": e})
    root = ET.fromstring(changed)
    a, b = root.findall(".//measure")
    assert a.findtext("attributes/divisions") == "6"
    assert a.findtext("note/duration") == "3"
    assert b.findtext("attributes/divisions") == "3"
    assert timings(changed) == [
        (Fraction(1, 2), Fraction(1)),
        (Fraction(0), Fraction(1)),
    ]


def test_unlabelled_forward_moves_with_edited_second_voice():
    loc = "tu-s1-i9"
    body = (
        note("bass", "G", 12, voice="1")
        + "<backup><duration>12</duration></backup>"
        + group(voice="2")
        + "<forward><duration>6</duration></forward>"
        + note("next", "F", 6, "eighth", "2")
    )
    changed = apply_deletions(
        score(body), [loc], {loc: entity("tuplet", loc, "TUPLET_THREE")}
    )
    assert timings(changed, "1") == [(Fraction(0), Fraction(1))]
    assert timings(changed, "2")[-1] == (Fraction(5, 4), Fraction(1, 2))
    root = ET.fromstring(changed)
    assert len(root.findall(".//backup")) == 1
    assert [f.text for f in root.findall(".//forward/duration")] == ["6"]


def test_tuplet_chord_members_inherit_leader_rhythm_when_follower_is_unmarked():
    locator = "tu-s1-i9"
    body = (
        note(
            "a__" + locator,
            "C",
            6,
            "eighth",
            mod=modifier(),
            notation='<tuplet type="start"/>',
            dots=1,
        )
        + note("chord", "E", 6, "eighth", chord=True)
        + note(
            "b__" + locator,
            "D",
            2,
            "16th",
            mod=modifier(),
            notation='<tuplet type="stop"/>',
        )
    )
    changed = apply_deletions(
        score(body), [locator], {locator: entity("tuplet", locator, "TUPLET_THREE")}
    )
    first, follower, last = ET.fromstring(changed).findall(".//note")
    assert first.findtext("duration") == follower.findtext("duration") == "9"
    assert len(follower.findall("dot")) == 1
    assert timings(changed) == [
        (Fraction(0), Fraction(3, 4)),
        (Fraction(3, 4), Fraction(1, 4)),
    ]


def test_rhythm_edit_uses_preceding_page_divisions():
    from score_trans.models.score import DocumentState

    locator = "tu-s1-i9"
    xml = score(group()).replace("<divisions>12</divisions>", "")
    state = DocumentState(divisions=12, divisions_by_part={"P1": 12})
    changed = apply_deletions(
        xml,
        [locator],
        {locator: entity("tuplet", locator, "TUPLET_THREE")},
        document_state=state,
    )
    assert [
        n.findtext("duration") for n in ET.fromstring(changed).findall(".//note")
    ] == ["3"] * 3
    assert [
        e.duration
        for e in musicxml_to_scores(changed, document_state=state)[0].measures[0].events
    ] == [Fraction(1, 4)] * 3
    xml = score(note("rest", duration=12, rest=True)).replace(
        "<divisions>12</divisions>", ""
    )
    e = entity("rest", "rest", "QUARTER_REST", (("EIGHTH_REST", 0.7, "test"),))
    result = apply_candidate_selections(
        xml, {"rest": "EIGHTH_REST"}, {"rest": e}, document_state=state
    )
    assert ET.fromstring(result).findtext(".//note/duration") == "6"


def test_divisions_change_does_not_leak_to_other_part_without_own_declaration():
    locator = "tu-s1-i9"
    xml = score(group("eighth", 1), 3)
    xml = xml.replace(
        "</part></score-partwise>",
        '</part><part id="P2"><measure number="1">'
        + note("bass", "G", 3)
        + "</measure></part></score-partwise>",
    )
    changed = apply_deletions(
        xml, [locator], {locator: entity("tuplet", locator, "TUPLET_THREE")}
    )
    first, second = musicxml_to_scores(changed)
    assert first.measures[0].events[0].duration == Fraction(1, 2)
    assert second.measures[0].events[0].duration == Fraction(1)
    assert (
        ET.fromstring(changed).findtext(
            ".//part[@id='P2']/measure/attributes/divisions"
        )
        == "3"
    )


def test_backup_reconstruction_stays_before_grace_and_its_principal():
    locator = "tu-s1-i9"
    grace = '<note id="grace"><grace/><pitch><step>G</step><octave>4</octave></pitch><voice>2</voice><type>16th</type></note>'
    xml = score(
        group()
        + "<backup><duration>6</duration></backup>"
        + grace
        + note("principal", "F", 12, voice="2")
    )
    changed = apply_deletions(
        xml, [locator], {locator: entity("tuplet", locator, "TUPLET_THREE")}
    )
    measure = ET.fromstring(changed).find(".//measure")
    children = list(measure)
    grace_index = next(i for i, n in enumerate(children) if n.get("id") == "grace")
    assert children[grace_index - 1].tag == "backup"
    assert children[grace_index + 1].get("id") == "principal"
    assert timings(changed, "2") == [(Fraction(0), Fraction(1))]


def test_removing_entire_first_lane_does_not_shift_sequential_second_lane():
    xml = score(
        note("rest", duration=12, rest=True, voice="1")
        + note("second", "G", 12, voice="2")
    )
    changed = apply_deletions(xml, ["rest"], {"rest": entity("rest", "rest")})
    assert timings(changed, "2") == [(Fraction(1), Fraction(1))]
    assert ET.fromstring(changed).findtext(".//forward/duration") == "12"


def test_rhythm_repair_moves_scoped_marks_but_retains_absolute_directions() -> None:
    from score_trans.services.correct.rhythm_timeline import rhythm_edit, set_duration

    ns = "urn:music"
    root = ET.fromstring(
        '<score-partwise xmlns="urn:music"><part id="A"><measure>'
        "<attributes><divisions>4</divisions></attributes>"
        "<note><duration>4</duration><voice>1</voice></note>"
        '<direction id="absolute"/><direction id="local"><voice>1</voice></direction>'
        "<note><grace/><voice>1</voice></note>"
        "<backup><duration>4</duration></backup>"
        "<note><duration>4</duration><voice>2</voice></note>"
        "</measure></part></score-partwise>"
    )
    measure = root[0][0]
    with rhythm_edit(root, ns):
        set_duration(measure[1], ns, Fraction(8))
    position = 0
    locations = {}
    for node in measure:
        tag = node.tag.split("}")[-1]
        duration = int(node.findtext("{urn:music}duration", "0"))
        if tag == "direction":
            locations[node.get("id")] = position
        elif tag == "note" and node.find("{urn:music}grace") is not None:
            locations["grace"] = position
        elif tag == "note" and node.findtext("{urn:music}voice") == "2":
            locations["second_voice"] = position
        position += -duration if tag == "backup" else duration
    assert locations == {"absolute": 4, "local": 8, "grace": 8, "second_voice": 0}
