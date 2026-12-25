from __future__ import annotations

import xml.etree.ElementTree as ET

import fitz
import mido
import pytest
from score_trans.domain.jianpu import (
    jianpu_to_musicxml,
    parse_jianpu_score,
)
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.exec.convert.actions import ConvertActions
from score_trans.exec.export.actions import ExportActions
from score_trans.exec.render.actions import RenderActions
from score_trans.models.convert.schemas import MusicXmlBatchConvertRequest
from score_trans.models.export.schemas import (
    ExportMidiRequest,
    ExportMidiTextRequest,
    ExportMusicXmlRequest,
    ExportMusicXmlTextRequest,
    ExportRenderedImagesRequest,
    ExportRenderedPdfRequest,
    ExportResponse,
)
from score_trans.models.render.schemas import BatchRenderRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.export.export_service import ExportService
from score_trans.services.export.page_output import (
    svg_page_to_image,
    svg_pages_to_pdf,
)
from score_trans.services.files.upload_service import UploadService
from score_trans.services.render.engraving.scene import PublicationScene, SceneNode
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.engraving.svg_backend import scene_to_svg
from score_trans.services.render.main import render_scores_a4_pages


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("^q{2} ^h{3} 1 4 0 0 |", [(0, 62), (43, 60), (437, 64), (480, 65)]),
        ("^pys [1+3+5] 4 0 0 |", [(0, 60), (48, 64), (96, 67), (480, 65)]),
        ("^pyx [1+3+5] 4 0 0 |", [(0, 67), (48, 64), (96, 60), (480, 65)]),
        ("^pys s[1+3+5] s4 h0 0 q0 |", [(0, 60), (20, 64), (40, 67), (120, 65)]),
    ],
)
def test_midi_ornaments_play_in_preview_and_musicxml_export(
    tmp_path, body, expected
) -> None:
    text = f"1=C\n4/4\ntempo=120\n{body}"
    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    actions = ExportActions(uploads=uploads)
    xml = tmp_path / "ornaments.musicxml"
    xml.write_text(jianpu_to_musicxml(text), encoding="utf-8")
    results = (
        actions.export_midi_text(
            ExportMidiTextRequest(jianpu_text=text, playback_preview=True)
        ),
        actions.export_midi_text(ExportMidiTextRequest(jianpu_text=text)),
        actions.export_midi(ExportMidiRequest(musicxml_file_id=uploads.register(xml))),
    )
    for result in results:
        path = uploads.get_path(result.file_id)
        assert path is not None
        song = mido.MidiFile(path)
        assert song.ticks_per_beat == 480
        attacks = []
        for track in song.tracks:
            tick = 0
            for msg in track:
                tick += msg.time
                if msg.type == "note_on" and msg.velocity:
                    attacks.append((tick, msg.note))
        assert sorted(attacks, key=lambda onset: onset[0]) == expected


def test_after_grace_keeps_the_principal_tie_sounding(tmp_path) -> None:
    score = parse_jianpu_score("1=C\n4/4\ntempo=120\n^h{1} 1~ ~1 0 0 |")
    path = ExportService().export_midi(score, tmp_path / "grace-tie.mid")
    messages = []
    for track in mido.MidiFile(path).tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type in {"note_on", "note_off"}:
                messages.append((tick, msg.type, msg.note, msg.channel))
    assert sorted(messages) == [
        (0, "note_on", 60, 0),
        (437, "note_on", 60, 1),
        (480, "note_off", 60, 1),
        (960, "note_off", 60, 0),
    ]


def test_export_service_writes_musicxml(tmp_path) -> None:
    xml_text = jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 |")
    output_path = tmp_path / "out.musicxml"

    from score_trans.domain.parse.musicxml import musicxml_to_scores

    score = musicxml_to_scores(xml_text)[0]
    ExportService().export_musicxml(score, output_path, title="Test Score")

    assert output_path.exists()
    written = output_path.read_text(encoding="utf-8")
    assert '<?xml version="1.0"' in written
    assert "<score-partwise" in written
    assert "<work-title>Test Score</work-title>" in written


