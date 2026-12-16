from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

import pytest
from score_trans.exec.render.actions import RenderActions
from score_trans.models.score import (
    JianpuScore,
)
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService
from score_trans.services.render.batch import BatchPublication

# ---------------------------------------------------------------------------
# Title resolution: jianpu text title= directive should win over default
# ---------------------------------------------------------------------------


def test_effective_title_resolution_order() -> None:
    from score_trans.services.render.score_input import _effective_title

    score = JianpuScore(title="My Song")

    # An explicit request title wins over everything else.
    assert _effective_title("Custom", [score]) == "Custom"

    # Without a request title the score title is used.
    assert _effective_title(None, [score]) == "My Song"

    # Neither present — there is no title, not a fallback string.
    assert _effective_title(None, [JianpuScore()]) is None
    assert _effective_title(None, []) is None


def test_score_carries_no_builtin_title() -> None:
    """The absence of a title must be representable, not simulated by a
    default string that later needs sentinel comparisons to undo."""
    from score_trans.domain.parse.notation_types import JianpuOptions
    from score_trans.services.render.options import RenderOptions

    assert JianpuScore().title is None
    assert JianpuOptions().title is None
    assert RenderOptions().title is None


def test_batch_render_returns_measure_boxes_with_page_local_source_ranges(
    tmp_path: Path,
) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    pages = [
        BatchRenderPageRequest(
            jianpu_text="1=C\n4/4\n1 2 3 4 | 5 6 7 1 |",
            source_page_index=0,
        ),
        BatchRenderPageRequest(
            jianpu_text="1=C\n4/4\n1' 2' 3' 4' | 5 6 7 1 |",
            source_page_index=1,
        ),
    ]
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(pages=pages, measure_number_mode="all")
    )

    boxes = [box for page in response.pages for box in page.measure_boxes]
    assert len(boxes) == 4
    for page in response.pages:
        path = uploads.get_path(page.svg_file_id)
        assert path is not None
        rendered = ET.parse(path).getroot()
        assert [
            node.attrib["data-measure-key"]
            for node in rendered.iter()
            if "data-measure-key" in node.attrib
        ] == [f"{box.part_index}:{box.index}" for box in page.measure_boxes]
    assert [box.source_page_index for box in boxes] == [0, 0, 1, 1]
    assert [box.measure_number for box in boxes] == [1, 2, 3, 4]
    expected = ["1 2 3 4 |", "5 6 7 1 |", "1' 2' 3' 4' |", "5 6 7 1 |"]
    for box, raw_expected in zip(boxes, expected, strict=True):
        assert box.source_start is not None and box.source_end is not None
        source = pages[box.source_page_index].jianpu_text or ""
        assert source[box.source_start : box.source_end] == raw_expected
        assert box.width > 0 and box.height > 0


def test_measure_preview_renders_only_the_draft_and_reports_syntax_errors(tmp_path):
    from score_trans.models.render.schemas import BatchMeasurePreviewRequest

    actions = RenderActions(
        uploads=UploadService(ToolConfig(work_dir=tmp_path / "measure-preview"))
    )
    local = actions.render_batch_measure_preview(
        BatchMeasurePreviewRequest(draft="1 3 3 4 |")
    )
    assert local.error is None
    assert local.svg is not None
    assert 'data-note-token="3"' in local.svg
    assert 'data-note-token="2"' not in local.svg
    extended = actions.render_batch_measure_preview(
        BatchMeasurePreviewRequest(draft="3/4\n1 2 3 | 4 5 6 |", beats=4)
    )
    assert extended.svg and 'data-measure-key="0:1"' in extended.svg
    invalid = actions.render_batch_measure_preview(
        BatchMeasurePreviewRequest(draft="1 ^bogus 3 |")
    )
    assert invalid.error and invalid.svg is None
    for marker in ("// @page 1", '// @part 1 name="Voice"'):
        with_marker = actions.render_batch_measure_preview(
            BatchMeasurePreviewRequest(draft=marker + chr(10) + "1 2 3 4 |")
        )
        assert with_marker.error and with_marker.svg is None


