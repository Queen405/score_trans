import xml.etree.ElementTree as ET
from fractions import Fraction
from typing import Literal

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_text,
    scores_to_jianpu_document,
)
from score_trans.domain.write.musicxml import scores_to_musicxml


def test_musicxml_same_number_nested_tuplets_keep_both_spans() -> None:
    def note(notations: str) -> str:
        return (
            "<note><pitch><step>C</step><octave>4</octave></pitch>"
            "<duration>1</duration><type>quarter</type>"
            "<time-modification><actual-notes>3</actual-notes>"
            "<normal-notes>2</normal-notes></time-modification>"
            f"<notations>{notations}</notations></note>"
        )

    xml = f"""
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        {note('<tuplet number="1" type="start"/>')}
        {note('<tuplet number="1" type="start"/>')}
        {note('<tuplet number="1" type="stop"/>')}
        {note('<tuplet number="1" type="stop"/>')}
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    events = [event for event in score.measures[0].events if not event.generated]
    span_ids = [[span.id for span in event.tuplet_spans] for event in events]
    jianpu_text = score_to_jianpu_text(score)
    roundtrip = ET.fromstring(scores_to_musicxml([score]))

    assert [len(ids) for ids in span_ids] == [1, 2, 2, 1]
    assert span_ids[0][0] == span_ids[1][0] == span_ids[2][0] == span_ids[3][0]
    assert span_ids[1][1] == span_ids[2][1]
    assert span_ids[0][0] != span_ids[1][1]
    # Jianpu has one tuplet level. Keep the representable inner group and
    # preserve exact performed durations on the outer fragments.
    assert jianpu_text.splitlines()[-1] == "2/3$1$ 4/3$11$ 2/3$1$ |"
    parsed = parse_jianpu_score(jianpu_text)
    assert [event.duration for event in parsed.measures[0].events] == [
        event.duration for event in events
    ]
    assert [tuplet.attrib for tuplet in roundtrip.findall(".//notations/tuplet")] == [
        {"type": "start", "number": "1"},
        {"type": "start", "number": "1"},
        {"type": "stop", "number": "1"},
        {"type": "stop", "number": "1"},
    ]


def test_musicxml_tuplet_state_continues_across_measures() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1">
        <measure number="1">
          <attributes>
            <divisions>1</divisions><key><fifths>0</fifths></key>
            <time><beats>4</beats><beat-type>4</beat-type></time>
          </attributes>
          <note><rest/><duration>4</duration><type>whole</type>
            <time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>
            <notations><tuplet number="1" type="start"/></notations></note>
        </measure>
        <measure number="2">
          <note><rest/><duration>4</duration><type>whole</type>
            <time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>
            <notations><tuplet number="1" type="stop"/></notations></note>
        </measure>
      </part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    first = score.measures[0].events[0]
    second = score.measures[1].events[0]

    assert first.tuplet_spans[0].id == second.tuplet_spans[0].id
    assert first.tuplet_spans[0].start is True
    assert second.tuplet_spans[0].stop is True


def test_stale_tuplet_span_does_not_hide_later_explicit_tuplet_boundaries() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1">
        <measure number="1">
          <attributes>
            <divisions>3</divisions><key><fifths>0</fifths></key>
            <time><beats>4</beats><beat-type>4</beat-type></time>
          </attributes>
          <note><rest/><duration>3</duration>
            <time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>
            <notations><tuplet number="1" type="start"/></notations></note>
        </measure>
        <measure number="2">
          <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration>
            <time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>
            <notations><tuplet number="2" type="start"/></notations></note>
          <note><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration>
            <time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification></note>
          <note><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration>
            <time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>
            <notations><tuplet number="2" type="stop"/></notations></note>
        </measure>
      </part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    second_measure = score.measures[1]

    assert second_measure.events[0].tuplet_start is True
    assert second_measure.events[2].tuplet_stop is True
    assert "$" in score_to_jianpu_text(score).splitlines()[-1]


def test_musicxml_recovered_subbeat_tuplet_keeps_actual_durations() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>24</divisions><key><fifths>0</fifths></key>
          <time><beats>1</beats><beat-type>12</beat-type></time>
        </attributes>
        <note>
          <pitch><step>C</step><octave>4</octave></pitch>
          <duration>4</duration><type>16th</type>
          <time-modification>
            <actual-notes>3</actual-notes><normal-notes>2</normal-notes>
          </time-modification>
          <beam number="1">begin</beam><beam number="2">begin</beam>
        </note>
        <note>
          <pitch><step>D</step><octave>4</octave></pitch>
          <duration>4</duration><type>16th</type>
          <time-modification>
            <actual-notes>3</actual-notes><normal-notes>2</normal-notes>
          </time-modification>
          <notations><tuplet number="1" type="stop"/></notations>
          <beam number="1">end</beam><beam number="2">end</beam>
        </note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    events = score.measures[0].events

    # Recovery still detects the orphan tuplet on the score model.
    assert [event.duration for event in events] == [Fraction(1, 6)] * 2
    assert [event.tuplet_count for event in events] == [3, 3]
    assert [event.tuplet_normal_count for event in events] == [2, 2]
    assert events[0].tuplet_start is True
    assert events[1].tuplet_stop is True

    text = score_to_jianpu_text(score)
    assert "1/3$s1 s2$" in text.splitlines()[-1]
    assert [
        event.duration for event in parse_jianpu_score(text).measures[0].events
    ] == [
        Fraction(1, 6),
        Fraction(1, 6),
    ]


def test_musicxml_duplet_with_notated_duration_corrects_to_sounded() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>6</divisions><key><fifths>0</fifths></key>
          <time><beats>3</beats><beat-type>4</beat-type></time>
        </attributes>
        <note>
          <pitch><step>C</step><octave>4</octave></pitch>
          <duration>6</duration><type>quarter</type>
          <time-modification>
            <actual-notes>2</actual-notes><normal-notes>3</normal-notes>
          </time-modification>
          <notations><tuplet number="1" type="start"/></notations>
        </note>
        <note>
          <pitch><step>D</step><octave>4</octave></pitch>
          <duration>6</duration><type>quarter</type>
          <time-modification>
            <actual-notes>2</actual-notes><normal-notes>3</normal-notes>
          </time-modification>
          <notations><tuplet number="1" type="stop"/></notations>
        </note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    events = score.measures[0].events

    assert events[0].duration == Fraction(3, 2)
    assert events[1].duration == Fraction(3, 2)
    assert events[0].tuplet_count == 2
    assert events[0].tuplet_normal_count == 3

    text = score_to_jianpu_text(score)
    assert "3/1$12$" in text

    reparsed = parse_jianpu_score(text)
    assert [event.duration for event in reparsed.measures[0].events] == [
        Fraction(3, 2),
        Fraction(3, 2),
    ]


def test_musicxml_tuplet_corrects_unscaled_quarter_durations_without_dots() -> None:
    def note(step: str, tuplet_type: str | None = None) -> str:
        notations = (
            f'<notations><tuplet number="1" type="{tuplet_type}"/></notations>'
            if tuplet_type
            else ""
        )
        return (
            f"<note><pitch><step>{step}</step><octave>4</octave></pitch>"
            "<duration>1</duration><type>quarter</type>"
            "<time-modification><actual-notes>3</actual-notes>"
            "<normal-notes>2</normal-notes></time-modification>"
            f"{notations}</note>"
        )

    xml = f"""
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>2</beats><beat-type>4</beat-type></time>
        </attributes>
        {note("C", "start")}{note("D")}{note("E", "stop")}
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    text = score_to_jianpu_text(score)

    assert [event.duration for event in score.measures[0].events] == [
        Fraction(2, 3),
        Fraction(2, 3),
        Fraction(2, 3),
    ]
    assert "h$123$" in text
    assert "." not in text.splitlines()[-1]