def test_export_musicxml_text_from_jianpu() -> None:
    actions = ExportActions(uploads=UploadService())
    req = ExportMusicXmlTextRequest(
        jianpu_text="title=测试\n1=G\n3/4\n1 2 3 |",
        filename="test.musicxml",
    )

    resp = actions.export_musicxml_text(req)

    assert isinstance(resp, ExportResponse)
    assert resp.filename == "test.musicxml"
    path = actions.uploads.get_path(resp.file_id)
    assert path is not None and path.exists()
    written = path.read_text(encoding="utf-8")
    assert "<work-title>测试</work-title>" in written
    assert "<fifths>1</fifths>" in written


def test_musicxml_text_export_joins_same_named_parts_across_pages() -> None:
    source = (
        '// @page 1\n// @part 1 name="Piano"\n1=C\n4/4\ntempo=120\n'
        "|: [1+3]~ ~[1+3] h5 | {1.} 2 3 4 5 |\n"
        '// @part 2 name="Piano"\nw1, | w2, |\n'
        '// @page 2\n// @part 1 name="Piano"\n1=G\n3/4\ntempo=90\n'
        "3 4 5 :| {2.} 7 1' 2' ||\n/L: 春 来 了/\n"
        '// @part 2 name="Piano"\nh3, 0 | h4, 0 |'
    )
    actions = ExportActions(uploads=UploadService())
    response = actions.export_musicxml_text(
        ExportMusicXmlTextRequest(jianpu_text=source)
    )
    path = actions.uploads.get_path(response.file_id)
    assert path is not None
    xml = ET.parse(path).getroot()
    assert ET.tostring(xml) == ET.tostring(ET.fromstring(jianpu_to_musicxml(source)))
    assert [p.text for p in xml.findall("./part-list/score-part/part-name")] == [
        "Piano",
        "Piano",
    ]
    upper, lower = [part.findall("measure") for part in xml.findall("part")]
    for measures in (upper, lower):
        assert [m.get("number") for m in measures] == ["1", "2", "3", "4"]
        assert measures[2].findtext("attributes/key/fifths") == "1"
        assert measures[2].findtext("attributes/time/beats") == "3"
    assert [
        (m.get("number"), sound.get("tempo"))
        for m in upper
        for sound in m.findall("direction/sound")
    ] == [("1", "120"), ("3", "90")]
    assert upper[1].find("barline/ending[@number='1'][@type='start']") is not None
    assert upper[2].find("barline/ending[@number='1'][@type='stop']") is not None
    assert upper[2].find("barline/repeat[@direction='backward']") is not None
    assert [lyric.text for lyric in upper[2].findall("note/lyric/text")] == [
        "春",
        "来",
        "了",
    ]
    for path in ("note/tie", "note/notations/tied"):
        assert [tie.get("type") for tie in upper[0].findall(path)] == [
            "start",
            "start",
            "stop",
            "stop",
        ]


def test_musicxml_text_roundtrip_keeps_padding_rest_hidden() -> None:
    from score_trans.domain.parse.musicxml import musicxml_to_scores

    xml = jianpu_to_musicxml("1=C\n4/4\n| 1 2 3 4 |")
    root = ET.fromstring(xml)
    hidden_note = root.find(".//note[@print-object='no']")
    assert hidden_note is not None and hidden_note.find("rest") is not None
    rest = musicxml_to_scores(xml)[0].measures[0].events[0]
    assert rest.kind == "rest" and rest.hidden and rest.start == 0
    assert rest.duration == 4


def test_export_musicxml_from_file_id(tmp_path) -> None:
    uploads = UploadService()
    original = tmp_path / "original.musicxml"
    original.write_text(jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 |"), encoding="utf-8")
    file_id = uploads.register(original)

    actions = ExportActions(uploads=uploads)
    req = ExportMusicXmlRequest(
        musicxml_file_id=file_id,
        target_key="D",
        filename="transposed.musicxml",
    )

    resp = actions.export_musicxml(req)

    assert resp.filename == "transposed.musicxml"
    path = uploads.get_path(resp.file_id)
    assert path is not None and path.exists()
    written = path.read_text(encoding="utf-8")
    assert "<fifths>2</fifths>" in written


def _register_svg_page(uploads: UploadService, tmp_path, name: str, x: int) -> str:
    path = tmp_path / name
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="595" height="842" '
        f'viewBox="0 0 595 842"><path d="M{x} 20h100v20h-100z"/></svg>',
        encoding="utf-8",
    )
    return uploads.register(path)


