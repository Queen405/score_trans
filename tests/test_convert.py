import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.domain.jianpu import jianpu_to_musicxml, parse_jianpu_score
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_text,
    scores_to_jianpu_document,
)
from score_trans.domain.write.musicxml import scores_to_musicxml
from score_trans.exec.convert.actions import ConvertActions
from score_trans.models.convert.schemas import (
    MusicXmlToJianpuRequest,
)
from score_trans.models.provenance.entities import JianpuDocument
from score_trans.models.score import (
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
)
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.file_service import FileService
from score_trans.services.files.upload_service import UploadService
from score_trans.services.settings.settings_service import SettingsService


class CapturingMusicXmlToJianpu:
    def __init__(self) -> None:
        self.image_path: Path | None = None

    def execute_document(self, musicxml_path: str | Path, **kwargs) -> JianpuDocument:
        self.image_path = kwargs.get("image_path")
        return JianpuDocument(text="1=C\n4/4\n1 |", anchors=[], text_hash="hash")


def test_convert_does_not_resolve_or_call_ocr_when_setting_is_disabled(
    tmp_path,
) -> None:
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    musicxml_path = tmp_path / "score.musicxml"
    musicxml_path.write_text("<score-partwise/>", encoding="utf-8")
    image_path = tmp_path / "score.png"
    image_path.write_bytes(b"png")
    musicxml_id = uploads.register(musicxml_path)
    image_id = uploads.register(image_path)
    dao = SettingsDao(tmp_path / "settings.db", defaults={"enable_omr_ocr": "0"})
    converter = CapturingMusicXmlToJianpu()
    actions = ConvertActions(
        uploads=uploads,
        file_service=FileService(),
        musicxml_to_jianpu=converter,
        settings=SettingsService(dao),
    )

    response = actions.musicxml_to_jianpu_response(
        MusicXmlToJianpuRequest(
            musicxml_file_id=musicxml_id,
            page_image_file_id=image_id,
        )
    )

    assert response.jianpu_text == "1=C\n4/4\n1 |"
    assert converter.image_path is None


def test_musicxml_parser_restores_probe_source_id_with_coordinate_suffix() -> None:
    """虚拟漏检音符的 p<x>-<y> ID 必须回到简谱锚点。"""
    xml = """
    <score-partwise>
      <part id="P1"><measure number="1">
        <attributes><divisions>4</divisions></attributes>
        <note id="st__n-s1-p827-377">
          <pitch><step>C</step><octave>4</octave></pitch>
          <duration>4</duration><type>quarter</type>
        </note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    document = scores_to_jianpu_document([score])

    assert score.measures[0].events[0].pitches[0].source_id == "s1:p827-377"
    assert any(anchor.source_id == "s1:p827-377" for anchor in document.anchors)


def test_convert_skips_pdf_ocr_input_even_when_setting_is_enabled(tmp_path) -> None:
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    musicxml_path = tmp_path / "score.musicxml"
    musicxml_path.write_text("<score-partwise/>", encoding="utf-8")
    pdf_path = tmp_path / "score.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    musicxml_id = uploads.register(musicxml_path)
    pdf_id = uploads.register(pdf_path)
    dao = SettingsDao(tmp_path / "settings.db", defaults={"enable_omr_ocr": "1"})
    converter = CapturingMusicXmlToJianpu()
    actions = ConvertActions(
        uploads=uploads,
        file_service=FileService(),
        musicxml_to_jianpu=converter,
        settings=SettingsService(dao),
    )

    actions.musicxml_to_jianpu_response(
        MusicXmlToJianpuRequest(
            musicxml_file_id=musicxml_id,
            page_image_file_id=pdf_id,
        )
    )

    assert converter.image_path is None


def test_musicxml_preserves_double_accidentals_and_sharp_key_spelling() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><pitch><step>C</step><alter>2</alter><octave>4</octave></pitch>
          <duration>1</duration><type>quarter</type><accidental>double-sharp</accidental></note>
        <note><pitch><step>B</step><alter>-2</alter><octave>4</octave></pitch>
          <duration>1</duration><type>quarter</type><accidental>double-flat</accidental></note>
        <note><pitch><step>D</step><alter>1</alter><octave>4</octave></pitch>
          <duration>1</duration><type>quarter</type><accidental>sharp</accidental></note>
        <note><rest/><duration>1</duration><type>quarter</type></note>
      </measure></part>
    </score-partwise>
    """

    c_score = musicxml_to_scores(xml, target_key="C")[0]
    d_score = musicxml_to_scores(xml, target_key="D")[0]

    assert [
        (pitch.degree, pitch.accidental)
        for event in c_score.measures[0].events[:2]
        for pitch in event.pitches
    ] == [(1, 2), (7, -2)]
    assert "x1 bb7" in score_to_jianpu_text(c_score)
    assert d_score.measures[0].events[2].pitches[0].degree == 1
    assert d_score.measures[0].events[2].pitches[0].accidental == 1
    assert "#1" in score_to_jianpu_text(d_score)


