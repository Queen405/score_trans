import xml.etree.ElementTree as ET

from score_trans.domain.jianpu import jianpu_to_musicxml, parse_jianpu_score
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.playback.playback_timeline import playback_visits
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_text,
    scores_to_jianpu_document,
)
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.models.score import (
    JianpuScore,
)


def test_jianpu_natural_cancels_target_key_signature_on_export() -> None:
    root = ET.fromstring(jianpu_to_musicxml("1=G\n4/4\nn7 |"))

    assert root.findtext(".//pitch/step") == "F"
    assert root.find(".//pitch/alter") is None
    assert root.findtext(".//accidental") == "natural"


def test_musicxml_repeat_endings_and_print_breaks_roundtrip() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1">
        <measure number="1">
          <attributes>
            <divisions>1</divisions><key><fifths>0</fifths></key>
            <time><beats>4</beats><beat-type>4</beat-type></time>
          </attributes>
          <barline location="left">
            <ending number="1" type="start"/>
            <repeat direction="forward"/>
          </barline>
          <note><rest/><duration>4</duration><type>whole</type></note>
        </measure>
        <measure number="2">
          <print new-page="yes" new-system="yes"/>
          <note><rest/><duration>4</duration><type>whole</type></note>
          <barline location="right">
            <ending number="1" type="stop"/>
            <repeat direction="backward" times="3"/>
          </barline>
        </measure>
      </part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    first, second = score.measures
    roundtrip = ET.fromstring(scores_to_musicxml([score]))
    barlines = roundtrip.findall(".//barline")

    assert first.repeat_start is True
    assert first.ending_start == "1"
    assert second.repeat_end is True
    assert second.repeat_count == 3
    assert second.ending_stop == "1"
    assert second.new_page is True
    assert second.new_system is True
    assert barlines[0].get("location") == "left"
    assert barlines[0].find("repeat").get("direction") == "forward"
    assert barlines[0].find("ending").attrib == {"number": "1", "type": "start"}
    assert barlines[1].get("location") == "right"
    assert barlines[1].find("repeat").attrib == {
        "direction": "backward",
        "times": "3",
    }
    assert barlines[1].find("ending").attrib == {"number": "1", "type": "stop"}
    assert roundtrip.find(".//measure[@number='2']/print").attrib == {
        "new-page": "yes",
        "new-system": "yes",
    }


def test_jianpu_repeat_flags_write_musicxml_repeats() -> None:
    root = ET.fromstring(jianpu_to_musicxml("1=C\n4/4\n|: 1 2 3 4 :|"))
    repeats = [repeat.attrib for repeat in root.findall(".//barline/repeat")]

    assert repeats == [{"direction": "forward"}, {"direction": "backward"}]


def test_musicxml_hidden_bars_keep_repeat_boundaries_and_anchors() -> None:
    xml = """<score-partwise><part id="P1">
      <measure number="1">
        <attributes><divisions>1</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
        <note print-object="no"><rest measure="yes"/><duration>3</duration></note>
      </measure>
      <measure number="2">
        <note id="st__n-s1-i20" print-object="no"><rest measure="yes"/><duration>3</duration></note>
        <barline location="right"><repeat direction="backward" times="3"/></barline>
      </measure>
      <measure number="3">
        <note print-object="no"><rest measure="yes"/><duration>3</duration></note>
      </measure>
      <measure number="4">
        <barline location="left"><repeat direction="forward"/></barline>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>3</duration></note>
      </measure>
    </part></score-partwise>"""
    document = scores_to_jianpu_document(musicxml_to_scores(xml))
    assert "|\nw0 *3 :|\nw0 |:" in document.text
    score = parse_jianpu_parts(document.text)[0].score
    assert len(score.measures) == 4
    for measure in score.measures[:3]:
        rest = measure.events[0]
        assert rest.measure_rest and rest.duration == 3
    assert [measure.events[0].hidden for measure in score.measures[:3]] == [
        True,
        False,
        False,
    ]
    assert score.measures[1].repeat_end and score.measures[1].repeat_count == 3
    assert score.measures[3].repeat_start
    anchor = next(anchor for anchor in document.anchors if anchor.source_id == "s1:i20")
    assert document.text[anchor.start_utf16 - 1 : anchor.end_utf16] == "w0"
    root = ET.fromstring(scores_to_musicxml([score]))
    assert len(root.findall('.//note/rest[@measure="yes"]')) == 3
    assert len(root.findall('.//note[@print-object="no"]/rest[@measure="yes"]')) == 1