def test_rendered_pdf_export_uses_svg_pages_directly(tmp_path) -> None:
    uploads = UploadService()
    page_ids = [
        _register_svg_page(uploads, tmp_path, "page-1.svg", 20),
        _register_svg_page(uploads, tmp_path, "page-2.svg", 40),
    ]

    response = ExportActions(uploads=uploads).export_rendered_pdf(
        ExportRenderedPdfRequest(svg_file_ids=page_ids, filename="score")
    )

    output = uploads.get_path(response.file_id)
    assert output is not None and output.read_bytes().startswith(b"%PDF")
    assert response.filename == "score.pdf"
    assert len(fitz.open(output)) == 2


@pytest.mark.parametrize(
    ("image_format", "magic", "suffix"),
    [("png", b"\x89PNG", ".png"), ("jpeg", b"\xff\xd8\xff", ".jpg")],
)
def test_rendered_image_export_uses_svg_page_directly(
    tmp_path, image_format: str, magic: bytes, suffix: str
) -> None:
    uploads = UploadService()
    page_id = _register_svg_page(uploads, tmp_path, "page.svg", 20)

    response = ExportActions(uploads=uploads).export_rendered_images(
        ExportRenderedImagesRequest(
            svg_file_ids=[page_id],
            filename="score",
            format=image_format,
            dpi=150,
        )
    )

    output = uploads.get_path(response.files[0].file_id)
    assert output is not None and output.read_bytes().startswith(magic)
    assert response.files[0].filename == f"score{suffix}"


def test_text_exports_preserve_multi_part_structure() -> None:
    uploads = UploadService()
    actions = ExportActions(uploads=uploads)
    text = (
        '// @part 1 name="高音"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="低音"\n1=C\n4/4\n5 6 7 1\' |'
    )

    xml_response = actions.export_musicxml_text(
        ExportMusicXmlTextRequest(jianpu_text=text, title="双声部")
    )
    xml_path = uploads.get_path(xml_response.file_id)
    assert xml_path is not None
    root = ET.fromstring(xml_path.read_text(encoding="utf-8"))
    assert len(root.findall("./part-list/score-part")) == 2
    assert len(root.findall("./part")) == 2

    midi_response = actions.export_midi_text(
        ExportMidiTextRequest(jianpu_text=text, title="双声部")
    )
    midi_path = uploads.get_path(midi_response.file_id)
    assert midi_path is not None
    midi = mido.MidiFile(midi_path)
    assert len(midi.tracks) == 2


def test_multi_page_midi_merges_parts_across_pages(tmp_path) -> None:
    uploads = UploadService()
    actions = ExportActions(uploads=uploads)
    text = (
        '// @page 1 name="p1.png"\n'
        '// @part 1 name="Voice"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="Piano"\n1=C\n4/4\n5 6 7 1\' |\n'
        '// @page 2 name="p2.png"\n'
        '// @part 1 name="Voice"\n1=C\n4/4\n2 3 4 5 |\n'
        "// @part 2 name=\"Piano\"\n1=C\n4/4\n6 7 1' 2' |"
    )

    midi_response = actions.export_midi_text(
        ExportMidiTextRequest(jianpu_text=text, title="多页多声部")
    )
    midi_path = uploads.get_path(midi_response.file_id)
    assert midi_path is not None
    midi = mido.MidiFile(midi_path)
    assert len(midi.tracks) == 2

    for track in midi.tracks:
        abs_time = 0
        note_times: list[int] = []
        for msg in track:
            abs_time += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                note_times.append(abs_time)
        assert len(note_times) == 8, (
            f"Track {track.name}: expected 8 notes, got {len(note_times)}"
        )
        assert note_times[3] < note_times[4], (
            f"Track {track.name}: page 2 notes must start after page 1 ends, "
            f"got {note_times[3]} -> {note_times[4]}"
        )