def test_musicxml_beam_statuses_roundtrip_on_event() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><pitch><step>C</step><octave>4</octave></pitch>
          <duration>1</duration><type>eighth</type>
          <beam number="1">begin</beam>
          <beam number="2">forward-hook</beam>
        </note>
        <note><pitch><step>D</step><octave>4</octave></pitch>
          <duration>1</duration><type>eighth</type>
          <beam number="1">continue</beam>
          <beam number="2">backward-hook</beam>
        </note>
        <note><pitch><step>E</step><octave>4</octave></pitch>
          <duration>1</duration><type>eighth</type>
          <beam number="1">end</beam>
        </note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml)[0]
    events = score.measures[0].events
    assert [(beam.number, beam.status) for beam in events[0].beams] == [
        ("1", "begin"),
        ("2", "forward-hook"),
    ]
    assert [(beam.number, beam.status) for beam in events[1].beams] == [
        ("1", "continue"),
        ("2", "backward-hook"),
    ]
    assert [(beam.number, beam.status) for beam in events[2].beams] == [("1", "end")]

    roundtrip = ET.fromstring(scores_to_musicxml([score]))
    assert [
        (beam.get("number"), beam.text) for beam in roundtrip.findall(".//note/beam")
    ] == [
        ("1", "begin"),
        ("2", "forward-hook"),
        ("1", "continue"),
        ("2", "backward-hook"),
        ("1", "end"),
    ]


def test_musicxml_preserves_multiple_lyric_verses() -> None:
    source = "1=C\n4/4\n1 2 3 4 | 5 6 7 1' |\n/L: 春 q眠 & 星 闪 | q0 q觉 & 月 光/"
    xml = jianpu_to_musicxml(source)
    root = ET.fromstring(xml)
    first_note_lyrics = root.findall(".//measure[1]/note[1]/lyric")
    assert [lyric.get("number") for lyric in first_note_lyrics] == ["1", "2"]
    restored = musicxml_to_scores(xml)[0]
    assert restored.measures[0].events[0].lyrics == {1: "春", 2: "星"}
    assert any(
        block.role == "lyric" and block.text == "觉" and block.start == Fraction(1, 2)
        for block in restored.measures[1].text_blocks
    )


def test_writer_keeps_repeated_same_verse_lyrics_at_distinct_starts() -> None:
    score = JianpuScore(
        measures=[
            Measure(
                "1",
                duration=Fraction(4),
                events=[
                    Event(
                        kind="note",
                        duration=Fraction(1),
                        start=Fraction(start),
                        pitches=[JianpuPitch(1)],
                        lyrics={1: "啦"},
                    )
                    for start in range(3)
                ],
            )
        ]
    )

    text = score_to_jianpu_text(score)

    assert text.splitlines()[-1] == "/L: 啦 啦 啦/"


def test_musicxml_triplet_lyric_keeps_its_exact_timing() -> None:
    xml = """<score-partwise><part id="P1"><measure number="1">
      <attributes><divisions>3</divisions></attributes>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note>
      <note id="st__n-s1-i20"><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration>
        <lyric><text>la</text></lyric></note>
    </measure></part></score-partwise>"""
    document = scores_to_jianpu_document(musicxml_to_scores(xml))
    text = document.text
    anchor = next(item for item in document.anchors if item.source_id == "s1:i20")
    assert text[anchor.start_utf16 : anchor.end_utf16] == "2"
    assert text.endswith("/L: 1/3$0$ 1/3${la}$/")
    measure = parse_jianpu_score(text).measures[0]
    lyric = measure.text_blocks[0]
    assert (lyric.text, lyric.start, lyric.duration) == (
        "la",
        Fraction(1, 3),
        Fraction(1, 3),
    )
    assert measure.events[1].lyric == "la"
    restored = musicxml_to_scores(jianpu_to_musicxml(text))[0].measures[0].events[1]
    assert (restored.lyric, restored.start, restored.duration) == (
        "la",
        Fraction(1, 3),
        Fraction(1, 3),
    )


def test_jianpu_to_musicxml_preserves_accidental_direction_and_magnitude() -> None:
    xml = jianpu_to_musicxml("1=C\n4/4\nb2 #4 x1 bb7 |")
    root = ET.fromstring(xml)
    pitches = [
        (
            pitch.findtext("step"),
            int(pitch.findtext("alter") or 0),
            int(pitch.findtext("octave") or 0),
        )
        for pitch in root.findall(".//pitch")
    ]

    assert pitches == [
        ("D", -1, 4),
        ("F", 1, 4),
        ("C", 2, 4),
        ("B", -2, 4),
    ]


def test_jianpu_to_musicxml_uses_correct_octave_across_key_scale_boundary() -> None:
    xml = jianpu_to_musicxml("1=D\n4/4\n1 7 1' 7, |")
    root = ET.fromstring(xml)

    assert [
        (pitch.findtext("step"), int(pitch.findtext("octave") or 0))
        for pitch in root.findall(".//pitch")
    ] == [("D", 4), ("C", 5), ("D", 5), ("C", 4)]


def test_musicxml_natural_cancelling_key_sharp_becomes_natural_jianpu_degree() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>1</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><pitch><step>F</step><octave>5</octave></pitch>
          <duration>4</duration><type>whole</type><accidental>natural</accidental></note>
      </measure></part>
    </score-partwise>
    """

    score = musicxml_to_scores(xml, target_key="G")[0]
    pitch = score.measures[0].events[0].pitches[0]
    roundtrip = ET.fromstring(scores_to_musicxml([score]))

    assert (pitch.degree, pitch.accidental, pitch.octave) == (7, -1, 0)
    assert "n7" in score_to_jianpu_text(score)
    assert roundtrip.findtext(".//pitch/step") == "F"
    assert roundtrip.find(".//pitch/alter") is None
    assert roundtrip.findtext(".//pitch/octave") == "5"
