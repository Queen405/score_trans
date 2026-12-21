import xml.etree.ElementTree as ET
from fractions import Fraction

from score_trans.domain.jianpu import jianpu_to_musicxml, parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_text,
    scores_to_jianpu_document,
)
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.models.score import (
    TextBlock,
)


def test_extended_musicxml_dynamic_roundtrips_through_jianpu_text() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration>
          <notations><dynamics><sf/></dynamics></notations></note>
      </measure></part>
    </score-partwise>
    """

    text = score_to_jianpu_text(musicxml_to_scores(xml)[0])
    reparsed = parse_jianpu_score(text)

    assert "\\sf" in text
    assert reparsed.measures[0].events[0].dynamic == "sf"


def test_fff_on_rest_has_jianpu_text_and_dynamic_source_anchor() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <direction placement="below">
          <direction-type><dynamics><fff/></dynamics></direction-type>
        </direction>
        <note id="st__n-s1-i42__dy-s1-i5650">
          <rest/><duration>4</duration><type>whole</type>
        </note>
      </measure></part>
    </score-partwise>
    """

    document = scores_to_jianpu_document(musicxml_to_scores(xml))
    anchors = [anchor for anchor in document.anchors if anchor.source_id == "s1:i5650"]

    assert "\\fff" in document.text
    assert len(anchors) == 1
    assert anchors[0].role == "dynamic"
    assert document.text[anchors[0].start_utf16 : anchors[0].end_utf16] == "\\fff"


def test_jianpu_title_and_tempo_write_musicxml_metadata() -> None:
    root = ET.fromstring(
        jianpu_to_musicxml("title=春之歌\ntempo=96\n1=C\n4/4\n1 2 3 4 |")
    )

    assert root.findtext("./work/work-title") == "春之歌"
    assert root.findtext(".//direction-type/metronome/beat-unit") == "quarter"
    assert root.findtext(".//direction-type/metronome/per-minute") == "96"
    assert root.find(".//direction/sound").attrib == {"tempo": "96"}


def test_musicxml_measure_level_tempos_are_inherited_and_roundtrip() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1">
        <measure number="1">
          <attributes><divisions>1</divisions><key><fifths>0</fifths></key>
            <time><beats>4</beats><beat-type>4</beat-type></time></attributes>
          <direction><direction-type><metronome><beat-unit>quarter</beat-unit>
            <per-minute>120</per-minute></metronome></direction-type><sound tempo="120"/></direction>
          <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note>
        </measure>
        <measure number="2">
          <direction><direction-type><metronome><beat-unit>quarter</beat-unit>
            <per-minute>80</per-minute></metronome></direction-type><sound tempo="80"/></direction>
          <note><pitch><step>D</step><octave>4</octave></pitch><duration>4</duration></note>
        </measure>
        <measure number="3">
          <note><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration></note>
        </measure>
      </part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    written = ET.fromstring(scores_to_musicxml([score]))
    reparsed = musicxml_to_scores(ET.tostring(written, encoding="unicode"))[0]

    assert score.tempo == 120
    assert [measure.tempo for measure in score.measures] == [120, 80, 80]
    assert [
        sound.attrib["tempo"] for sound in written.findall(".//direction/sound")
    ] == [
        "120",
        "80",
    ]
    assert [measure.tempo for measure in reparsed.measures] == [120, 80, 80]


def test_musicxml_without_tempo_keeps_header_implicit_but_measures_effective() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    text = score_to_jianpu_text(score)

    assert score.tempo is None
    assert score.measures[0].tempo == 120
    assert "tempo=" not in text


def test_jianpu_measure_level_tempo_writes_two_musicxml_tempo_events() -> None:
    root = ET.fromstring(
        jianpu_to_musicxml(
            "tempo=120\n1=C\n4/4\n1 2 3 4 |\ntempo=80\n5 6 7 1 |\n1 2 3 4 |"
        )
    )

    assert [sound.attrib["tempo"] for sound in root.findall(".//direction/sound")] == [
        "120",
        "80",
    ]


def test_multpart_musicxml_writes_the_tempo_map_only_in_the_first_part() -> None:
    text = (
        '// @part 1 name="A"\n'
        "tempo=120\n1=C\n4/4\n1 2 3 4 |\ntempo=80\n5 6 7 1 |\n"
        '// @part 2 name="B"\n'
        "1=C\n4/4\n1 2 3 4 |\n5 6 7 1 |"
    )

    root = ET.fromstring(jianpu_to_musicxml(text))
    parts = root.findall("./part")

    assert [sound.attrib["tempo"] for sound in parts[0].findall(".//sound")] == [
        "120",
        "80",
    ]
    assert parts[1].findall(".//sound") == []