def test_measure_edit_index_reads_embedded_geometry_without_batch_source(tmp_path):
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
        MeasureEditIndexRequest,
    )

    actions = RenderActions(
        uploads=UploadService(ToolConfig(work_dir=tmp_path / "measure-index"))
    )
    text = "1=C\n4/4\n1 2 3 4 | 5 6 7 1 |"
    result = actions.render_batch_a4(
        BatchRenderRequest(
            pages=[BatchRenderPageRequest(jianpu_text=text, source_page_index=2)]
        )
    )
    index = actions.measure_edit_index(
        MeasureEditIndexRequest(svg_file_id=result.pages[0].svg_file_id)
    )
    assert len(index.boxes) == 2
    first = index.boxes[0]
    assert first.source_page_index == 2 and first.width > 0 and first.height > 0
    assert first.source_start is not None and first.source_end is not None
    assert "1 2 3 4" in text[first.source_start : first.source_end]


def test_embedded_index_keeps_source_page_offsets(
    tmp_path,
):
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
        MeasureEditIndexRequest,
    )

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "measure-index"))
    actions = RenderActions(uploads=uploads)
    text = """// @part 1 name="Voice"
1=C
4/4
1 2 3 4 |
// @part 2 name="Bass"
1=C
4/4
1 1 1 1 |"""
    request = BatchRenderRequest(pages=[BatchRenderPageRequest(jianpu_text=text)])
    rendered = actions.render_batch_a4(request)
    svg_path = uploads.get_path(rendered.pages[0].svg_file_id)
    assert svg_path is not None
    boxes = actions.measure_edit_index(
        MeasureEditIndexRequest(svg_file_id=rendered.pages[0].svg_file_id)
    ).boxes
    bass = next(box for box in boxes if box.part_index == 1)
    assert "1 1 1 1" in text[bass.source_start : bass.source_end]


class _RecordingPublication(BatchPublication):
    def __init__(self, uploads: UploadService) -> None:
        actions = RenderActions(uploads=uploads)
        super().__init__(uploads, actions.musicxml_renderer, actions.text_renderer)
        self.page_scores: list[list[JianpuScore]] = []

    def _build_batch_page_scores(self, req, page, **kwargs):
        scores = super()._build_batch_page_scores(req, page, **kwargs)
        self.page_scores.append(scores)
        return scores


def test_batch_render_inherits_page_state_when_header_is_omitted(
    tmp_path: Path,
) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    pages = [
        BatchRenderPageRequest(
            jianpu_text="tempo=75\n1=G\n6/8\n1 2 3 |",
            source_page_index=0,
        ),
        BatchRenderPageRequest(
            jianpu_text="1 2 3 |\ntempo=90\n4/4\n1=C\n",
            source_page_index=1,
        ),
        BatchRenderPageRequest(jianpu_text="1 2 3 4 |", source_page_index=2),
    ]
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    actions = _RecordingPublication(uploads)
    response = actions.render(
        BatchRenderRequest(pages=pages, measure_number_mode="all")
    )

    assert len(actions.page_scores) == 3
    first = actions.page_scores[0][0]
    second = actions.page_scores[1][0]
    third = actions.page_scores[2][0]
    assert (first.beats, first.beat_type, first.measures[0].tempo) == (6, 8, 75)
    # 第二页省略页眉时必须沿用上一页的 6/8 和 75 BPM，不能重新按 4/4/120 解析。
    assert (second.beats, second.beat_type) == (6, 8)
    assert (
        second.measures[0].beats_per_measure,
        second.measures[0].beat_type,
        second.measures[0].tempo,
    ) == (6, 8, 75)
    # 第 2 页末尾的声明作用于第 3 页，而不是被第 2 页最后的 Measure 覆盖。
    assert (third.target_key, third.beats, third.beat_type) == ("C", 4, 4)
    assert third.measures[0].tempo == 90
    assert response.pages