def test_musicxml_same_number_endings_across_backward_repeat_keep_both_boundaries() -> (
    None
):
    note = "<note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note>"
    xml = f"""<score-partwise><part id="P1">
      <measure number="1">
        <barline location="left"><repeat direction="forward"/></barline>{note}
      </measure>
      <measure number="2">
        <barline location="left"><ending number="2" type="start"/></barline>{note}
        <barline location="right"><ending number="2" type="stop"/><repeat direction="backward"/></barline>
      </measure>
      <measure number="3">
        <barline location="left"><ending number="2" type="start"/></barline>{note}
        <barline location="right"><ending number="2" type="discontinue"/></barline>
      </measure>
    </part></score-partwise>"""
    original = musicxml_to_scores(xml)[0]
    text = score_to_jianpu_text(original)
    assert "{2.} w1 :|\n{2.} w1 | {~.}" in text
    score = parse_jianpu_score(text)
    assert score.measures[1].ending_stop == "2"
    assert score.measures[2].ending_discontinue == "2"
    assert playback_visits([[m] for m in score.measures]) == playback_visits(
        [[m] for m in original.measures]
    )
    root = ET.fromstring(scores_to_musicxml([score]))
    assert [ending.get("type") for ending in root.findall(".//ending")] == [
        "start",
        "stop",
        "start",
        "discontinue",
    ]


def test_jianpu_ending_houses_write_musicxml_endings() -> None:
    root = ET.fromstring(
        jianpu_to_musicxml("1=C\n4/4\n|: 1 2 3 4 | {1.} 5 6 5 4 :| {2.} 7 1' h2' ||")
    )
    endings = [
        (measure.get("number"), ending.attrib)
        for measure in root.findall(".//measure")
        for ending in measure.findall(".//ending")
    ]

    assert endings == [
        ("2", {"number": "1", "type": "start"}),
        ("2", {"number": "1", "type": "stop"}),
        ("3", {"number": "2", "type": "start"}),
        ("3", {"number": "2", "type": "stop"}),
    ]


