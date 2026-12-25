from __future__ import annotations

from fractions import Fraction
import xml.etree.ElementTree as ET

import pytest

from score_trans.domain.jianpu import jianpu_to_musicxml, musicxml_to_jianpu
from score_trans.domain.notation.harmony import (
    KIND_SUFFIX,
    ChordSpec,
    chord_display,
    chord_spec_from_label,
    transpose_chord_spec,
)
from score_trans.domain.parse.jianpu_text import (
    parse_jianpu_parts,
    parse_jianpu_score,
)
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_text
from score_trans.domain.transpose.rekey import rekey_text
from score_trans.domain.transpose.rekey_pitch import transpose_chord_labels
from score_trans.domain.write.jianpu_text import (
    score_to_jianpu_document,
    score_to_jianpu_text,
    scores_to_jianpu_text,
)


def _xml_with_harmonies(extra_before_note: str = "", second_bar: str = "") -> str:
    return f"""<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>Flute</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      {extra_before_note}
      <harmony><root><root-step>C</root-step></root><kind>major</kind></harmony>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>8</duration><type>half</type></note>
      <harmony><root><root-step>A</root-step></root><kind text="m7">minor-seventh</kind></harmony>
      <note><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
      <harmony><root><root-step>G</root-step></root><kind>dominant</kind><offset>-4</offset></harmony>
      <note><pitch><step>F</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
    </measure>
    <measure number="2">
      <harmony><root><root-step>B</root-step><root-alter>-1</root-alter></root><kind>dominant</kind></harmony>
      <note><pitch><step>G</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
      <harmony><root><root-step>C</root-step></root><kind>major</kind><bass><bass-step>G</bass-step></bass></harmony>
      <note><pitch><step>C</step><octave>5</octave></pitch><duration>12</duration><type>half</type><dot/></note>
      {second_bar}
    </measure>
  </part>
</score-partwise>"""


def _chord_blocks(score):
    return [
        [
            (b.text, b.start, b.direction_lane)
            for b in m.text_blocks
            if b.role == "chord"
        ]
        for m in score.measures
    ]


def test_musicxml_harmony_import_and_slash_slash_chord_label() -> None:
    xml = _xml_with_harmonies()
    text = musicxml_to_jianpu(xml)
    assert "/C:" in text
    assert "C/G" in text

    score = parse_jianpu_score(text)
    chords = _chord_blocks(score)
    # C at 0, Am7 at 2, G7 offset -4 divisions (-1 beat) placed before note at cursor=3 -> start=2; same-time lane bump -> lane 2
    assert chords[0] == [
        ("C", Fraction(0), 1),
        ("Am7", Fraction(2), 1),
        ("G7", Fraction(2), 2),
    ]
    assert chords[1] == [("Bb7", Fraction(0), 1), ("C/G", Fraction(1), 1)]
    # Manual bare C/G inside /C: must not terminate block early
    manual = "1=C\n4/4\n1 2 3 4 |\n/C: {C/G} q{F#m7/C#} 1/3${G7}$ 1/3$0$ q0 {D} /"
    parsed = parse_jianpu_score(manual)
    got = [
        (b.text, b.start, b.direction_lane)
        for b in parsed.measures[0].text_blocks
        if b.role == "chord"
    ]
    assert got == [
        ("C/G", Fraction(0), 1),
        ("F#m7/C#", Fraction(1), 1),
        ("G7", Fraction(3, 2), 1),
        ("D", Fraction(8, 3), 1),
    ]


@pytest.mark.parametrize(("kind", "suffix"), sorted(KIND_SUFFIX.items()))
def test_kind_suffix_mapping_covers_table(kind: str, suffix: str) -> None:
    spec = ChordSpec(root_step="C", kind=kind)
    assert chord_display(spec) == f"C{suffix}"
    xml = f"""<score-partwise><part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <harmony><root><root-step>C</root-step></root><kind>{kind}</kind></harmony>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note></measure></part></score-partwise>"""
    scores = musicxml_to_scores(xml)
    blocks = [b for b in scores[0].measures[0].text_blocks if b.role == "chord"]
    assert len(blocks) == 1 and blocks[0].text == f"C{suffix}"


def test_kind_text_override_and_root_only() -> None:
    spec = ChordSpec(root_step="A", kind="minor", kind_text="", kind_text_explicit=True)
    assert chord_display(spec) == "A"
    spec2 = ChordSpec(
        root_step="C", kind="minor-seventh", kind_text="m7", kind_text_explicit=True
    )
    assert chord_display(spec2) == "Cm7"


def test_musicxml_jianpu_musicxml_roundtrip_positions_and_xsd_order() -> None:
    xml = _xml_with_harmonies()
    text = musicxml_to_jianpu(xml)
    exported = jianpu_to_musicxml(text)
    root = ET.fromstring(exported)
    assert root.findall(".//direction-type/harmony") == []

    for measure in root.findall("./part/measure"):
        divisions = int(measure.findtext("./attributes/divisions") or "8")
        cursor = Fraction(0)
        found: list[Fraction] = []
        for child in measure:
            if child.tag == "forward":
                cursor += Fraction(int(child.findtext("duration") or "0"), divisions)
            elif child.tag == "backup":
                cursor -= Fraction(int(child.findtext("duration") or "0"), divisions)
            elif child.tag == "harmony":
                assert child in list(measure)
                assert child.find("offset") is None
                assert child.find("inversion") is None
                assert child.find("voice") is None
                off = child.findtext("offset")
                at = cursor + (Fraction(off) / divisions if off else Fraction(0))
                found.append(at)
                tags = [node.tag for node in child]
                order_rank = {"root": 0, "kind": 1, "bass": 2, "offset": 3, "staff": 4}
                assert [order_rank[t] for t in tags] == sorted(
                    order_rank[t] for t in tags
                )
            elif tag_is_note(child):
                cursor += Fraction(int(child.findtext("duration") or "0"), divisions)

    assert found
    scores_back = musicxml_to_scores(exported)
    chords_back = _chord_blocks(scores_back[0])
    assert [(t, s) for t, s, _ in chords_back[0]] == [
        ("C", Fraction(0)),
        ("Am7", Fraction(2)),
        ("G7", Fraction(2)),
    ]
    assert chords_back[1] == _chord_blocks(parse_jianpu_score(text))[1]