def test_batch_render_inherits_state_into_multipart_musicxml_pages(
    tmp_path: Path,
) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    def page_xml(initial: bool) -> str:
        parts = []
        for part_id, step in [("P1", "G"), ("P2", "E")]:
            attributes = ""
            direction = ""
            if initial:
                attributes = (
                    "<attributes><divisions>2</divisions>"
                    "<key><fifths>1</fifths></key>"
                    "<time><beats>6</beats><beat-type>8</beat-type></time>"
                    "</attributes>"
                )
                if part_id == "P1":
                    direction = '<direction><sound tempo="75"/></direction>'
            parts.append(
                f'<part id="{part_id}"><measure number="1">{attributes}{direction}'
                f"<note><pitch><step>{step}</step><octave>4</octave></pitch>"
                "<duration>6</duration><type>half</type><dot/></note>"
                "</measure></part>"
            )
        return (
            '<score-partwise version="4.0"><part-list>'
            '<score-part id="P1"><part-name>A</part-name></score-part>'
            '<score-part id="P2"><part-name>B</part-name></score-part>'
            "</part-list>" + "".join(parts) + "</score-partwise>"
        )

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    paths = []
    for name, initial in [("first.xml", True), ("second.xml", False)]:
        path = tmp_path / name
        path.write_text(page_xml(initial), encoding="utf-8")
        paths.append(path)
    file_ids = [uploads.register(path) for path in paths]
    actions = _RecordingPublication(uploads)

    response = actions.render(
        BatchRenderRequest(
            target_key="auto",
            pages=[
                BatchRenderPageRequest(
                    musicxml_file_id=file_id,
                    source_page_index=index,
                )
                for index, file_id in enumerate(file_ids)
            ],
        )
    )

    assert response.pages
    assert len(actions.page_scores) == 2
    for page_scores in actions.page_scores:
        assert [
            (
                score.target_key,
                score.beats,
                score.beat_type,
                score.measures[0].tempo,
            )
            for score in page_scores
        ] == [("G", 6, 8, 75), ("G", 6, 8, 75)]
    # The second page omits attributes entirely; divisions=2 must also survive.
    assert actions.page_scores[1][0].measures[0].events[0].duration == Fraction(3)


def test_batch_render_uses_jianpu_text_title_when_request_omits_one(
    tmp_path: Path,
) -> None:
    """When jianpu text has title=My Song and the request omits a title, the SVG
    renders 'My Song'. An explicit request title takes priority instead."""
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    actions = RenderActions(uploads=uploads)
    req = BatchRenderRequest(
        pages=[
            BatchRenderPageRequest(
                jianpu_text="title=My Song\n1=C\n4/4\n1 2 3 4 |",
            )
        ],
        jianpu_content_scale_percent=75,
        jianpu_system_gap_percent=88,
        jianpu_short_note_gap_percent=85,
    )
    response = actions.render_batch_a4(req)

    svg_path = uploads.get_path(response.svg_file_id)
    assert svg_path is not None
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    assert (
        root.attrib["data-layout-key"]
        == "s75:88:85:100:1:a:8:5:10:10:3:2:100:100:100:100:75:80:90:90"
    )
    assert (
        response.pages[0].layout_key
        == "s75:88:85:100:1:a:8:5:10:10:3:2:100:100:100:100:75:80:90:90"
    )
    text_content = " ".join(node.text or "" for node in root.iter() if node.text)
    assert "My Song" in text_content

    req.title = "Custom"
    response = actions.render_batch_a4(req)
    svg_path = uploads.get_path(response.svg_file_id)
    assert svg_path is not None
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    text_content = " ".join(node.text or "" for node in root.iter() if node.text)
    assert "Custom" in text_content
    assert "My Song" not in text_content