def test_musicxml_endings_survive_text_export_and_reparse() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1">
        <measure number="1">
          <attributes>
            <divisions>1</divisions><key><fifths>0</fifths></key>
            <time><beats>4</beats><beat-type>4</beat-type></time>
          </attributes>
          <barline location="left"><repeat direction="forward"/></barline>
          <note><rest/><duration>4</duration><type>whole</type></note>
        </measure>
        <measure number="2">
          <barline location="left"><ending number="1" type="start"/></barline>
          <note><rest/><duration>4</duration><type>whole</type></note>
        </measure>
        <measure number="3">
          <note><rest/><duration>4</duration><type>whole</type></note>
          <barline location="right">
            <ending number="1" type="stop"/><repeat direction="backward"/>
          </barline>
        </measure>
        <measure number="4">
          <barline location="left"><ending number="2" type="start"/></barline>
          <note><rest/><duration>4</duration><type>whole</type></note>
          <barline location="right"><ending number="2" type="stop"/></barline>
        </measure>
      </part>
    </score-partwise>
    """

    text = score_to_jianpu_text(musicxml_to_scores(xml)[0])

    assert "{1.}" in text and "{2.}" in text
    reparsed = parse_jianpu_score(text)
    assert [(m.ending_start, m.ending_stop) for m in reparsed.measures] == [
        (None, None),
        ("1", None),
        (None, "1"),
        ("2", "2"),
    ]


def test_musicxml_ending_stop_at_plain_barline_uses_explicit_close_marker() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1">
        <measure number="1">
          <attributes>
            <divisions>1</divisions><key><fifths>0</fifths></key>
            <time><beats>4</beats><beat-type>4</beat-type></time>
          </attributes>
          <barline location="left"><ending number="1, 2" type="start"/></barline>
          <note><rest/><duration>4</duration><type>whole</type></note>
        </measure>
        <measure number="2">
          <note><rest/><duration>4</duration><type>whole</type></note>
          <barline location="right"><ending number="1, 2" type="stop"/></barline>
        </measure>
        <measure number="3">
          <note><rest/><duration>4</duration><type>whole</type></note>
        </measure>
      </part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    # 编号规范化：MusicXML 的 "1, 2" → 模型规范形 "1,2"
    assert score.measures[0].ending_start == "1,2"
    assert score.measures[1].ending_stop == "1,2"

    text = score_to_jianpu_text(score)

    # stop 落在普通小节线上，必须显式输出 {.} 才能无损往返
    assert "{1,2.}" in text
    assert "{.}" in text
    reparsed = parse_jianpu_score(text)
    assert reparsed.measures[0].ending_start == "1,2"
    assert reparsed.measures[1].ending_stop == "1,2"
    assert reparsed.measures[2].ending_start is None


def test_musicxml_roundtrip_keeps_fractional_durations_and_slurs() -> None:
    def note(
        step: str,
        octave: int,
        ticks: int,
        *,
        ratio: bool = False,
        marks: str = "",
    ) -> str:
        modification = (
            "<time-modification><actual-notes>6</actual-notes>"
            "<normal-notes>4</normal-notes></time-modification>"
            if ratio
            else ""
        )
        return (
            f"<note><pitch><step>{step}</step><octave>{octave}</octave></pitch>"
            f"<duration>{ticks}</duration>{modification}"
            f"{f'<notations>{marks}</notations>' if marks else ''}</note>"
        )

    solo = [
        note("B", 3, 3),
        note("C", 4, 1),
        note("G", 3, 2, marks='<slur type="start"/>'),
        note("A", 3, 2, marks='<slur type="stop"/>'),
        note("A", 3, 2, marks='<slur type="start"/>'),
        note("F", 3, 2, marks='<slur type="stop"/>'),
    ]
    group = [
        note("C", 4, 1, ratio=True, marks='<tuplet type="start"/><slur type="start"/>'),
        note("D", 4, 2, ratio=True),
        note("E", 4, 1, ratio=True, marks='<slur type="stop"/>'),
        note("F", 4, 1, ratio=True, marks='<slur type="start"/>'),
        note("G", 4, 1, ratio=True),
        note("A", 4, 1, ratio=True, marks='<slur type="stop"/><tuplet type="stop"/>'),
        note("B", 4, 5),
    ]
    xml = (
        '<score-partwise><part id="P1"><measure number="1">'
        "<attributes><divisions>3</divisions></attributes>"
        f'{"".join(solo)}</measure><measure number="2">{"".join(group)}</measure>'
        "</part></score-partwise>"
    )
    original = musicxml_to_scores(xml)[0]
    text = score_to_jianpu_text(original)
    exported = jianpu_to_musicxml(text)
    restored = musicxml_to_scores(exported)[0]

    def notes(score: JianpuScore) -> list[list[tuple]]:
        return [
            [
                (
                    [
                        (pitch.degree, pitch.octave, pitch.accidental)
                        for pitch in event.pitches
                    ],
                    event.start,
                    event.duration,
                    event.tuplet_start,
                    event.tuplet_stop,
                    event.slur_start,
                    event.slur_stop,
                )
                for event in measure.events
            ]
            for measure in score.measures
        ]

    assert "7, 1/3$1$ (2/3$5,$ 2/3$6,$) (2/3$6,$ 2/3$4,$)" in text
    assert ";" not in text
    assert notes(restored) == notes(original)
    root = ET.fromstring(exported)
    assert not root.findall('.//measure[@number="1"]//tuplet')
    modifications = root.findall('.//measure[@number="2"]//time-modification')
    assert [
        (element.findtext("actual-notes"), element.findtext("normal-notes"))
        for element in modifications
    ] == [("3", "2")] * 6
    assert [element.get("type") for element in root.findall(".//notations/slur")] == [
        "start",
        "stop",
        "start",
        "stop",
    ] * 2
