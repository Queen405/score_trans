from fractions import Fraction

from score_trans.domain.jianpu import jianpu_to_musicxml, parse_jianpu_score
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_text,
    scores_to_jianpu_document,
)
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.models.score import (
    Event,
    JianpuEvent,
    TextBlock,
)


def test_musicxml_to_score_marks_incomplete_measure() -> None:
    xml = jianpu_to_musicxml("1=C\n4/4\n1 2 |")

    measure = musicxml_to_scores(xml)[0].measures[0]

    assert all(event.generated is False for event in measure.events)
    assert measure.validation_errors
    assert "少拍" in measure.validation_errors[0]


def test_musicxml_to_score_can_transpose_target_key() -> None:
    xml = jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 |")

    score = musicxml_to_scores(xml, target_key="D")[0]
    text = score_to_jianpu_text(score)

    assert "1=D" in text
    assert "n7, 1 2 n3" in text
    assert "n7, 1 2 n3" in score_to_jianpu_text(
        score,
        accidental_mode="sharp",
    )
    assert "n7, 1 2 n3" in score_to_jianpu_text(
        score,
        accidental_mode="flat",
    )


def test_model_exports_structured_ast_names_and_compat_aliases() -> None:
    event = Event(kind="rest", duration=1)

    assert JianpuEvent is Event
    assert isinstance(event, JianpuEvent)
    assert TextBlock(text="dolce").role == "other"


def test_musicxml_to_score_marks_overfull_measure() -> None:
    xml = jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 5 |")

    measure = musicxml_to_scores(xml)[0].measures[0]

    assert measure.validation_errors
    assert "超拍" in measure.validation_errors[0]
    assert measure.events[-1].generated is False


def test_musicxml_keeps_duplicate_note_ids_within_measure() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note id="n-1"><pitch><step>C</step><octave>4</octave></pitch>
          <duration>1</duration><voice>1</voice></note>
        <backup><duration>1</duration></backup>
        <note id="n-1"><pitch><step>C</step><octave>4</octave></pitch>
          <duration>1</duration><voice>2</voice></note>
      </measure></part>
    </score-partwise>
    """

    measure = musicxml_to_scores(xml)[0].measures[0]
    source_events = [event for event in measure.events if not event.generated]

    assert len(source_events) == 2
    assert source_events[0].pitches[0].midi == 60
    assert [e.voice for e in source_events] == ["1", "2"]


def test_musicxml_multiple_rest_is_not_expanded_into_duplicate_measures() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1">
        <measure number="1">
          <attributes>
            <divisions>1</divisions><key><fifths>0</fifths></key>
            <time><beats>4</beats><beat-type>4</beat-type></time>
            <measure-style><multiple-rest>3</multiple-rest></measure-style>
          </attributes>
          <note><rest measure="yes"/><duration>4</duration></note>
        </measure>
        <measure number="2"><note><rest measure="yes"/><duration>4</duration></note></measure>
        <measure number="3"><note><rest measure="yes"/><duration>4</duration></note></measure>
      </part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]

    assert [measure.source_number for measure in score.measures] == ["1", "2", "3"]


def test_musicxml_measure_rest_keeps_declared_duration() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><rest measure="yes"/><duration>1</duration></note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]

    assert score.measures[0].events[0].duration == Fraction(1, 1)
    assert score_to_jianpu_text(score).splitlines()[-1] == "0 |"


def test_w0_roundtrip_preserves_measure_rest_in_non_quarter_meter() -> None:
    score = parse_jianpu_score("1=C\n3/4\nw0 |")
    xml = scores_to_musicxml([score])

    assert '<rest measure="yes"' in xml
    restored = musicxml_to_scores(xml)[0]
    event = restored.measures[0].events[0]
    assert event.measure_rest is True
    assert event.duration == Fraction(3)
    assert score_to_jianpu_text(restored).splitlines()[-1] == "w0 |"


def test_measure_rest_backup_uses_the_raw_timeline() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes><divisions>2</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
        <note><rest measure="yes"/><duration>5</duration><voice>1</voice></note>
        <backup><duration>5</duration></backup>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><voice>2</voice></note>
      </measure></part>
    </score-partwise>
    """

    measure = musicxml_to_scores(xml)[0].measures[0]
    rest, note = measure.events
    assert rest.measure_rest is False
    assert rest.duration == Fraction(5, 2)
    assert note.start == Fraction(0)
    assert note.voice == "2"


def test_writer_preserves_overlong_ordinary_rest_from_musicxml() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><rest/><duration>12</duration><voice>2</voice></note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]

    text = score_to_jianpu_text(score)
    rest = parse_jianpu_score(text).measures[0].events[0]
    assert rest.duration == 12 and not rest.measure_rest


def test_musicxml_long_rest_keeps_the_next_note_and_its_anchor() -> None:
    xml = """<score-partwise><part id="P1"><measure number="1">
      <attributes><divisions>1</divisions>
        <time><beats>12</beats><beat-type>8</beat-type></time>
      </attributes>
      <note id="st__n-s1-i10"><rest/><duration>4</duration></note>
      <note id="st__n-s1-i20"><pitch><step>C</step><octave>4</octave></pitch>
        <duration>2</duration></note>
    </measure></part></score-partwise>"""
    document = scores_to_jianpu_document(musicxml_to_scores(xml))
    assert document.text.splitlines()[-1] == "0--- h1 |"
    rest, note = parse_jianpu_parts(document.text)[0].score.measures[0].events
    assert rest.duration == note.start == 4
    assert not rest.measure_rest
    encoded = document.text.encode("utf-16-le")
    for source_id, symbol in (("s1:i10", "0"), ("s1:i20", "1")):
        anchors = [
            anchor for anchor in document.anchors if anchor.source_id == source_id
        ]
        assert any(
            encoded[2 * a.start_utf16 : 2 * a.end_utf16].decode("utf-16-le") == symbol
            for a in anchors
        )