@pytest.mark.parametrize(
    ("text_title", "page_title", "ocr_title", "expected"),
    [
        ("海阔天空", "简谱", None, "海阔天空"),
        (None, "海阔天空", "海阔天空", "海阔天空"),
        (None, "简谱", None, "简谱"),
    ],
)
def test_batch_title_is_native_and_does_not_duplicate_ocr_overlay(
    tmp_path: Path,
    text_title: str | None,
    page_title: str,
    ocr_title: str | None,
    expected: str,
) -> None:
    from score_trans.models.provenance.schemas import (
        SourceTextAttachment,
        TextPlacementAnchor,
    )
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    attachments = [
        SourceTextAttachment(
            id="composer",
            text="作曲者",
            role="other",
            anchor=TextPlacementAnchor(kind="score_start"),
        ),
        SourceTextAttachment(
            id="native-tempo",
            text="♩=84",
            role="expression",
            anchor=TextPlacementAnchor(kind="score_start"),
        ),
        SourceTextAttachment(
            id="different-tempo",
            text="♩=92",
            role="expression",
            anchor=TextPlacementAnchor(kind="score_start"),
        ),
    ]
    if ocr_title:
        attachments.append(
            SourceTextAttachment(
                id="title",
                text=ocr_title,
                role="title",
                anchor=TextPlacementAnchor(kind="score_start"),
            )
        )
    page = BatchRenderPageRequest(
        jianpu_text=(f"title={text_title}\n" if text_title else "")
        + "tempo=84\n1=G\n4/4\n1 2 3 4 |",
        title=page_title,
        text_attachments=attachments,
    )
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    response = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(pages=[page], source_pages=[page.model_copy(deep=True)])
    )
    path = uploads.get_path(response.svg_file_id)
    assert path is not None
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    title = next(node for node in root.iter() if node.get("class") == "score-title")
    assert title.get("aria-label") == expected
    assert len([node for node in title if node.tag.endswith("path")]) == len(expected)
    assert [
        node.get("aria-label")
        for node in root.iter()
        if node.get("class") == "score-meta"
    ] == ["1=G    4/4    ♩=84"]
    assert [block.text for block in response.pages[0].text_blocks] == ["作曲者", "♩=92"]
    # Placement deduplication must not remove source OCR metadata from the request.
    assert page.text_attachments == attachments


def test_partial_rerender_reuses_files_but_preserves_all_measure_boxes(
    tmp_path, monkeypatch
):
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )
    from score_trans.services.render import publication_pages

    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    actions = RenderActions(uploads)
    flattened = []
    flatten = publication_pages._flatten_measures

    def trace(parts):
        flattened.append(len(parts))
        return flatten(parts)

    monkeypatch.setattr(publication_pages, "_flatten_measures", trace)

    def render(last):
        text = "1=C\n4/4\n" + "1 2 3 4 | " * 99 + f"1 2 3 {last} |"
        return actions.render_batch_a4(
            BatchRenderRequest(
                pages=[BatchRenderPageRequest(jianpu_text=text)],
                jianpu_measures_per_system=4,
            )
        ).pages

    initial = render(4)
    assert len(initial) > 1
    assert flattened == [1]
    repeated = render(4)
    changed = render(5)
    assert flattened == [1, 1, 1]
    assert changed[-1].svg_file_id != initial[-1].svg_file_id
    assert changed[0].svg_file_id == initial[0].svg_file_id
    for before, cached, after in zip(initial, repeated, changed, strict=True):
        assert before.svg_file_id == cached.svg_file_id
        assert before.render_map_file_id == cached.render_map_file_id
        assert before.measure_boxes == cached.measure_boxes == after.measure_boxes
        assert uploads.get_path(after.svg_file_id).is_file()
        assert uploads.get_path(after.render_map_file_id).is_file()


def test_render_notation_preserves_pitch_and_fills_voice_gaps(tmp_path: Path) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    actions = RenderActions(uploads=uploads)
    text = "1=D\n4/4\n1 2 3 7 & 5 6 |"
    page = BatchRenderPageRequest(jianpu_text=text)
    for mode, key, zeros in [
        ("auto", "auto", 0),
        ("preserve", "C", 2),
        ("auto", "C", 0),
        ("flatten", "C", 0),
    ]:
        request = BatchRenderRequest(pages=[page], target_key=key, polyphony_mode=mode)
        result = actions.render_batch_a4(request)
        path = uploads.get_path(result.svg_file_id)
        assert path is not None
        root = ET.parse(path).getroot()
        tokens = [
            n.get("data-note-token") for n in root.iter() if n.get("data-note-token")
        ]
        assert tokens.count("0") == zeros
        assert tokens[0] == (
            "[2+6]" if mode == "flatten" else "1" if key == "auto" else "2"
        )
        assert len(result.pages[0].measure_boxes) == (2 if mode == "preserve" else 1)
        if mode == "preserve":
            slices = [
                text[b.source_start : b.source_end].strip()
                for b in result.pages[0].measure_boxes
            ]
            assert slices == ["1 2 3 7 & 5 6 |"] * 2
        assert page.jianpu_text == text


