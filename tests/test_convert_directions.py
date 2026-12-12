import xml.etree.ElementTree as ET

from score_trans.domain.jianpu import jianpu_to_musicxml, parse_jianpu_score
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_text,
    scores_to_jianpu_document,
)
from score_trans.domain.write.musicxml import scores_to_musicxml


def test_split_multi_staff_part_preserves_empty_measure_slots() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes>
        <divisions>1</divisions>
        <time><beats>12</beats><beat-type>8</beat-type></time>
        <staves>2</staves>
      </attributes>
      <note id="st__n-s1-i10">
        <pitch><step>C</step><octave>4</octave></pitch>
        <duration>6</duration><staff>1</staff>
      </note>
    </measure>
    <measure number="2">
      <note id="st__n-s1-i11">
        <pitch><step>D</step><octave>4</octave></pitch>
        <duration>6</duration><staff>1</staff>
      </note>
      <backup><duration>6</duration></backup>
      <note id="st__n-s1-i20">
        <pitch><step>G</step><octave>3</octave></pitch>
        <duration>6</duration><staff>2</staff>
      </note>
    </measure>
  </part>
</score-partwise>
"""

    scores = musicxml_to_scores(xml)

    assert [
        [measure.source_number for measure in score.measures] for score in scores
    ] == [
        ["1", "2"],
        ["1", "2"],
    ]
    assert scores[1].measures[0].events[0].kind == "rest"
    assert scores[1].measures[0].events[0].generated is True
    assert scores[1].measures[1].events[0].source_ids == ["s1:i20"]
    document = scores_to_jianpu_document(scores)
    assert "\nw0 |\n" in document.text
    rest = parse_jianpu_parts(document.text)[1].score.measures[0].events[0]
    assert rest.measure_rest and rest.duration == 6


def test_same_cursor_dynamics_use_last_value_without_leaking_to_next_note() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <direction><direction-type><dynamics><p/></dynamics></direction-type></direction>
        <direction><direction-type><dynamics><f/></dynamics></direction-type></direction>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
        <note><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration></note>
      </measure></part>
    </score-partwise>
    """

    measure = musicxml_to_scores(xml)[0].measures[0]
    dynamic_blocks = [
        block for block in measure.text_blocks if block.direction_kind == "dynamics"
    ]

    assert [block.text for block in dynamic_blocks] == ["p", "f"]
    assert [event.dynamic for event in measure.events[:2]] == ["f", None]


def test_erhu_marks_and_profile_roundtrip_through_musicxml() -> None:
    source = (
        "instrument=erhu\n1=C\n4/4\n"
        "^lg (1 ^lh 2) ^tg ^pg 3 ^1 ^zr ^rg ^bx 4 |\n"
        "^sh 1 ^xh 2 ^dh 3 ^ds 4 |\n"
        "^dx 1 ^hx 2 ^hs 3 ^sc ^xc 4 |\n"
        "^kx 1 ^nx 2 ^wx 3 ^jx ^gx 4 |"
    )

    xml = jianpu_to_musicxml(source)
    restored = score_to_jianpu_text(musicxml_to_scores(xml)[0])

    assert "score-trans-instrument-profile" in xml
    assert '<slide type="start"' in xml
    assert '<slide type="stop"' in xml
    assert "<natural" in xml
    assert "<artificial" in xml
    assert "erhu:throw-bow" in xml
    assert "instrument=erhu" in restored
    for token in (
        "^lg",
        "^lh",
        "^tg",
        "^pg",
        "^1",
        "^zr",
        "^rg",
        "^bx",
        "^sh",
        "^xh",
        "^dh",
        "^ds",
        "^dx",
        "^hx",
        "^hs",
        "^sc",
        "^xc",
        "^kx",
        "^nx",
        "^wx",
        "^jx",
        "^gx",
    ):
        assert token in restored


def test_chord_performance_mark_is_written_only_once() -> None:
    xml = jianpu_to_musicxml("instrument=erhu\n1=C\n4/4\n^lg [1+3+5] 2 3 4 |")
    root = ET.fromstring(xml)

    assert len(root.findall(".//down-bow")) == 1


def test_musicxml_merges_slur_from_non_primary_chord_note() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
        <note><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration>
          <notations><slur number="1" type="start"/></notations></note>
        <note><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration>
          <notations><slur number="1" type="stop"/></notations></note>
      </measure></part>
    </score-partwise>
    """

    events = musicxml_to_scores(xml)[0].measures[0].events

    assert events[0].slur_start is True
    assert events[1].slur_stop is True


def test_guzheng_marks_musicxml_round_trip_and_chord_marks_write_once() -> None:
    source = (
        "instrument=guzheng\n1=C\n4/4\n"
        "^l ^sy ^sx ^zr ^bq ^zb ^sg ^xg ^cy ^sh ^xh ^zs ^zx 3 2 1 7 |\n"
        "^st [3+5] ^sm [1+2] ^py [1+3+5] 3 |\n"
        "3 ^lh 5 5 ^lh 3 |"
    )
    xml = jianpu_to_musicxml(source)
    root = ET.fromstring(xml)
    restored = score_to_jianpu_text(musicxml_to_scores(xml)[0])

    assert root.findtext(".//part-name") == "Guzheng"
    assert len(root.findall(".//arpeggiate")) == 1
    assert xml.count("guzheng:double-tuo") == 1
    assert xml.count("guzheng:double-mo") == 1
    assert xml.count("guzheng:sweep-tremolo") == 1
    assert "instrument=guzheng" in restored
    for token in (
        "^l",
        "^sy",
        "^sx",
        "^zr",
        "^bq",
        "^zb",
        "^sg",
        "^xg",
        "^cy",
        "^sh",
        "^xh",
        "^zs",
        "^zx",
        "^st",
        "^sm",
        "^py",
        "^lh",
    ):
        assert token in restored
    restored_score = musicxml_to_scores(xml)[0]
    slide_events = restored_score.measures[2].events[:4]
    assert [event.slide_direction for event in slide_events] == [
        "up",
        "up",
        "down",
        "down",
    ]


def test_musicxml_double_barline_section_end_roundtrip() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1">
        <measure number="1">
          <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
          <note><rest/><duration>4</duration><type>whole</type></note>
          <barline location="right"><bar-style>light-light</bar-style></barline>
        </measure>
        <measure number="2">
          <note><rest/><duration>4</duration><type>whole</type></note>
        </measure>
      </part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    assert score.measures[0].section_end is True
    written = ET.fromstring(scores_to_musicxml([score]))
    assert written.find(".//barline/bar-style").text == "light-light"


def test_ending_stop_at_double_barline_does_not_emit_redundant_close() -> None:
    score = parse_jianpu_score("1=C\n4/4\n{1.} 1 2 3 4 || 5 6 5 4 |")

    text = score_to_jianpu_text(score)

    assert "{.}" not in text
    assert parse_jianpu_score(text).measures[0].section_end is True