def test_musicxml_writer_preserves_multiple_rhythm_dots() -> None:
    root = ET.fromstring(jianpu_to_musicxml("1=C\n4/4\n5.. q6.. 7... |"))
    notes = root.findall(".//note")

    assert [note.findtext("type") for note in notes] == [
        "quarter",
        "eighth",
        "quarter",
    ]
    assert [len(note.findall("dot")) for note in notes] == [2, 2, 3]


def test_musicxml_writer_preserves_direction_kinds_without_dynamic_duplicates() -> None:
    score = parse_jianpu_score("title=方向\ntempo=88\n1=C\n4/4\n1 2 3 4 |")
    measure = score.measures[0]
    measure.text_blocks.extend(
        [
            TextBlock(
                text="Allegro",
                role="expression",
                start=Fraction(0, 1),
                placement="above",
                direction_kind="words",
            ),
            TextBlock(
                text="A",
                role="expression",
                start=Fraction(1, 1),
                direction_kind="rehearsal",
            ),
            TextBlock(
                text="sf",
                role="expression",
                start=Fraction(2, 1),
                direction_kind="dynamics",
            ),
        ]
    )
    measure.events[2].dynamic = "sf"

    root = ET.fromstring(scores_to_musicxml([score]))

    assert root.findtext(".//direction-type/words") == "Allegro"
    assert root.findtext(".//direction-type/rehearsal") == "A"
    assert root.find(".//direction-type/dynamics/sf") is not None
    assert root.find(".//notations/dynamics/sf") is None


def test_musicxml_structural_directions_roundtrip_with_attributes() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <direction><direction-type>
          <wedge type="crescendo" number="2"/>
          <wedge type="stop" number="2"/>
          <pedal type="start" line="yes" number="3"/>
          <pedal type="stop" line="yes" number="3"/>
          <octave-shift type="down" size="15" number="4"/>
          <octave-shift type="stop" size="15" number="4"/>
        </direction-type></direction>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    structural = [
        block
        for block in score.measures[0].text_blocks
        if block.direction_kind in {"wedge", "pedal", "octave-shift"}
    ]
    root = ET.fromstring(scores_to_musicxml([score]))

    assert [block.direction_kind for block in structural] == [
        "wedge",
        "wedge",
        "pedal",
        "pedal",
        "octave-shift",
        "octave-shift",
    ]
    assert [block.direction_attributes for block in structural] == [
        {"type": "crescendo", "number": "2"},
        {"type": "stop", "number": "2"},
        {"type": "start", "line": "yes", "number": "3"},
        {"type": "stop", "line": "yes", "number": "3"},
        {"type": "down", "size": "15", "number": "4"},
        {"type": "stop", "size": "15", "number": "4"},
    ]
    assert [element.attrib for element in root.findall(".//wedge")] == [
        {"type": "crescendo", "number": "2"},
        {"type": "stop", "number": "2"},
    ]
    assert [element.attrib for element in root.findall(".//pedal")] == [
        {"type": "start", "line": "yes", "number": "3"},
        {"type": "stop", "line": "yes", "number": "3"},
    ]
    assert [element.attrib for element in root.findall(".//octave-shift")] == [
        {"type": "down", "size": "15", "number": "4"},
        {"type": "stop", "size": "15", "number": "4"},
    ]
    assert root.findall(".//direction-type/words") == []