def test_render_key_tracks_changes_without_changing_written_pitch() -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_score
    from score_trans.domain.notation.pitch_spelling import jianpu_pitch_to_written
    from score_trans.domain.notation.render_notation import display_score

    original = parse_jianpu_score("1=D\n4/4\n1 2 [3+5] 7 | 1=F 1 2 3 4 |")
    rendered = display_score(original, "C", "auto")

    def notes(score: JianpuScore) -> list[tuple[str, Fraction, int]]:
        return [
            jianpu_pitch_to_written(p.degree, p.accidental, p.octave, m.target_key)
            for m in score.measures
            for e in m.events
            for p in e.pitches
        ]

    assert [m.target_key for m in original.measures] == ["D", "F"]
    assert [m.target_key for m in rendered.measures] == ["C", "C"]
    assert notes(original) == notes(rendered)
    assert rendered.measures[0].events[-1].pitches[0].octave == 1


def test_preserve_fills_voice_missing_on_following_page(tmp_path: Path) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderPageRequest,
        BatchRenderRequest,
    )

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    req = BatchRenderRequest(
        pages=[
            BatchRenderPageRequest(jianpu_text=t)
            for t in ("4/4 1 2 3 4 & 5 6 |", "1 2 |")
        ],
        polyphony_mode="preserve",
    )
    result = RenderActions(uploads=uploads).render_batch_a4(req)
    assert [
        box.source_page_index for page in result.pages for box in page.measure_boxes
    ].count(1) == 2
    path = uploads.get_path(result.svg_file_id)
    assert path is not None
    assert path.read_text(encoding="utf-8").count('data-note-token="0"') == 8


def test_applied_measure_uses_page_notation_while_draft_stays_literal() -> None:
    from score_trans.models.render.schemas import BatchMeasurePreviewRequest
    from score_trans.services.render.main import render_measure_edit_draft

    draft = BatchMeasurePreviewRequest(draft="1 2 |", key="D")
    applied = draft.model_copy(
        update={"applied_key": "C", "applied_voices": "preserve"}
    )

    def tokens(req: BatchMeasurePreviewRequest) -> list[str]:
        result = render_measure_edit_draft(req)
        assert result.svg
        return [
            n.attrib["data-note-token"]
            for n in ET.fromstring(result.svg).iter()
            if "data-note-token" in n.attrib
        ]

    assert tokens(draft) == ["1", "2"]
    assert tokens(applied) == ["2", "3", "0", "0"]


def test_preserved_whole_rest_keeps_six_eighths(tmp_path: Path) -> None:
    from score_trans.models.render.schemas import BatchRenderRequest

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    request = BatchRenderRequest(
        pages=[{"jianpu_text": "6/8\nw0 | w0 |*2"}], polyphony_mode="preserve"
    )
    result = RenderActions(uploads=uploads).render_batch_a4(request)
    path = uploads.get_path(result.svg_file_id)
    assert path is not None
    root = ET.parse(path).getroot()
    assert sum(n.get("aria-label") == "0" for n in root.iter()) == 6
    assert [
        n.get("aria-label") for n in root.iter() if n.get("class") == "multi-rest-count"
    ] == ["2"]