def test_musicxml_non_notatable_duration_without_tuplet_does_not_crash() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>6</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note>
          <pitch><step>C</step><octave>4</octave></pitch>
          <duration>4</duration><type>eighth</type>
        </note>
        <note>
          <pitch><step>D</step><octave>4</octave></pitch>
          <duration>4</duration><type>eighth</type>
        </note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    events = score.measures[0].events

    assert events[0].duration == Fraction(2, 3)
    assert events[1].duration == Fraction(2, 3)

    text = score_to_jianpu_text(score)
    assert text.splitlines()[-1] == "2/3$1$ 2/3$2$ |"
    reparsed = parse_jianpu_score(text).measures[0]
    assert [event.duration for event in reparsed.events] == [Fraction(2, 3)] * 2


def test_musicxml_non_notatable_duration_in_tuplet_does_not_crash() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>6</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note>
          <pitch><step>C</step><octave>4</octave></pitch>
          <duration>4</duration><type>eighth</type>
          <time-modification>
            <actual-notes>2</actual-notes><normal-notes>3</normal-notes>
          </time-modification>
          <notations><tuplet number="1" type="start"/></notations>
        </note>
        <note>
          <pitch><step>D</step><octave>4</octave></pitch>
          <duration>4</duration><type>eighth</type>
          <time-modification>
            <actual-notes>2</actual-notes><normal-notes>3</normal-notes>
          </time-modification>
          <notations><tuplet number="1" type="stop"/></notations>
        </note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    events = score.measures[0].events

    assert events[0].duration == Fraction(2, 3)
    assert events[0].tuplet_count == 2
    assert events[0].tuplet_normal_count == 3

    text = score_to_jianpu_text(score)
    assert "4/3$12$" in text
    reparsed = parse_jianpu_score(text).measures[0]
    assert [event.duration for event in reparsed.events] == [Fraction(2, 3)] * 2