def test_musicxml_direction_metadata_roundtrips_with_tempo_and_title() -> None:
    xml = """
    <score-partwise version="4.0">
      <work><work-title>原题</work-title></work>
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <direction placement="above">
          <direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>108</per-minute></metronome></direction-type>
          <sound tempo="108"/>
        </direction>
        <direction placement="above"><direction-type><words>dolce</words></direction-type></direction>
        <direction><direction-type><rehearsal>B</rehearsal></direction-type></direction>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    roundtrip = ET.fromstring(scores_to_musicxml([score]))

    assert score.title == "原题"
    assert score.tempo == 108
    assert [block.direction_kind for block in score.measures[0].text_blocks] == [
        None,
        "metronome",
        "words",
        "rehearsal",
    ]
    assert score.measures[0].text_blocks[1].text == "♩=108"
    assert roundtrip.findtext("./work/work-title") == "原题"
    assert roundtrip.findtext(".//direction-type/metronome/beat-unit") == "quarter"
    assert roundtrip.findtext(".//direction-type/words") == "dolce"
    assert roundtrip.findtext(".//direction-type/rehearsal") == "B"
    assert roundtrip.find(".//direction/sound").attrib == {"tempo": "108"}


def test_musicxml_writer_preserves_multivoice_timeline_with_backup_and_forward() -> (
    None
):
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    measure = score.measures[0]
    first, second, third, fourth = measure.events
    first.duration = Fraction(2, 1)
    first.start = Fraction(0, 1)
    first.voice = "1"
    second.duration = Fraction(2, 1)
    second.start = Fraction(2, 1)
    second.voice = "1"
    third.start = Fraction(0, 1)
    third.voice = "2"
    fourth.start = Fraction(2, 1)
    fourth.voice = "2"
    measure.events = [first, third, second, fourth]
    measure.text_blocks.append(
        TextBlock(
            text="dolce",
            role="expression",
            start=Fraction(1, 1),
            direction_kind="words",
        )
    )

    xml = scores_to_musicxml([score])
    root = ET.fromstring(xml)
    restored = musicxml_to_scores(xml)[0]
    restored_events = [
        event for event in restored.measures[0].events if not event.generated
    ]

    assert [note.findtext("voice") for note in root.findall(".//note")] == [
        "1",
        "1",
        "2",
        "2",
    ]
    assert root.find(".//backup") is not None
    assert root.find(".//forward") is not None
    assert [
        (event.voice, event.start, event.duration) for event in restored_events
    ] == [
        ("1", Fraction(0, 1), Fraction(2, 1)),
        ("1", Fraction(2, 1), Fraction(2, 1)),
        ("2", Fraction(0, 1), Fraction(1, 1)),
        ("2", Fraction(2, 1), Fraction(1, 1)),
    ]
    assert next(
        block for block in restored.measures[0].text_blocks if block.text == "dolce"
    ).start == Fraction(1, 1)


def test_musicxml_writer_keeps_single_voice_compatible_while_emitting_gaps() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 |")
    measure = score.measures[0]
    first, second = measure.events[:2]
    first.start = Fraction(0, 1)
    second.start = Fraction(2, 1)
    measure.events = [first, second]

    xml = scores_to_musicxml([score])
    root = ET.fromstring(xml)
    restored = musicxml_to_scores(xml)[0]

    assert root.findall(".//note/voice") == []
    assert root.findtext(".//forward/duration") == "8"
    assert [event.start for event in restored.measures[0].events[:2]] == [
        Fraction(0, 1),
        Fraction(2, 1),
    ]


def test_musicxml_microtonal_accidentals_roundtrip_without_quantization() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><pitch><step>C</step><alter>0.5</alter><octave>4</octave></pitch><duration>1</duration><accidental>quarter-sharp</accidental></note>
        <note><pitch><step>D</step><alter>-0.5</alter><octave>4</octave></pitch><duration>1</duration><accidental>quarter-flat</accidental></note>
        <note><pitch><step>E</step><alter>1.5</alter><octave>4</octave></pitch><duration>1</duration><accidental>three-quarters-sharp</accidental></note>
        <note><pitch><step>F</step><alter>-1.5</alter><octave>4</octave></pitch><duration>1</duration><accidental>three-quarters-flat</accidental></note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    pitches = [event.pitches[0] for event in score.measures[0].events]
    text = score_to_jianpu_text(score)
    reparsed = parse_jianpu_score(text)
    roundtrip = ET.fromstring(scores_to_musicxml([reparsed]))

    assert [pitch.alter for pitch in pitches] == [
        Fraction(1, 2),
        Fraction(-1, 2),
        Fraction(3, 2),
        Fraction(-3, 2),
    ]
    assert [pitch.accidental_text for pitch in pitches] == [
        "qs",
        "qf",
        "tqs",
        "tqf",
    ]
    assert ["qs1", "qf2", "tqs3", "tqf4"] == text.splitlines()[-1].split()[:4]
    assert [event.pitches[0].accidental for event in reparsed.measures[0].events] == [
        Fraction(1, 2),
        Fraction(-1, 2),
        Fraction(3, 2),
        Fraction(-3, 2),
    ]
    assert [element.text for element in roundtrip.findall(".//pitch/alter")] == [
        "0.5",
        "-0.5",
        "1.5",
        "-1.5",
    ]
    assert [element.text for element in roundtrip.findall(".//accidental")] == [
        "quarter-sharp",
        "quarter-flat",
        "three-quarters-sharp",
        "three-quarters-flat",
    ]