@pytest.mark.parametrize("body", [r"w1 & \p 5 6 7 1 |", r"w1 & 0 \p 5 6 7 |"])
def test_flatten_keeps_independent_durations_and_dynamics(body: str) -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
    from score_trans.domain.notation.render_notation import display_voices
    from score_trans.services.render.main import render_scores_a4_publication_pages

    source = parse_jianpu_scores("4/4\n" + body)
    parts = display_voices(source, "flatten")
    events = parts[0].measures[0].events
    assert events[0].duration == source[0].measures[0].events[0].duration == 4
    page = render_scores_a4_publication_pages(parts)[0]
    assert page.svg.count('class="dynamic"') == 1
    assert page.svg.count('class="extension-line"') == 3


def test_flatten_synchronous_chord_keeps_secondary_mark() -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
    from score_trans.domain.notation.render_notation import display_voices

    parts = parse_jianpu_scores("4/4\n" + r"1 2 3 4 & \p 5 6 7 1 |")
    for event, name in zip(parts[0].measures[0].events[::4], ["top", "bottom"]):
        event.source_ids = [name]
        event.source_roles = {"note": [name]}
    merged = display_voices(parts, "flatten")[0].measures[0]
    assert merged.events[0].source_roles["note"] == ["top", "bottom"]
    assert len(merged.events) == 4
    assert [p.degree for p in merged.events[0].pitches] == [1, 5]
    assert merged.events[0].dynamic == "p"
    assert len(parts[0].measures[0].events) == 8


def test_missing_voice_in_six_eighths_matches_written_rest(tmp_path: Path) -> None:
    from score_trans.models.render.schemas import BatchRenderRequest

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    request = BatchRenderRequest(
        pages=[{"jianpu_text": "6/8\nq1 q2 q3 q4 q5 q6 & w0 | w0 |"}],
        polyphony_mode="preserve",
    )
    result = RenderActions(uploads=uploads).render_batch_a4(request)
    path = uploads.get_path(result.svg_file_id)
    assert path is not None
    root = ET.parse(path).getroot()
    assert sum(n.get("aria-label") == "0" for n in root.iter()) == 18
    assert not any(n.get("class") == "rhythm-dot" for n in root.iter())


def test_confirmed_measure_inherits_saved_notation(tmp_path: Path) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderRequest,
        BatchMeasurePreviewRequest,
        MeasureEditIndexRequest,
    )
    from score_trans.services.render.main import render_measure_edit_draft

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    actions = RenderActions(uploads=uploads)
    draft = "1 2 3 4 |"
    result = actions.render_batch_a4(
        BatchRenderRequest(
            pages=[{"jianpu_text": "1=D\n4/4\n" + draft}],
            target_key="C",
            accidental_mode="flat",
            polyphony_mode="preserve",
        )
    )
    (box,) = actions.measure_edit_index(
        MeasureEditIndexRequest(svg_file_id=result.svg_file_id)
    ).boxes
    assert box.display_voices == "preserve"
    assert box.display_accidentals == "flat"
    applied = render_measure_edit_draft(
        BatchMeasurePreviewRequest(
            draft=draft,
            key=box.key,
            applied_key=box.display_key,
            applied_voices=box.display_voices,
            applied_accidentals=box.display_accidentals,
        )
    )
    assert applied.svg
    path = uploads.get_path(result.svg_file_id)
    assert path is not None
    for root in [ET.parse(path).getroot(), ET.fromstring(applied.svg)]:
        assert [
            n.get("aria-label") for n in root.iter() if n.get("class") == "note"
        ] == ["2", "3", "5", "5"]


@pytest.mark.parametrize(("key", "expected"), [("C", "2345"), ("auto", "1234")])
def test_measure_edit_keeps_selected_key_when_original_matches(
    tmp_path: Path, key: str, expected: str
) -> None:
    from score_trans.models.render.schemas import (
        BatchMeasurePreviewRequest,
        BatchRenderRequest,
        MeasureEditIndexRequest,
    )
    from score_trans.services.render.main import render_measure_edit_draft

    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    actions = RenderActions(uploads=uploads)

    def render(body: str) -> str:
        req = BatchRenderRequest(
            pages=[{"jianpu_text": "1=C\n4/4\n" + body}], target_key=key
        )
        return actions.render_batch_a4(req).svg_file_id

    original = render("1 2 3 4 |")
    (box,) = actions.measure_edit_index(
        MeasureEditIndexRequest(svg_file_id=original)
    ).boxes
    assert box.display_key == key
    draft = "1=D 1 2 3 4 |"
    applied = render_measure_edit_draft(
        BatchMeasurePreviewRequest(
            draft=draft, key=box.key, applied_key=box.display_key
        )
    )
    assert applied.svg
    full = uploads.get_path(render(draft))
    assert full is not None
    for root in (ET.fromstring(applied.svg), ET.parse(full).getroot()):
        assert [
            n.get("aria-label") for n in root.iter() if n.get("class") == "note"
        ] == list(expected)