def tag_is_note(el: ET.Element) -> bool:
    return el.tag == "note"


def test_multi_part_chords_and_page_sections_not_mixed() -> None:
    doc = """// @page 1 name="p1"
// @part 1 name="右手"
1=C 4/4
1 2 3 4 |
/C: {C} q0 q{Am7} q0 /
// @part 2 name="左手"
1=C 4/4
w1 |
/C: {F} w0 /"""
    parts = parse_jianpu_parts(doc)
    assert len(parts) == 2
    c1 = _chord_blocks(parts[0].score)
    c2 = _chord_blocks(parts[1].score)
    assert [(t, s) for t, s, _ in c1[0]] == [
        ("C", Fraction(0)),
        ("Am7", Fraction(3, 2)),
    ]
    assert [(t, s) for t, s, _ in c2[0]] == [("F", Fraction(0))]
    assert scores_to_jianpu_text([p.score for p in parts]) == scores_to_jianpu_text(
        [
            p.score
            for p in parse_jianpu_parts(scores_to_jianpu_text([p.score for p in parts]))
        ]
    )


def test_local_measure_edit_preserves_other_chords() -> None:
    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1' | 1 2 3 4 |\n/C: {C} | {Am7} | {G7} /"
    edited = text.replace("5 6 7 1' |", "h5 6 7 |", 1)
    score = parse_jianpu_score(edited)
    assert [b.text for b in score.measures[0].text_blocks if b.role == "chord"] == ["C"]
    assert [b.text for b in score.measures[2].text_blocks if b.role == "chord"] == [
        "G7"
    ]
    assert score_to_jianpu_text(score).endswith("/C: w{C} | w{Am7} | w{G7} /")


def test_transpose_and_rekey_preserve_positions() -> None:
    assert (
        chord_display(transpose_chord_spec(chord_spec_from_label("C"), 5, "F")) == "F"
    )
    assert (
        chord_display(transpose_chord_spec(chord_spec_from_label("Am7"), 5, "F"))
        == "Dm7"
    )
    assert (
        chord_display(transpose_chord_spec(chord_spec_from_label("C/G"), 2, "D"))
        == "D/A"
    )
    assert (
        chord_display(transpose_chord_spec(chord_spec_from_label("A"), 1, "Bb")) == "Bb"
    )

    # 后端 rekey（用户改 1= 调号保持发声音高不变）：旋律数字重写，字母和弦保持原发声不变
    original = "1=C\n4/4\n1 2 3 4 |\n/C: h{C} h{Am7} /"
    rekeyed = rekey_text(original.replace("1=C", "1=G"), original).text
    assert "/C: h{C} h{Am7} /" in rekeyed
    sc = parse_jianpu_score(rekeyed)
    assert [b.text for b in sc.measures[0].text_blocks if b.role == "chord"] == [
        "C",
        "Am7",
    ]


@pytest.mark.parametrize(
    "block",
    [
        "/C: {C /",
        "/C: {C} | {D} /",
        "/C: q0 q0 q0 q0 q0 q0 q0 q0 q0 {C} /",
        "/C: h{C} q{Am7} | {D} /",
    ],
)
def test_strict_rejects_invalid_chord_blocks(block: str) -> None:
    text = f"1=C\n4/4\n1 2 3 4 |\n{block}"
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score(text)


def test_chord_delta_may_cross_measure_end_but_start_must_be_inside() -> None:
    # h{Am7} starts at beat 3 and advances 2 beats to 5; start=3 is inside 4/4.
    text = "1=C\n4/4\n1 2 3 4 |\n/C: q0 q0 q0 q0 q0 q0 h{Am7} /"
    score = parse_jianpu_score(text)
    got = [
        (b.text, b.start) for b in score.measures[0].text_blocks if b.role == "chord"
    ]
    assert got == [("Am7", Fraction(3))]
    edge = "1=C\n4/4\n1 2 3 4 |\n/C: h{C} h{Am7} {F} /"
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score(edge)


def test_transpose_chord_labels_keep_prefix_bars_and_lanes() -> None:
    text = (
        "1=C\n4/4\n1 2 3 4 |\n/C: q0 {C/G} q{Am7} & {0} h{C} 3/4${G7}$ 2/3$0$ Dm7 | C /"
    )
    out = transpose_chord_labels(text, 2, "D")
    assert out.endswith("/C: q0 {D/A} q{Bm7} & {0} h{D} 3/4${A7}$ 2/3$0$ Em7 | D /")
    assert transpose_chord_labels(text, 0, "C") == text
    down = transpose_chord_labels("/C: {G} {Em7} {D/A} /", -7, "C")
    assert down == "/C: {C} {Am7} {G/D} /"
    up7 = transpose_chord_labels("/C: {C} {Am7} /", 7, "G")
    assert up7 == "/C: {G} {Em7} /"
    b_flat = transpose_chord_labels("/C: {A} /", 1, "F")
    assert b_flat == "/C: {Bb} /"


def test_duplicate_and_inline_chord_blocks_rejected() -> None:
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score("1 2 |\n/C: {C} /\n/C: {D} /")
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score("1 2 /C: {C} /")