def test_midi_export_rejects_microtones_without_pitch_bend(tmp_path) -> None:
    score = parse_jianpu_score("1=C\n4/4\nqs1 2 3 4 |")
    output_path = tmp_path / "microtonal.mid"

    with pytest.raises(ValueError, match="pitch bend"):
        ExportService().export_midi(score, output_path)

    assert not output_path.exists()


def _midi_tempo_events(midi: mido.MidiFile) -> list[tuple[int, float]]:
    absolute_tick = 0
    events: list[tuple[int, float]] = []
    for msg in midi.tracks[0]:
        absolute_tick += msg.time
        if msg.type == "set_tempo":
            events.append((absolute_tick, mido.tempo2bpm(msg.tempo)))
    return events


def test_midi_export_uses_score_tempo(tmp_path) -> None:
    score = parse_jianpu_score("1=C\ntempo=60\n4/4\n1 2 3 4 |")
    output_path = tmp_path / "with_tempo.mid"
    ExportService().export_midi_scores([score], output_path)

    midi = mido.MidiFile(output_path)
    assert _midi_tempo_events(midi) == [(0, pytest.approx(60))]


def test_midi_export_tempo_falls_back_to_default(tmp_path) -> None:
    from score_trans.models.score import DEFAULT_TEMPO

    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    output_path = tmp_path / "no_tempo.mid"
    ExportService().export_midi_scores([score], output_path)

    midi = mido.MidiFile(output_path)
    assert _midi_tempo_events(midi) == [(0, pytest.approx(DEFAULT_TEMPO))]


def test_midi_export_writes_measure_level_tempo_map(tmp_path) -> None:
    score = parse_jianpu_score(
        "tempo=120\n1=C\n4/4\n1 2 3 4 |\ntempo=80\n5 6 7 1 |\n1 2 3 4 |"
    )
    output_path = tmp_path / "tempo-map.mid"
    ExportService().export_midi_scores([score], output_path)

    midi = mido.MidiFile(output_path)
    assert _midi_tempo_events(midi) == [
        (0, pytest.approx(120)),
        (4 * midi.ticks_per_beat, pytest.approx(80)),
    ]


def test_midi_export_inherits_tempo_across_pages(tmp_path) -> None:
    text = (
        '// @page 1\n// @part 1 name="A"\ntempo=75\n1=C\n6/8\n1 2 3 |\n'
        '// @page 2\n// @part 1 name="A"\n1 2 3 |\ntempo=90\n4/4\n1=C\n'
        '// @page 3\n// @part 1 name="A"\n1 2 3 4 |'
    )
    actions = ExportActions(uploads=UploadService())
    response = actions.export_midi_text(ExportMidiTextRequest(jianpu_text=text))
    midi_path = actions.uploads.get_path(response.file_id)
    assert midi_path is not None
    midi = mido.MidiFile(midi_path)

    # 第 2 页首小节沿用 75 BPM；其页尾 tempo=90 在第 3 页首小节生效。
    assert _midi_tempo_events(midi) == [
        (0, pytest.approx(75)),
        (6 * midi.ticks_per_beat, pytest.approx(90)),
    ]