def test_preserved_rows_share_full_measure_even_when_silent(tmp_path: Path) -> None:
    from score_trans.models.render.schemas import (
        BatchRenderRequest,
        MeasureEditIndexRequest,
    )

    text = "4/4\n1 2 & 5 6 | 3 4 |"
    actions = RenderActions(
        uploads=UploadService(ToolConfig(work_dir=tmp_path / "work"))
    )
    result = actions.render_batch_a4(
        BatchRenderRequest(pages=[{"jianpu_text": text}], polyphony_mode="preserve")
    )
    boxes = actions.measure_edit_index(
        MeasureEditIndexRequest(svg_file_id=result.svg_file_id)
    ).boxes
    assert [
        (b.index, b.part_index, text[b.source_start : b.source_end].strip())
        for b in boxes
    ] == [
        (0, 0, "1 2 & 5 6 |"),
        (0, 1, "1 2 & 5 6 |"),
        (1, 0, "3 4 |"),
        (1, 1, "3 4 |"),
    ]


def test_preview_validates_whole_measure_and_keeps_page_rows() -> None:
    from score_trans.models.render.schemas import BatchMeasurePreviewRequest
    from score_trans.services.render.main import render_measure_edit_draft

    req = BatchMeasurePreviewRequest(
        draft="1 2 |", applied_voices="preserve", voice_rows=2
    )
    for draft in ("1 2 | & 5 6 |", " & 5 6 |", "1 2 & |"):
        assert render_measure_edit_draft(req.model_copy(update={"draft": draft})).error
    for draft, zeros, rows in [
        ("1 2 |", 6, 2),
        ("1 2 & 3 4 |", 4, 2),
        ("1 2 & 3 4 & 5 6 |", 6, 3),
    ]:
        result = render_measure_edit_draft(req.model_copy(update={"draft": draft}))
        assert result.svg and result.svg.count('aria-label="0"') == zeros
        assert result.voice_rows == rows


def test_flatten_does_not_shift_an_independent_octave_voice() -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
    from score_trans.domain.notation.render_notation import display_voices
    from score_trans.services.render.engraving.visual_events import _visual_events

    scores = parse_jianpu_scores(r"\8+ 1 2 3 4 \8! & 5 6 7 1 |")
    bar = display_voices(scores, "flatten")[0].measures[0]
    assert [p.octave for e in _visual_events(bar) for p in e.pitches] == [0] * 8


def test_preserve_keeps_only_the_correct_rows_ranges_across_source_pages(
    tmp_path: Path,
) -> None:
    from score_trans.models.render.schemas import BatchRenderRequest

    pages = [
        {
            "jianpu_text": '// @part 1 name="Piano" group=1\n'
            + r"1 2 3 4 & \< (5 6 7 1 |"
        },
        {"jianpu_text": '// @part 1 name="Piano"\n' + r"1 2 3 4 & 1 2 3 4) \! |"},
    ]
    uploads = UploadService(ToolConfig(work_dir=tmp_path / "work"))
    result = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(pages=pages, polyphony_mode="preserve", strict_syntax=True)
    )
    path = uploads.get_path(result.svg_file_id)
    assert path is not None
    svg = path.read_text(encoding="utf-8")
    assert svg.count('class="dynamic-wedge"') == 2
    assert svg.count('class="slur"') == 1
    assert 'class="system-brace"' in svg