def test_preview_recovery_keeps_melody_and_exact_utf16_diagnostic() -> None:
    # Bar 1 valid C; Bar 2 has invalid brace token q{; Bar 3 valid G.
    bad = "q{Am7"
    text = f"title=和弦🎵\n1=C\n4/4\n1 2 3 4 |\n1 2 3 4 |\n5 6 7 1' |\n/C: h{{C}} | {{D}} {bad} | w{{G7}} /"
    parts = parse_jianpu_parts(text, recover=True)
    score = parts[0].score
    assert len(score.measures) == 3
    assert all(len(m.events) == 4 for m in score.measures)
    assert [b.text for b in score.measures[0].text_blocks if b.role == "chord"] == ["C"]
    assert [b.text for b in score.measures[2].text_blocks if b.role == "chord"] == [
        "G7"
    ]
    assert score.measures[1].syntax_error

    diags = validate_jianpu_text(text)
    chord_diags = [d for d in diags if d.description.key.startswith("diagnostic.chord")]
    assert chord_diags, [d.description.key for d in diags]
    hit = any(d.description.key == "diagnostic.chordBraces" for d in chord_diags)
    assert hit, [(d.description.key, d.start, d.end) for d in chord_diags]
    for d in chord_diags:
        if d.description.key == "diagnostic.chordBraces":
            raw = text.encode("utf-16-le")[: d.start * 2].decode("utf-16-le")
            assert d.start == len(raw.encode("utf-16-le")) // 2
            seg = text.encode("utf-16-le")[d.start * 2 : d.end * 2].decode("utf-16-le")
            assert bad in seg, (seg, d.start, d.end, text)

    with pytest.raises(JianpuSyntaxError) as caught:
        parse_jianpu_parts(text)
    assert caught.value.token.start_utf16 is not None


def _boxes_from_svg(svg: str, cls: str) -> list[tuple[float, float, float, float]]:
    out = []
    for match in __import__("re").finditer(r'<g[^>]*class="' + cls + r'"[^>]*>', svg):
        tag = match.group(0)
        m = __import__("re").search(r'data-bbox="([^"]+)"', tag)
        if m:
            out.append(tuple(float(v) for v in m.group(1).split()))
    return out


def test_chords_render_above_notes_without_overlap_and_reserve_height() -> None:
    from score_trans.services.render.render_service import PublicationRenderService

    base_notes = "q1 q2 q3 q4 q1 q2 q3 q4 | h5 h6 |"
    chord_block = "/C: q{Cmaj7} q{Am7/G} q{F#m7b5} q{D9sus4} q{E7#9} q{G13} q{Am7} q{Bbmaj7} | w{C/G} /"
    plain = "1=C\n4/4\n" + base_notes
    with_chords = plain + "\n" + chord_block

    svc = PublicationRenderService()
    svg_plain = svc.build_scores_a4_publication_pages(
        [parse_jianpu_score(plain)], title="t"
    )[0].svg
    svg_chord = svc.build_scores_a4_publication_pages(
        [parse_jianpu_score(with_chords)], title="t"
    )[0].svg

    boxes = _boxes_from_svg(svg_chord, "chord-symbol")
    assert len(boxes) == 9, len(boxes)
    row1 = sorted(boxes[:8], key=lambda b: b[0])
    for a, b in zip(row1, row1[1:]):
        assert a[0] + a[2] < b[0], (a, b)
    note_boxes = _boxes_from_svg(svg_chord, "note")
    min_note_top = min(b[1] for b in note_boxes)
    assert all(b[1] + b[3] < min_note_top for b in boxes), (boxes, min_note_top)
    # 有和弦时音符被向下推，为上方和弦预留空间
    plain_note_top = min(b[1] for b in _boxes_from_svg(svg_plain, "note"))
    assert min_note_top > plain_note_top + 10


def test_mid_note_offset_chord_lands_at_beat_position() -> None:
    from score_trans.services.render.render_service import PublicationRenderService

    xml = """<score-partwise><part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <harmony><root><root-step>C</root-step></root><kind>major</kind></harmony>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>half</type></note>
    <harmony><root><root-step>G</root-step></root><kind>dominant</kind><offset>-2</offset></harmony>
    <note><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><type>half</type></note>
    </measure></part></score-partwise>"""
    # second harmony is after half note (cursor=2) with offset -2 (-1 beat) -> position = 1.0 beat (middle of first half note!)
    score = musicxml_to_scores(xml)[0]
    chords = [b for b in score.measures[0].text_blocks if b.role == "chord"]
    assert [b.text for b in chords] == ["C", "G7"] and chords[1].start == Fraction(1)

    text = score_to_jianpu_text(score)
    svg = (
        PublicationRenderService()
        .build_scores_a4_publication_pages([parse_jianpu_score(text)], title="t")[0]
        .svg
    )
    note_boxes = _boxes_from_svg(svg, "note")
    boxes = _boxes_from_svg(svg, "chord-symbol")
    first_note_cx = note_boxes[0][0] + note_boxes[0][2] / 2
    second_note_cx = note_boxes[1][0] + note_boxes[1][2] / 2
    g_box = max(boxes, key=lambda b: b[0])
    g_cx = g_box[0] + g_box[2] / 2
    assert first_note_cx + 5 < g_cx < second_note_cx - 5


def test_live_preview_handles_chord_cursor_and_broken_block() -> None:
    from score_trans.domain.parse.preview.live_jianpu import select_live_measure

    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1' |\n/C: {C} | {Am7} /"
    cursor = text.index("{Am7}")
    sel = select_live_measure(text, cursor)
    assert len(sel.score.measures) == 1
    assert sel.initial_measure_number == 2
    assert [b.text for b in sel.score.measures[0].text_blocks if b.role == "chord"] == [
        "Am7"
    ]

    broken = "1=C\n4/4\n1 2 3 4 | 5 6 7 1' | h1 h5 |\n/C: {C} | q{Am7 | w{G7} /"
    sel_bar1 = select_live_measure(broken, broken.index("{C}") + 1)
    assert [
        b.text for b in sel_bar1.score.measures[0].text_blocks if b.role == "chord"
    ] == ["C"]
    sel_bar3 = select_live_measure(broken, broken.index("w{G7}") + 2)
    assert [
        b.text for b in sel_bar3.score.measures[0].text_blocks if b.role == "chord"
    ] == ["G7"]
    with pytest.raises(JianpuSyntaxError) as live_exc:
        select_live_measure(broken, broken.index("q{Am7") + 2)
    tok = live_exc.value.token
    assert tok.start_utf16 is not None and tok.end_utf16 is not None
    raw = broken.encode("utf-16-le")[tok.start_utf16 * 2 : tok.end_utf16 * 2]
    assert "Am7" in raw.decode("utf-16-le")