def test_batch_musicxml_conversion_keeps_multipart_page_timing_through_render_and_midi(
    tmp_path,
) -> None:
    first_xml = """<score-partwise>
      <part id="P1"><measure number="1">
        <attributes><divisions>6</divisions><time><beats>6</beats><beat-type>8</beat-type></time></attributes>
        <direction><sound tempo="75"/></direction>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>18</duration></note>
      </measure></part>
      <part id="P2"><measure number="1">
        <attributes><divisions>2</divisions></attributes>
        <note><rest measure="yes"/><duration>6</duration></note>
      </measure></part>
    </score-partwise>"""
    second_xml = """<score-partwise>
      <part id="P1">
        <measure number="2">
          <forward><duration>2</duration></forward>
          <note id="st__n-s2-i20"><pitch><step>D</step><octave>4</octave></pitch><duration>4</duration></note>
          <note><pitch><step>E</step><octave>4</octave></pitch><duration>12</duration></note>
        </measure>
        <measure number="3">
          <attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>
          <direction><sound tempo="90"/></direction>
          <note><pitch><step>F</step><octave>4</octave></pitch><duration>12</duration></note>
        </measure>
      </part>
      <part id="P2">
        <measure number="2">
          <note><pitch><step>G</step><octave>3</octave></pitch><duration>6</duration></note>
        </measure>
        <measure number="3">
          <note print-object="no"><rest measure="yes"/><duration>4</duration></note>
        </measure>
      </part>
    </score-partwise>"""
    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    response = ConvertActions(uploads=uploads).musicxml_batch_to_jianpu(
        MusicXmlBatchConvertRequest(
            pages=[
                {"page_id": str(i), "kind": "musicxml", "working_musicxml": xml}
                for i, xml in enumerate((first_xml, second_xml), start=1)
            ]
        )
    )
    text = "\n".join(
        f"// @page {i}\n{page.jianpu_text}"
        for i, page in enumerate(response.pages, start=1)
    )
    parts = parse_jianpu_parts(text)
    assert len(parts) == 4
    assert [(m.beats_per_measure, m.beat_type) for m in parts[2].score.measures] == [
        (6, 8),
        (2, 4),
    ]
    # 第二分谱没有自己的拍号声明，不能继承第一分谱的 6/8；3 拍写成 3/4。
    assert [(m.beats_per_measure, m.beat_type) for m in parts[3].score.measures] == [
        (3, 4),
        (2, 4),
    ]
    # The first part carries the shared tempo map for all playback tracks.
    assert [m.tempo for m in parts[2].score.measures] == [75, 90]
    assert "1/3$0$ 2/3$2$ h3" in response.pages[1].jianpu_text
    assert response.pages[1].jianpu_text.splitlines()[-1] == "2/4 |"
    assert parts[3].score.measures[1].events[0].hidden

    rendered = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[
                {
                    "source_page_index": i,
                    "jianpu_text": page.jianpu_text,
                    "text_anchors": page.text_anchors,
                }
                for i, page in enumerate(response.pages)
            ]
        )
    )
    svgs = []
    for page in rendered.pages:
        path = uploads.get_path(page.svg_file_id)
        assert path is not None
        svgs.append(path.read_text(encoding="utf8"))
    assert sum(svg.count('data-syntax-error="1"') for svg in svgs) == 0
    assert any('data-source-ids="p1|s2:i20"' in svg for svg in svgs)

    exported = ExportActions(uploads=uploads).export_midi_text(
        ExportMidiTextRequest(jianpu_text=text)
    )
    midi_path = uploads.get_path(exported.file_id)
    assert midi_path is not None
    midi = mido.MidiFile(midi_path)
    ppq = midi.ticks_per_beat
    assert _midi_tempo_events(midi) == [
        (0, pytest.approx(75)),
        (6 * ppq, pytest.approx(90)),
    ]
    attacks_by_track = []
    for track in midi.tracks:
        tick = 0
        attacks = []
        for msg in track:
            tick += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                attacks.append(tick)
        attacks_by_track.append(attacks)
    assert attacks_by_track == [[0, 3 * ppq + ppq // 3, 4 * ppq, 6 * ppq], [3 * ppq]]


def test_midi_export_tempo_only_on_track0(tmp_path) -> None:
    """set_tempo 仅写在 track 0，非首 track 不写（符合 MIDI 规范）。"""
    text = (
        '// @part 1 name="高音"\n1=C\n4/4\n1 2 3 4 |\n'
        '// @part 2 name="低音"\n1=C\n4/4\n5 6 7 1\' |'
    )
    actions = ExportActions(uploads=UploadService())
    resp = actions.export_midi_text(ExportMidiTextRequest(jianpu_text=text))
    midi_path = actions.uploads.get_path(resp.file_id)
    assert midi_path is not None
    midi = mido.MidiFile(midi_path)

    assert len(midi.tracks) == 2
    tempo_msgs = [
        msg for track in midi.tracks for msg in track if msg.type == "set_tempo"
    ]
    assert len(tempo_msgs) == 1, "set_tempo 应仅出现一次（track 0）"
    assert _midi_tempo_events(midi) == [(0, pytest.approx(120))]


def test_midi_export_writes_time_signature(tmp_path) -> None:
    """track 0 写入 time_signature meta，拍号从 score 读取。"""
    score_44 = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    output_44 = tmp_path / "ts_44.mid"
    ExportService().export_midi_scores([score_44], output_44)
    midi_44 = mido.MidiFile(output_44)
    ts_msgs = [m for m in midi_44.tracks[0] if m.type == "time_signature"]
    assert len(ts_msgs) == 1
    assert ts_msgs[0].numerator == 4
    assert ts_msgs[0].denominator == 4

    # 3/8 拍号
    score_38 = parse_jianpu_score("1=C\n3/8\n1 2 3 |")
    output_38 = tmp_path / "ts_38.mid"
    ExportService().export_midi_scores([score_38], output_38)
    midi_38 = mido.MidiFile(output_38)
    ts_38 = [m for m in midi_38.tracks[0] if m.type == "time_signature"]
    assert len(ts_38) == 1
    assert ts_38[0].numerator == 3
    assert ts_38[0].denominator == 8


def test_export_midi_route_uses_source_tempo_and_has_no_override(tmp_path) -> None:
    from score_trans.models.export.schemas import ExportMidiRequest

    uploads = UploadService()
    original = tmp_path / "original.musicxml"
    original.write_text(
        jianpu_to_musicxml("tempo=100\n1=C\n4/4\n1 2 3 4 |"),
        encoding="utf-8",
    )
    file_id = uploads.register(original)

    actions = ExportActions(uploads=uploads)
    req = ExportMidiRequest(
        musicxml_file_id=file_id,
        target_key="G",
        filename="test.mid",
    )
    resp = actions.export_midi(req)

    assert resp.filename == "test.mid"
    midi_path = uploads.get_path(resp.file_id)
    assert midi_path is not None and midi_path.exists()
    midi = mido.MidiFile(midi_path)
    assert _midi_tempo_events(midi) == [(0, pytest.approx(100))]
    assert "midi_tempo" not in ExportMidiRequest.model_fields
    assert "midi_tempo" not in ExportMidiTextRequest.model_fields


def _a4_svg_from_jianpu(text: str) -> str:
    return render_scores_a4_pages([parse_jianpu_score(text)])[0].svg


def _pixel_ratios(pixmap: fitz.Pixmap) -> tuple[float, float]:
    """返回 (纯黑像素占比, 纯白像素占比)。"""
    total = pixmap.width * pixmap.height
    black = pixmap.samples.count(b"\x00\x00\x00") / total
    white = pixmap.samples.count(b"\xff\xff\xff") / total
    return black, white


def test_rendered_png_export_is_not_monochrome(tmp_path) -> None:
    """回归：MuPDF 不解析 <style>，修复前导出 PNG 约 99.9% 纯黑。"""
    svg = _a4_svg_from_jianpu("1=C\n4/4\n1 2 3 4 | 5 6 7 1' |")
    output = tmp_path / "page.png"

    svg_page_to_image(svg.encode("utf-8"), output, dpi=72)

    assert output.read_bytes().startswith(b"\x89PNG")
    document = fitz.open(output)
    try:
        pixmap = document[0].get_pixmap()
    finally:
        document.close()
    black, white = _pixel_ratios(pixmap)

    assert black < 0.99, f"导出 PNG 仍接近全黑（black={black:.2%}），CSS 未内联"
    ink = 1.0 - white
    assert ink > 0.001, f"导出 PNG 墨迹不足（ink={ink:.2%}），内容未渲染"


def test_rendered_pdf_export_is_not_monochrome_and_hides_helper_text(tmp_path) -> None:
    """回归：PDF 导出同样全黑；且 opacity=0 辅助文本被画进文本层。"""
    svg = _a4_svg_from_jianpu("1=C\n4/4\n1 2 3 4 | 5 6 7 1' |")
    output = tmp_path / "score.pdf"

    svg_pages_to_pdf([svg.encode("utf-8")], output)

    assert output.read_bytes().startswith(b"%PDF")
    document = fitz.open(output)
    try:
        assert len(document) == 1
        pixmap = document[0].get_pixmap()
        black, white = _pixel_ratios(pixmap)
        text_layer = str(document[0].get_text())
    finally:
        document.close()

    assert black < 0.99, f"导出 PDF 仍接近全黑（black={black:.2%}），CSS 未内联"
    ink = 1.0 - white
    assert ink > 0.0005, f"导出 PDF 墨迹不足（ink={ink:.2%}），内容未渲染"
    assert not text_layer.strip(), (
        f"opacity=0 辅助文本泄漏进 PDF 文本层: {text_layer!r}"
    )


def test_scene_to_svg_inlines_class_presentation_attributes() -> None:
    scene = PublicationScene(100.0, 100.0, 0)
    scene.add(
        SceneNode(
            "rect",
            {
                "class": "page-background",
                "x": 0,
                "y": 0,
                "width": 100,
                "height": 100,
            },
        )
    )
    scene.add(
        SceneNode(
            "line",
            {
                "class": "measure",
                "x1": 1,
                "y1": 2,
                "x2": 3,
                "y2": 4,
                "stroke-width": 2.5,
            },
        )
    )

    root = ET.fromstring(scene_to_svg(scene, PublicationStyle()))
    background = next(
        node for node in root.iter() if node.attrib.get("class") == "page-background"
    )
    measure = next(
        node for node in root.iter() if node.attrib.get("class") == "measure"
    )

    assert background.attrib["fill"] == "#fff"
    assert measure.attrib["stroke"] == "#171717"
    assert measure.attrib["fill"] == "none"
    assert measure.get("stroke-linecap", "butt") == "butt"
    assert measure.attrib["stroke-width"] == "2.5"  # 内联属性优先，不被 CSS 覆盖


def test_scene_to_svg_keeps_existing_inline_fill_over_css() -> None:
    scene = PublicationScene(100.0, 100.0, 0)
    scene.add(
        SceneNode(
            "circle",
            {"class": "rhythm-dot", "cx": 1, "cy": 2, "r": 1.5, "fill": "#ff0000"},
        )
    )

    svg = scene_to_svg(scene, PublicationStyle())
    root = ET.fromstring(svg)
    dot = next(node for node in root.iter() if node.attrib.get("class") == "rhythm-dot")

    assert dot.attrib["fill"] == "#ff0000"
    assert svg.count('fill="#171717"') == 0


def test_rendered_svg_elements_carry_paint_attributes() -> None:
    """真实渲染产物：带 class 的元素序列化后带 fill/stroke，文本组继承填充色。"""
    root = ET.fromstring(_a4_svg_from_jianpu("1=C\n4/4\n1 2 3 4 |"))

    background = next(
        node for node in root.iter() if node.attrib.get("class") == "page-background"
    )
    assert background.attrib["fill"] == "#fff"

    barlines = [
        node
        for node in root.iter()
        if "measure" in node.attrib.get("class", "").split()
    ]
    assert barlines
    for node in barlines:
        assert node.attrib["stroke"] == "#171717"
        assert node.attrib["fill"] == "none"

    title = next(
        node for node in root.iter() if node.attrib.get("class") == "score-meta"
    )
    assert title.attrib["fill"] == "#181818"

    # 渲染器原本就内联 fill="#171717" 的元素（如 octave-dot）属性必须保留
    score_with_dot = _a4_svg_from_jianpu("1=C\n4/4\n1 2 3 1' |")
    dotted_root = ET.fromstring(score_with_dot)
    dots = [
        node for node in dotted_root.iter() if node.attrib.get("class") == "octave-dot"
    ]
    assert dots
    assert all(node.attrib["fill"] == "#171717" for node in dots)
