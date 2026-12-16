from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
from score_trans.models.provenance.entities import JianpuDocument


def _convert(body: str) -> JianpuDocument:
    xml = f"""<score-partwise><part id="P1"><measure number="1">
    <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    {body}</measure></part></score-partwise>"""
    return scores_to_jianpu_document(musicxml_to_scores(xml))


def test_interleaved_voices_fill_each_others_gaps() -> None:
    doc = _convert("""
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><voice>5</voice></note>
    <forward><duration>1</duration></forward>
    <note><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration><voice>5</voice></note>
    <note print-object="no"><rest/><duration>1</duration><voice>5</voice></note>
    <backup><duration>3</duration></backup>
    <note><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration><voice>6</voice></note>
    <forward><duration>1</duration></forward>
    <note><pitch><step>F</step><octave>4</octave></pitch><duration>1</duration><voice>6</voice></note>
    """)
    assert doc.text.splitlines()[-1] == "1 2 3 4 |"


def test_hidden_rest_preserves_only_explicit_time() -> None:
    doc = _convert("""
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
    <note print-object="no"><rest/><duration>2</duration></note>
    """)
    assert doc.text.splitlines()[-1] == "1 h0 |"


def test_backup_chord_keeps_both_anchors_and_advances_once() -> None:
    doc = _convert("""
    <note id="st__n-s1-i38"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
    <backup><duration>1</duration></backup>
    <note id="st__n-s1-i39"><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration></note>
    <note><pitch><step>G</step><octave>4</octave></pitch><duration>1</duration></note>
    """)
    assert doc.text.splitlines()[-1] == "[3+1] 5 |"
    data = doc.text.encode("utf-16-le")
    assert {
        a.source_id: data[2 * a.start_utf16 : 2 * a.end_utf16].decode("utf-16-le")
        for a in doc.anchors
    } == {"s1:i38": "1", "s1:i39": "3"}


def test_simultaneous_distinct_voices_stay_separate() -> None:
    doc = _convert("""
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice></note>
    <backup><duration>4</duration></backup>
    <note><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><voice>2</voice></note>
    """)
    assert doc.text.splitlines()[-1] == "w1 & w3 |"


def test_same_source_id_does_not_discard_chord_members() -> None:
    doc = _convert("""
    <note id="st__n-s1-i1"><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
    <note id="st__n-s1-i1"><chord/><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
    """)
    assert doc.text.splitlines()[-1] == "[1+1] |"


def test_chord_tones_keep_independent_durations_and_source() -> None:
    doc = _convert("""
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note>
    <note id="st__n-s1-i2"><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration></note>
    """)
    assert doc.text.splitlines()[-1] == "w1 & h3 h0 |"
    assert any(a.source_id == "s1:i2" for a in doc.anchors)


def test_measure_rest_preserves_duration_even_when_overfull() -> None:
    doc = _convert("""
    <note><rest measure="yes"/><duration>5</duration></note>
    <backup><duration>5</duration></backup>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><voice>2</voice></note>
    """)
    assert doc.text.splitlines()[-1] == "0---- & 1 h0. |"


def test_mixed_chord_advances_once_and_groups_equal_short_tones() -> None:
    doc = _convert("""
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration></note>
    <note><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration></note>
    <note><chord/><pitch><step>G</step><octave>4</octave></pitch><duration>1</duration></note>
    <note><pitch><step>D</step><octave>4</octave></pitch><duration>2</duration></note>
    """)
    assert doc.text.splitlines()[-1] == "h1 h2 & [5+3] h0. |"


def test_wedge_inside_a_note_writes_only_notation() -> None:
    doc = _convert("""
    <direction><direction-type><wedge type="crescendo"/></direction-type><offset>1</offset></direction>
    <direction><direction-type><wedge type="stop"/></direction-type><offset>3</offset></direction>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note>
    """)
    assert doc.text.splitlines()[-1] == r"\< w1 \! |"


def test_unpaired_tie_endpoint_does_not_consume_an_attack() -> None:
    doc = _convert("""
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><tie type="start"/></note>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration></note>
    """)
    assert doc.text.splitlines()[-1] == "h1 h1 |"


def test_unpaired_slur_stop_keeps_note_without_comment() -> None:
    doc = _convert("""
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration>
    <notations><slur type="stop"/></notations></note>
    """)
    assert doc.text.splitlines()[-1] == "w1 |"