def test_live_preview_separates_chord_and_lyric_measure_indexes() -> None:
    from score_trans.domain.parse.preview.live_jianpu import select_live_measure

    melody = "1=C\n4/4\n1 2 3 4 | 5 6 7 1 | 2 3 4 5 |\n"
    chord = "/C: {C} | {G} | {F} /"
    lyric = "/L: 春 风 细 雨 | 花 朵 明 月 | 山 水 田 园 /"
    for blocks in [(chord, lyric), (lyric, chord)]:
        text = melody + "\n".join(blocks)
        for needle, expected in [
            ("{C}", 1),
            ("{G}", 2),
            ("{F}", 3),
            ("春", 1),
            ("花", 2),
            ("山", 3),
        ]:
            selection = select_live_measure(text, text.index(needle))
            assert selection.initial_measure_number == expected, (blocks[0], needle)


def test_http_convert_and_render_endpoints(tmp_path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from score_trans.api.app import create_app
    from score_trans.exec import composition
    from score_trans.services.files.upload_service import UploadService

    uploads = UploadService()
    uploads.base_dir = tmp_path / "uploads"
    uploads.base_dir.mkdir(parents=True, exist_ok=True)
    uploads._index_path = uploads.base_dir / "index.json"
    uploads._files = {}
    monkeypatch.setattr(composition, "shared_uploads", lambda: uploads)

    app = create_app(auth_disabled=True)
    xml = _xml_with_harmonies().encode("utf-8")
    with TestClient(app) as client:
        up = client.post(
            "/files/upload", files={"file": ("score.musicxml", xml, "application/xml")}
        )
        assert up.status_code == 200, up.text
        fid = up.json()["file_id"]

        conv = client.post(
            "/convert/musicxml-to-jianpu", json={"musicxml_file_id": fid}
        )
        assert conv.status_code == 200, conv.text
        jtext = conv.json()["jianpu_text"]
        assert "/C:" in jtext and "C/G" in jtext

        svg_resp = client.post("/render/jianpu-svg", json={"musicxml_file_id": fid})
        assert svg_resp.status_code == 200, svg_resp.text
        svg_id = svg_resp.json()["svg_file_id"]
        svg_text = client.get(f"/files/{svg_id}").text
        assert "chord-symbol" in svg_text and "Am7" in svg_text

        text_svg_resp = client.post(
            "/render/jianpu-text-svg",
            json={"jianpu_text": jtext, "include_ocr_text": False},
        )
        assert text_svg_resp.status_code == 200, text_svg_resp.text

        xml_resp = client.post(
            "/convert/jianpu-to-musicxml", json={"jianpu_text": jtext}
        )
        assert xml_resp.status_code == 200, xml_resp.text
        out_xml = xml_resp.json()["musicxml_text"]
        assert "<harmony" in out_xml
        assert "<harmony" in ET.tostring(
            ET.fromstring(out_xml).find(".//part/measure/harmony"), encoding="unicode"
        )

        live_resp = client.post(
            "/render/jianpu-live-svg",
            json={"jianpu_text": jtext, "cursor_offset": jtext.index("/C:")},
        )
        assert live_resp.status_code == 200, live_resp.text

        broken = "1=C\n4/4\n1 2 3 4 | 5 6 7 1' | h1 h5 |\n/C: {C} | q{Am7 | w{G7} /"
        prev = client.post(
            "/render/jianpu-text-svg",
            json={"jianpu_text": broken, "include_ocr_text": False},
        )
        assert prev.status_code == 200, prev.text
        prev_svg = client.get(f"/files/{prev.json()['svg_file_id']}").text
        assert (
            'class="chord-symbol"' in prev_svg
            and 'class="syntax-error-mark"' in prev_svg
        )
        assert prev_svg.count('class="chord-symbol"') >= 2

        strict_exp = client.post(
            "/convert/jianpu-to-musicxml", json={"jianpu_text": broken}
        )
        assert strict_exp.status_code >= 400

        live_ok = client.post(
            "/render/jianpu-live-svg",
            json={"jianpu_text": broken, "cursor_offset": broken.index("w{G7}") + 2},
        )
        assert live_ok.status_code == 200 and "G7" in live_ok.json()["svg"]
        live_bad = client.post(
            "/render/jianpu-live-svg",
            json={"jianpu_text": broken, "cursor_offset": broken.index("q{Am7") + 2},
        )
        assert live_bad.status_code >= 400


def test_harmony_kind_text_bass_offset_print_object_function_and_backup() -> None:
    from score_trans.utils.warnings import collect_warnings

    xml = """<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
  <part id="P1"><measure number="1">
    <attributes><divisions>2</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <harmony><root><root-step>F</root-step><root-alter>1</root-alter></root><kind text="min">minor</kind></harmony>
    <harmony print-object="no"><root><root-step>G</root-step></root><kind>major</kind></harmony>
    <harmony><function>V7</function><kind>dominant</kind></harmony>
    <harmony><root><root-step>C</root-step></root><kind text="">major</kind><offset>2</offset></harmony>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>8</duration><voice>1</voice><type>whole</type></note>
    <backup><duration>8</duration></backup>
    <harmony><root><root-step>B</root-step><root-alter>-1</root-alter></root><kind>dominant</kind><bass><bass-step>D</bass-step><bass-alter>-1</bass-alter></bass></harmony>
    <note><pitch><step>E</step><octave>3</octave></pitch><duration>4</duration><voice>2</voice><type>half</type></note>
    <harmony><root><root-step>A</root-step></root><kind>minor-seventh</kind><offset>2</offset></harmony>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><voice>2</voice><type>half</type></note>
  </measure></part>
</score-partwise>"""
    with collect_warnings() as captured:
        scores = musicxml_to_scores(xml)
    assert any(w.key == "warning.harmonyUnsupported" for w in captured)
    score = scores[0]
    got = sorted(
        [(b.text, b.start) for b in score.measures[0].text_blocks if b.role == "chord"],
        key=lambda item: item[1],
    )
    assert got == [
        ("F#min", Fraction(0)),
        ("Bb7/Db", Fraction(0)),
        ("C", Fraction(1)),
        ("Am7", Fraction(3)),
    ], got

    # Export once: multi-voice groups must not duplicate harmonies, and positions round-trip.
    exported = jianpu_to_musicxml(score_to_jianpu_text(score))
    root = ET.fromstring(exported)
    harmonies = root.findall("./part/measure/harmony")
    assert len(harmonies) == 4, [ET.tostring(h).decode() for h in harmonies]
    back = musicxml_to_scores(exported)[0]
    assert sorted(
        (b.text, b.start) for b in back.measures[0].text_blocks if b.role == "chord"
    ) == sorted(got)


def test_bare_slash_chords_fraction_and_lanes_exact_roundtrip() -> None:
    text = (
        "1=C\n4/4\n1 2 3 4 |\nw1 |\n"
        "/L: 春 风 吹 来 | 花 开 草 长 /\n"
        "/C: q0 {C/G} q{Am7} & {G} h{D7} | C/G q0 F#m7/C# & q{G} 1/2${D7}$ /"
    )
    score = parse_jianpu_score(text)
    before = [
        [
            (b.text, b.start, b.direction_lane)
            for b in m.text_blocks
            if b.role == "chord"
        ]
        for m in score.measures
    ]
    assert ("C/G", Fraction(0), 1) not in before[0]  # C/G starts after q0
    assert ("C/G", Fraction(1, 2), 1) in before[0]
    assert ("C/G", Fraction(0), 1) in before[1]  # bare C/G in bar 2
    assert ("F#m7/C#", Fraction(3, 2), 1) in before[1]
    assert ("D7", Fraction(1, 2), 2) in before[1]

    written = score_to_jianpu_text(score)
    after_score = parse_jianpu_score(written)
    after = [
        [
            (b.text, b.start, b.direction_lane)
            for b in m.text_blocks
            if b.role == "chord"
        ]
        for m in after_score.measures
    ]
    assert before == after, (written, before, after)


def test_multi_page_and_part_chords_stay_in_own_sections() -> None:
    doc = (
        '// @page 1 name="a.png"\n'
        '// @part 1 name="旋律"\n1=C\n4/4\n1 2 3 4 |\n/C: w{C} /\n'
        "/L: 春 风 吹 来 /\n"
        '// @part 2 name="伴奏"\n1=C\n4/4\nh1, h5, |\n/C: w{G} /\n'
        '// @page 2 name="b.png"\n'
        '// @part 1 name="旋律"\n1=C\n4/4\n5 6 h5 |\n/C: h{F} h{G} /\n'
        '// @part 2 name="伴奏"\n1=C\n4/4\nw1, |\n/C: w{C} /\n'
    )
    parts = parse_jianpu_parts(doc)
    assert len(parts) == 4
    chord_sets = [
        [b.text for m in p.score.measures for b in m.text_blocks if b.role == "chord"]
        for p in parts
    ]
    assert chord_sets == [["C"], ["G"], ["F", "G"], ["C"]]
    out = scores_to_jianpu_text([p.score for p in parts])
    reparsed = parse_jianpu_parts(out)
    assert [
        [b.text for m in p.score.measures for b in m.text_blocks if b.role == "chord"]
        for p in reparsed
    ] == chord_sets


@pytest.mark.parametrize(
    "bad_block",
    [
        "/C: {C} h{G7}",  # 未闭合
        "/C: 2/0${Am7}$ /",  # 非法分母
        "/C: h{C} | {D} | {G} | {A} /",  # 4 段超出 3 小节旋律
        "/C: q0 q0 q0 q0 q0 q0 q0 q0 q0 {C} /",  # 起点超小节
    ],
)
def test_bad_chord_blocks_recover_preview_and_strict_rejects(bad_block: str) -> None:
    head = "title=测试🎵\n1=C\n4/4\n1 2 3 4 |\n5 6 7 1' |\nh1 h5 |\n"
    full_bad = bad_block
    text = head + full_bad
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_parts(text)

    parts = parse_jianpu_parts(text, recover=True)
    score = parts[0].score
    assert len(score.measures) == 3
    assert all(m.events for m in score.measures)

    diags = validate_jianpu_text(text)
    chord_diags = [d for d in diags if d.description.key.startswith("diagnostic.chord")]
    assert chord_diags, [d.description.key for d in diags]
    slash_pos = len(text[: text.index("/C:")].encode("utf-16-le")) // 2
    assert any(d.end > slash_pos for d in chord_diags)


def test_text_anchors_ignore_trailing_chord_blocks() -> None:
    def slice_u16(text: str, s: int, e: int) -> str:
        raw = text.encode("utf-16-le")
        return raw[s * 2 : e * 2].decode("utf-16-le")

    s = parse_jianpu_score(
        "1=C\n4/4\nh1 h3 | w5 |\n/L: 春 风 | 长 /\n/C: h{C} h{G7} | w{F} /"
    )
    index = 0
    for m in s.measures:
        for e in m.events:
            for p in e.pitches:
                p.source_id = f"src-{index}"
                index += 1
    doc = score_to_jianpu_document(s)
    spans = {
        slice_u16(doc.text, a.start_utf16, a.end_utf16)
        for a in doc.anchors
        if a.source_id.startswith("src-")
    }
    assert spans == {"1", "3", "5"}, spans
    lyric_at = doc.text.index("/L:")
    for a in doc.anchors:
        end_char = len(
            doc.text.encode("utf-16-le")[: a.end_utf16 * 2].decode("utf-16-le")
        )
        assert end_char <= lyric_at


def test_grand_staff_harmony_staff_filter_and_empty_measure_export() -> None:
    xml = """<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1"><measure number="1">
    <attributes><divisions>2</divisions><staves>2</staves><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
    <harmony><root><root-step>C</root-step></root><kind>major</kind></harmony>
    <note><pitch><step>C</step><octave>4</octave></pitch><duration>8</duration><voice>1</voice><staff>1</staff></note>
    <backup><duration>8</duration></backup>
    <harmony><root><root-step>F</root-step></root><kind>major</kind><staff>2</staff></harmony>
    <note><pitch><step>F</step><octave>2</octave></pitch><duration>8</duration><voice>2</voice><staff>2</staff></note>
  </measure></part>
</score-partwise>"""
    scores = musicxml_to_scores(xml)
    assert len(scores) == 2
    top_chords = [
        b.text for m in scores[0].measures for b in m.text_blocks if b.role == "chord"
    ]
    bass_chords = [
        b.text for m in scores[1].measures for b in m.text_blocks if b.role == "chord"
    ]
    assert top_chords == ["C"], (top_chords, bass_chords)
    assert bass_chords == ["F"], (top_chords, bass_chords)

    # Empty-measure (no events) timeline branch writes harmonies in position order without offset.
    from score_trans.models.score import Measure, TextBlock

    empty_measure = Measure(
        source_number="1",
        target_key="C",
        beats_per_measure=4,
        beat_type=4,
        duration=Fraction(4),
        text_blocks=[
            TextBlock(
                text="G",
                role="chord",
                start=Fraction(2),
                direction_lane=1,
                direction_attributes={"root_step": "G", "kind": "major"},
            ),
            TextBlock(
                text="C",
                role="chord",
                start=Fraction(0),
                direction_lane=1,
                direction_attributes={"root_step": "C", "kind": "major"},
            ),
        ],
    )
    from score_trans.domain.write.xml.timeline import _append_measure_timeline
    import xml.etree.ElementTree as ET2

    parent = ET2.Element("measure")
    _append_measure_timeline(
        parent, empty_measure, [], "C", 2, chord_blocks=empty_measure.text_blocks
    )
    tags = [el.tag for el in parent]
    assert "harmony" in tags and "direction" not in tags
    harmony_tags = [el for el in parent if el.tag == "harmony"]
    assert [h.findtext("root/root-step") for h in harmony_tags] == ["C", "G"]
    assert all(h.find("offset") is None for h in harmony_tags)
    cursor = Fraction(0)
    positions = []
    for el in parent:
        if el.tag == "forward":
            cursor += Fraction(int(el.findtext("duration")), 2)
        elif el.tag == "harmony":
            positions.append(cursor)
    assert positions == [Fraction(0), Fraction(2)], positions


def test_reference_style_chord_segments_and_proportions() -> None:
    from dataclasses import replace

    from score_trans.services.render.engraving.chord_style import (
        chord_base_size,
        chord_font_face,
        layout_chord_text,
    )
    from score_trans.services.render.engraving.fonts import font_registry
    from score_trans.services.render.engraving.style import PublicationStyle

    st = PublicationStyle()
    base = chord_base_size(st)

    em = layout_chord_text("Em", st)
    assert len(em.segments) == 1 and em.segments[0].text == "Em"
    assert em.segments[0].dy == 0 and em.segments[0].font == chord_font_face()

    d9 = layout_chord_text("D9", st)
    assert [s.text for s in d9.segments] == ["D", "9"]
    assert d9.segments[0].dy == 0
    assert d9.segments[1].size == pytest.approx(0.75 * base, rel=1e-6)
    assert d9.segments[1].dy == pytest.approx(-0.24 * base, rel=1e-6)

    am7 = layout_chord_text("Am7", st)
    assert [s.text for s in am7.segments] == ["Am", "7"]

    df = layout_chord_text("D/F#", st)
    assert df.segments[0].text == "D/F"
    sharp = df.segments[-1]
    assert sharp.text == "♯" and sharp.glyph == "\ue262" and sharp.font == "music"
    ib = font_registry().ink_bounds(sharp.glyph, sharp.size, 400, font="music")[3]
    assert abs(sharp.dy + ib) < 1e-6  # sharp ink bottom sits on chord baseline

    bb = layout_chord_text("Bbmaj7", st)
    kinds = [(s.text, s.glyph, s.font) for s in bb.segments]
    assert ("♭", "\ue260", "music") in kinds
    assert any(s.text == "maj" and s.dy == 0 for s in bb.segments)
    assert any(s.text == "7" and s.dy < 0 for s in bb.segments)

    scaled = replace(st, note_size=st.note_size * 1.5)
    assert chord_base_size(scaled) == pytest.approx(base * 1.5, rel=1e-6)


def test_reference_style_chords_uniform_baseline_clear_of_dots_slurs_numbers(
    monkeypatch,
) -> None:
    from score_trans.services.render.engraving.chord_style import layout_chord_text
    from score_trans.services.render.engraving.scene import PublicationScene
    from score_trans.services.render.engraving.style import PublicationStyle
    from score_trans.services.render.main import render_scores_a4_pages
    from score_trans.services.render.options import A4LayoutOptions, RenderOptions

    captured = []
    original_add = PublicationScene.add

    def spy_add(self, node):
        captured.append(node)
        return original_add(self, node)

    monkeypatch.setattr(PublicationScene, "add", spy_add)
    text = (
        "1=C\n4/4\ntempo=75\n"
        "5' 1' 7' 2' | h5' (q5' q5') 4' | 5' 3' 2' 1' | w5' |\n"
        "/C: {G} {D/F#} | {Em} {D9} | {Bm} {Am7} | {C/G} /"
    )
    score = parse_jianpu_score(text)
    render_scores_a4_pages(
        [score],
        options=RenderOptions(title="ref style"),
        layout=A4LayoutOptions(measures_per_system=4),
    )

    all_nodes = []

    def walk(node):
        all_nodes.append(node)
        for child in node.children:
            walk(child)

    for node in captured:
        walk(node)

    st = PublicationStyle()
    chords: list[tuple[float, float, float, float]] = []
    baselines = []
    for n in all_nodes:
        if n.attrs.get("class") == "chord-symbol":
            bb = tuple(float(v) for v in str(n.attrs["data-bbox"]).split())
            chords.append(bb)
            label = str(n.attrs["aria-label"])
            baselines.append(bb[1] - layout_chord_text(label, st).top)

    assert len(chords) == 7, chords
    assert max(baselines) - min(baselines) < 0.01, baselines

    # Lane 1 chord-to-chord ink gap stays comfortable and non-overlapping.
    ordered = sorted(chords, key=lambda b: b[0])
    for a, b in zip(ordered, ordered[1:]):
        assert b[0] - (a[0] + a[2]) >= 5.0, (a, b)

    # Chords clear all octave dots and slurs horizontally overlapping them.
    dot_boxes = [
        (
            n.attrs["cx"] - n.attrs["r"],
            n.attrs["cy"] - n.attrs["r"],
            2 * n.attrs["r"],
            2 * n.attrs["r"],
        )
        for n in all_nodes
        if n.attrs.get("class") == "octave-dot"
    ]
    slur_boxes = [
        tuple(float(v) for v in str(n.attrs["data-bbox"]).split())
        for n in all_nodes
        if n.attrs.get("class") == "slur" and "data-bbox" in n.attrs
    ]
    assert dot_boxes and slur_boxes
    for db in dot_boxes + slur_boxes:
        for cb in chords:
            x_overlap = min(cb[0] + cb[2], db[0] + db[2]) - max(cb[0], db[0])
            if x_overlap > 0:
                assert cb[1] + cb[3] <= db[1] + 0.5, (cb, db)

    # Measure numbers keep their normal band and never overlap the chord ink above them.
    num_boxes = [
        tuple(float(v) for v in str(n.attrs["data-bbox"]).split())
        for n in all_nodes
        if n.attrs.get("class") == "measure-no"
    ]
    assert num_boxes
    max_chord_bottom = max(cb[1] + cb[3] for cb in chords)
    assert all(nb[1] >= max_chord_bottom + 1.0 for nb in num_boxes)


def test_special_kind_text_labels_roundtrip_and_transpose() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1" implicit="no">
      <attributes><divisions>12</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <harmony><root><root-step>C</root-step></root><kind text="7(#5 &amp; #9)">dominant</kind></harmony>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>12</duration><type>whole</type></note>
      <harmony><root><root-step>C</root-step></root><kind text="&lt;&gt;&amp;&quot;">none</kind></harmony>
    </measure>
    <measure number="2" implicit="no">
      <harmony><root><root-step>G</root-step></root><kind text="add 9">major</kind><offset>8</offset></harmony>
      <note><pitch><step>G</step><octave>4</octave></pitch><duration>12</duration><type>whole</type></note>
      <harmony><root><root-step>F</root-step><root-alter>1</root-alter></root><kind>major</kind><bass><bass-step>C</bass-step><bass-alter>1</bass-alter></bass><offset>-3</offset></harmony>
    </measure>
  </part>
</score-partwise>
"""
    text = musicxml_to_jianpu(xml)
    expected_c_line = (
        '/C: {C7(#5 & #9)} 3/1${C<>&"}$ | 2/3$0$ 1/12${Gadd 9}$ 13/4${F#/C#}$ /'
    )
    assert expected_c_line in text.splitlines()
    assert [d for d in validate_jianpu_text(text) if d.severity == "error"] == []

    expected_chords = [
        ("C7(#5 & #9)", Fraction(0), 1),
        ('C<>&"', Fraction(1), 1),
        ("Gadd 9", Fraction(2, 3), 1),
        ("F#/C#", Fraction(3, 4), 1),
    ]
    score = parse_jianpu_score(text)
    chords1 = [
        (b.text, b.start, b.direction_lane)
        for m in score.measures
        for b in m.text_blocks
        if b.role == "chord"
    ]
    assert chords1 == expected_chords

    out_xml = jianpu_to_musicxml(text)
    root = ET.fromstring(out_xml)
    assert root.findall(".//direction-type/harmony") == []
    direct = [
        h for m in root.findall("./part/measure") for h in m if h.tag == "harmony"
    ]
    assert len(direct) == 4
    assert all([c.tag for c in h][:2] == ["root", "kind"] for h in direct)

    # 导出 MusicXML 后再次导入简谱，/C: 文本与拍点完全复原
    text2 = musicxml_to_jianpu(out_xml)
    assert expected_c_line in text2.splitlines()
    score2 = parse_jianpu_score(text2)
    chords2 = [
        (b.text, b.start, b.direction_lane)
        for m in score2.measures
        for b in m.text_blocks
        if b.role == "chord"
    ]
    assert chords2 == expected_chords

    # 手写花括号内的 | 与 & 不作为分段或分 lane 符
    hand = "1=C\n4/4\nh1 3 | h2 h5 |\n/C: h{A|B} h{C7(#5 & #9)} /"
    hs = parse_jianpu_score(hand)
    hblocks = [
        (b.text, b.start, b.direction_lane)
        for m in hs.measures
        for b in m.text_blocks
        if b.role == "chord"
    ]
    assert hblocks == [("A|B", Fraction(0), 1), ("C7(#5 & #9)", Fraction(2), 1)]

    moved = transpose_chord_labels(
        '/C: {C7(#5 & #9)} | h{C/G} | q{C<>&"} | w{Gadd 9} /', 2, "D"
    )
    assert moved == '/C: {D7(#5 & #9)} | h{D/A} | q{D<>&"} | w{Aadd 9} /'
    moved_b = transpose_chord_labels('/C: h{C<>&"} h{C/G} /', -1, "B")
    assert moved_b == '/C: h{B<>&"} h{B/F#} /'

    four_bars = "1=C\n4/4\nw1 | w1 | w1 | w1 |\n" + moved
    ps = parse_jianpu_score(four_bars)
    mblocks = [
        (b.text, b.start)
        for m in ps.measures
        for b in m.text_blocks
        if b.role == "chord"
    ]
    assert mblocks == [
        ("D7(#5 & #9)", Fraction(0)),
        ("D/A", Fraction(0)),
        ('D<>&"', Fraction(0)),
        ("Aadd 9", Fraction(0)),
    ]


def test_degree_suffix_merge_dedup_and_musicxml_roundtrip() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <harmony><root><root-step>C</root-step></root><kind>major</kind><degree><degree-value>5</degree-value><degree-type>subtract</degree-type></degree></harmony>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
      <harmony><root><root-step>C</root-step></root><kind text="add2">major</kind><degree><degree-value>2</degree-value><degree-type>add</degree-type></degree></harmony>
      <note><pitch><step>D</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
      <harmony><root><root-step>F</root-step></root><kind text="">major</kind><bass><bass-step>A</bass-step></bass><degree><degree-value>9</degree-value><degree-type>add</degree-type></degree></harmony>
      <note><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
      <harmony><root><root-step>E</root-step><root-alter>-1</root-alter></root><kind text="sus">suspended-fourth</kind><degree><degree-value>7</degree-value><degree-type>add</degree-type></degree><degree><degree-value>9</degree-value><degree-type>add</degree-type></degree></harmony>
      <note><pitch><step>F</step><octave>4</octave></pitch><duration>4</duration><type>quarter</type></note>
    </measure>
  </part>
</score-partwise>
"""
    text = musicxml_to_jianpu(xml)
    expected = "/C: {Comit5} {Cadd2} {Fadd9/A} {Ebsus(add7,add9)} /"
    assert expected in text.splitlines()
    assert [d for d in validate_jianpu_text(text) if d.severity == "error"] == []
    out_xml = jianpu_to_musicxml(text)
    root = ET.fromstring(out_xml)
    hs = [h for m in root.findall("./part/measure") for h in m if h.tag == "harmony"]
    assert len(hs) == 4 and root.findall(".//harmony") == hs
    assert expected in musicxml_to_jianpu(out_xml).splitlines()


def test_vertical_stacked_harmony_groups_and_frame_companion_dedup() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <harmony arrangement="vertical"><root><root-step>B</root-step><root-alter>-1</root-alter></root><kind text="6">major-sixth</kind><root><root-step>G</root-step></root><kind text="m">minor</kind></harmony>
      <harmony print-frame="yes"><root><root-step>B</root-step><root-alter>-1</root-alter></root><kind text="6">major-sixth</kind><frame><frame-strings>6</frame-strings></frame></harmony>
      <note><pitch><step>G</step><octave>4</octave></pitch><duration>16</duration><type>whole</type></note>
      <harmony><root><root-step>C</root-step></root><kind>major</kind><offset>-8</offset></harmony>
    </measure>
  </part>
</score-partwise>
"""
    text = musicxml_to_jianpu(xml)
    c_line = next(line for line in text.splitlines() if line.startswith("/C:"))
    score = parse_jianpu_score(text)
    blocks = [
        (b.text, b.start, b.direction_lane)
        for m in score.measures
        for b in m.text_blocks
        if b.role == "chord"
    ]
    assert blocks == [
        ("Bb6", Fraction(0), 1),
        ("C", Fraction(2), 1),
        ("Gm", Fraction(0), 2),
    ]
    assert c_line == "/C: h{Bb6} h{C} & w{Gm} /"  # 框图伴随的重复 Bb6 已去重
    out_xml = jianpu_to_musicxml(text)
    root = ET.fromstring(out_xml)
    hs = [h for m in root.findall("./part/measure") for h in m if h.tag == "harmony"]
    assert len(hs) == 3 and root.findall(".//harmony") == hs
    text2 = musicxml_to_jianpu(out_xml)
    score2 = parse_jianpu_score(text2)
    blocks2 = [
        (b.text, b.start, b.direction_lane)
        for m in score2.measures
        for b in m.text_blocks
        if b.role == "chord"
    ]
    assert blocks2 == blocks


def test_measure_number_and_tempo_positions_ignore_chords(monkeypatch) -> None:
    from score_trans.services.render.engraving.scene import PublicationScene
    from score_trans.services.render.main import render_scores_a4_pages
    from score_trans.services.render.options import A4LayoutOptions, RenderOptions

    captured = []
    original_add = PublicationScene.add

    def spy_add(self, node):
        captured.append(node)
        return original_add(self, node)

    monkeypatch.setattr(PublicationScene, "add", spy_add)

    def snapshot(extra: str):
        captured.clear()
        body = (
            "tempo=120\n1=C\n4/4\n5' 1' 7' 2' | h5' h5' |\n"
            "tempo=80\n5' 3' 2' 1' | w5' |\n" + extra
        )
        score = parse_jianpu_score(body)
        render_scores_a4_pages(
            [score],
            options=RenderOptions(title="pos check"),
            layout=A4LayoutOptions(measures_per_system=4),
        )
        all_nodes = []

        def walk(node):
            all_nodes.append(node)
            for child in node.children:
                walk(child)

        for node in captured:
            walk(node)
        note_baselines = [
            float(n.attrs["y"])
            for n in all_nodes
            if n.attrs.get("class") == "note" and n.attrs.get("y") is not None
        ]
        note_base = note_baselines[0]

        def rel_pos(cls: str):
            return [
                round(float(n.attrs["y"]) - note_base, 4)
                for n in all_nodes
                if n.attrs.get("class") == cls and n.attrs.get("y") is not None
            ]

        def boxes(cls: str):
            return [
                tuple(float(v) for v in str(n.attrs["data-bbox"]).split())
                for n in all_nodes
                if n.attrs.get("class") == cls and "data-bbox" in n.attrs
            ]

        return (
            rel_pos("measure-no"),
            rel_pos("tempo-mark"),
            boxes("chord-symbol"),
            boxes("measure-no"),
            boxes("tempo-mark"),
        )

    num0, tempo0, _c0, _nb0, _tb0 = snapshot("")
    num1, tempo1, cboxes, nboxes, tboxes = snapshot(
        "/C: {G} {D/F#} | {Em} {D9} | {Bm} {Am7} | {C/G} /\n"
    )
    assert num0 and tempo0 and cboxes
    # 小节号和速度提示相对旋律基线的位置与无和弦时完全相同，不随和弦上移
    assert num1 == num0, (num0, num1)
    assert tempo1 == tempo0, (tempo0, tempo1)

    # 上方和弦与下方原位的小节号/速度在垂直方向留有净空间隙
    chord_bottom = max(b[1] + b[3] for b in cboxes)
    assert all(nb[1] > chord_bottom + 1.0 for nb in nboxes)
    assert all(tb[1] > chord_bottom + 1.0 for tb in tboxes)