@pytest.mark.parametrize("mode", ["auto", "flatten"])
def test_musicxml_forward_gap_keeps_next_attack_and_anchor(
    mode: Literal["auto", "flatten"],
) -> None:
    xml = """<score-partwise><part id="P1"><measure number="8">
      <attributes><divisions>6</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>12</duration><voice>5</voice></note>
      <forward><duration>5</duration><voice>6</voice></forward>
      <note id="st__n-s1-i20"><pitch><step>G</step><octave>3</octave></pitch><duration>6</duration><voice>6</voice></note>
    </measure></part></score-partwise>"""
    document = scores_to_jianpu_document(musicxml_to_scores(xml), polyphony_mode=mode)
    assert document.text.splitlines()[-1] == "h1 5/6$0$ 5, |"
    events = parse_jianpu_score(document.text).measures[0].events
    assert (events[-1].start, events[-1].duration) == (Fraction(17, 6), Fraction(1))
    anchor = next(item for item in document.anchors if item.source_id == "s1:i20")
    encoded = document.text.encode("utf-16-le")
    assert (
        encoded[anchor.start_utf16 * 2 : anchor.end_utf16 * 2].decode("utf-16-le")
        == "5"
    )


def test_musicxml_unclosed_sextuplet_starts_preserve_the_four_beat_timeline() -> None:
    notes = "".join(
        f"""<note><pitch><step>E</step><octave>4</octave></pitch>
      <duration>8</duration><type>half</type>
      <time-modification><actual-notes>6</actual-notes><normal-notes>4</normal-notes></time-modification>
      <notations><tuplet type="start" number="{i}"/></notations></note>"""
        for i in (1, 2, 3)
    )
    xml = f"""<score-partwise><part id="P1"><measure number="19">
      <attributes><divisions>6</divisions></attributes>{notes}
    </measure></part></score-partwise>"""
    text = score_to_jianpu_text(musicxml_to_scores(xml)[0])
    assert text.splitlines()[-1] == "4/3$3$ 4/3$3$ 4/3$3$ |"
    events = parse_jianpu_score(text).measures[0].events
    assert [event.start for event in events] == [
        Fraction(0),
        Fraction(4, 3),
        Fraction(8, 3),
    ]
    assert sum(event.duration for event in events) == 4


def test_unclosed_tuplet_does_not_reach_ordinary_notes_or_later_groups() -> None:
    xml = """<score-partwise><part id="P1">
      <measure number="19"><attributes><divisions>6</divisions></attributes>
        <note><rest/><duration>8</duration><type>half</type>
          <time-modification><actual-notes>6</actual-notes><normal-notes>4</normal-notes></time-modification>
          <notations><tuplet type="start" number="1"/></notations></note>
      </measure>
      <measure number="20">
        <note><rest/><duration>6</duration></note>
        <note><rest/><duration>2</duration><notations><tuplet type="start"/></notations></note>
        <note><rest/><duration>2</duration><notations><tuplet type="stop"/></notations></note>
        <note><rest/><duration>6</duration></note>
      </measure></part></score-partwise>"""
    score = musicxml_to_scores(xml)[0]
    first = score.measures[0].events[0]
    assert first.duration == Fraction(4, 3)
    assert (first.tuplet_count, first.tuplet_normal_count) == (6, 4)
    before, start, end, after = score.measures[1].events[:4]
    assert not before.tuplet_spans and not after.tuplet_spans
    assert before.tuplet_id is after.tuplet_id is None
    assert len(start.tuplet_spans) == len(end.tuplet_spans) == 1
    assert start.tuplet_id == end.tuplet_id != first.tuplet_id
    assert start.tuplet_start and end.tuplet_stop


def test_musicxml_tuplet_boundaries_are_scoped_to_the_voice() -> None:
    xml = """<score-partwise><part id="P1">
      <measure number="1">
        <note><rest/><duration>1</duration><voice>1</voice>
          <notations><tuplet type="start"/></notations></note>
        <backup><duration>1</duration></backup>
        <note><rest/><duration>1</duration><voice>2</voice></note>
      </measure>
      <measure number="2">
        <note><rest/><duration>1</duration><voice>1</voice>
          <notations><tuplet type="stop"/></notations></note>
      </measure></part></score-partwise>"""
    first, second = musicxml_to_scores(xml)[0].measures
    start, other = first.events[:2]
    assert not other.tuplet_spans and other.tuplet_id is None
    assert start.tuplet_id == second.events[0].tuplet_id
    assert start.tuplet_start and second.events[0].tuplet_stop


@pytest.mark.parametrize("duplicate", [False, True])
def test_tuplet_stop_uses_same_notes_and_notations_as_event_reader(
    duplicate: bool,
) -> None:
    stop_id = "first" if duplicate else "last"
    xml = f"""<score-partwise><part id="P1">
      <measure number="1">
        <note id="first"><rest/><duration>1</duration>
          <notations><tuplet type="start"/></notations></note>
        <note id="{stop_id}"><rest/><duration>1</duration>
          <notations/><notations><tuplet type="stop"/></notations></note>
        <note><rest/><duration>1</duration></note>
      </measure>
      <measure number="2"><note><rest/><duration>1</duration></note></measure>
    </part></score-partwise>"""
    first, second = musicxml_to_scores(xml)[0].measures
    end = 0 if duplicate else 1
    assert first.events[end].tuplet_stop
    assert first.events[0].tuplet_id == first.events[end].tuplet_id
    assert not first.events[end + 1].tuplet_spans
    assert not second.events[0].tuplet_spans
