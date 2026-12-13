import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.exec.pipeline.actions import PipelineActions
from score_trans.exec.pipeline.recognition import (
    FullPipelineAction,
    PipelineRun,
    ScorePipelineOutputs,
)
from score_trans.models.common.errors import RenderError
from score_trans.models.common.messages import msg, technical
from score_trans.models.pipeline.schemas import PipelineOptions, PipelineResponse
from score_trans.models.provenance.schemas import SourceMap, TextAnchor
from score_trans.models.score import OCRTextBlock
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService
from score_trans.services.ocr.providers import MockOCRProvider
from score_trans.services.recognize.pipeline_files import (
    find_omr_file,
    generate_overlay,
)
from score_trans.services.recognize.source_links import unmapped_omr_warnings
from score_trans.services.render import PublicationRenderService
from score_trans.services.render.publication_pages import RenderedA4FilePage


class FakeRecognizer:
    def __init__(self, expected_source: Path, recognized: Path) -> None:
        self.expected_source = expected_source
        self.recognized = recognized
        self.calls = []

    def execute(self, input_file: Path, output_dir: Path, config: ToolConfig) -> Path:
        self.calls.append((input_file, output_dir, config))
        assert input_file == self.expected_source.resolve()
        assert output_dir.name == "omr"
        assert config.audiveris_path == "fake-audiveris"
        return self.recognized


class EmptyRenderer:
    def render_scores_a4_svg_pages(self, *args, **kwargs) -> list[Path]:
        return []


class CapturingRenderer:
    def __init__(self) -> None:
        self.kwargs: dict[str, object] = {}

    def render_scores_a4_svg_pages(self, *args, **kwargs):
        self.kwargs = dict(kwargs)
        return PublicationRenderService().render_scores_a4_svg_pages(*args, **kwargs)


class StaticSettings:
    def __init__(self, config: ToolConfig, *, enable_omr_ocr: bool = True) -> None:
        self.config = config
        self.enable_omr_ocr = enable_omr_ocr

    def load(self) -> ToolConfig:
        return self.config

    def get_bool(self, key: str, default: bool = False) -> bool:
        if key == "enable_omr_ocr":
            return self.enable_omr_ocr
        return default


class EmptyOutputPipeline:
    def __init__(self, outputs: ScorePipelineOutputs) -> None:
        self.outputs = outputs

    def execute(self, *args, **kwargs) -> ScorePipelineOutputs:
        return self.outputs


class CapturingPipeline:
    def __init__(self, outputs: ScorePipelineOutputs) -> None:
        self.outputs = outputs
        self.enable_omr_ocr: bool | None = None

    def execute(self, *args, **kwargs) -> ScorePipelineOutputs:
        self.enable_omr_ocr = kwargs["run"].enable_omr_ocr
        return self.outputs


def test_unmapped_omr_warnings_identify_noteheads_without_text_anchors() -> None:
    source_map = SourceMap.model_validate(
        {
            "version": 3,
            "sheets": [
                {
                    "sheet_index": 1,
                    "width": 100,
                    "height": 100,
                    "overlay_file": "overlay.png",
                    "elements": [
                        {
                            "source_id": "s1:i10",
                            "inter_id": 10,
                            "shape": "NOTEHEAD_BLACK",
                            "grade": 0.9,
                            "bounds": {"x": 0, "y": 0, "width": 10, "height": 10},
                            "hit_path": "M0 0",
                            "musicxml_locator": {
                                "attribute": "id",
                                "contains": "n-s1-i10",
                            },
                        },
                        {
                            "source_id": "s1:i11",
                            "inter_id": 11,
                            "shape": "SHARP",
                            "grade": 0.9,
                            "bounds": {"x": 0, "y": 0, "width": 10, "height": 10},
                            "hit_path": "M0 0",
                            "musicxml_locator": {
                                "attribute": "id",
                                "contains": "a-s1-i11",
                            },
                        },
                    ],
                }
            ],
        }
    )

    warnings = unmapped_omr_warnings(
        source_map,
        [TextAnchor(source_id="s1:i11", start_utf16=0, end_utf16=1, role="accidental")],
    )

    assert warnings == [msg("warning.unmapped", page=1, count=1)]


def test_pipeline_auxiliary_failures_are_logged_and_degraded(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    class BrokenOverlayService:
        def generate_overlay_svgs(self, _output_dir: Path) -> list[Path]:
            raise RuntimeError("overlay failure")

    def fail_rglob(_path: Path, _pattern: str):
        raise OSError("directory failure")

    monkeypatch.setattr(Path, "rglob", fail_rglob)

    assert generate_overlay(BrokenOverlayService(), tmp_path) is None
    assert find_omr_file(tmp_path) is None
    assert "生成 OMR SVG 叠加层失败" in caplog.text
    assert "查找 OMR 文件失败" in caplog.text


def test_full_pipeline_writes_pipeline_outputs(tmp_path) -> None:
    source = tmp_path / "scan.pdf"
    source.write_bytes(b"%PDF-1.4")
    recognized = tmp_path / "audiveris-output.musicxml"
    recognized.write_text(jianpu_to_musicxml("1=C\n4/4\n1 2 |"), encoding="utf-8")
    recognizer = FakeRecognizer(source, recognized)

    outputs = FullPipelineAction(recognizer=recognizer).execute(
        source,
        tmp_path / "out",
        run=PipelineRun(
            config=ToolConfig(audiveris_path="fake-audiveris"),
            options=PipelineOptions(target_key="C", title="Pipeline Test"),
        ),
    )

    assert outputs.musicxml_path.name == "scan.musicxml"
    assert outputs.musicxml_path.exists()
    jianpu_text = outputs.jianpu_text_path.read_text(encoding="utf-8")
    # 单声部也输出 @part 标记（F4 修复后的一致行为）
    assert jianpu_text.startswith(
        '// @part 1 name="Music"\ntitle=Pipeline Test\ntempo=120\n1=C\n4/4\n1 2 |'
    )
    assert "h0" not in jianpu_text
    svg = outputs.pages[0].path.read_text(encoding="utf-8")
    assert "Pipeline Test" in svg
    assert ">1</text>" in svg
    assert recognizer.calls


def test_full_pipeline_imports_musicxml_without_running_omr(tmp_path: Path) -> None:
    source = tmp_path / "score.musicxml"
    source.write_text(jianpu_to_musicxml("1=C\n4/4\n1 2 |"), encoding="utf-8")
    recognizer = FakeRecognizer(source, tmp_path / "unused.musicxml")

    outputs = FullPipelineAction(recognizer=recognizer).execute(
        source,
        tmp_path / "out",
        run=PipelineRun(
            config=ToolConfig(audiveris_path="fake-audiveris"),
            options=PipelineOptions(target_key="C", title="导入 MusicXML"),
        ),
    )

    assert recognizer.calls == []
    assert outputs.musicxml_path.name == "score.musicxml"
    assert outputs.musicxml_path.exists()
    jianpu_text = outputs.jianpu_text_path.read_text(encoding="utf-8")
    assert "1 2 |" in jianpu_text
    svg = outputs.pages[0].path.read_text(encoding="utf-8")
    assert ">1</text>" in svg
    assert outputs.overlay_path is None
    assert outputs.source_map_path is None
    assert outputs.overlay_svg_path is None
    assert outputs.omr_path is None


@pytest.mark.parametrize("columns", [0, 4])
def test_pipeline_dangling_tuplet_does_not_stretch_next_measure(
    tmp_path: Path, columns: int
) -> None:
    # A single short gap would stretch every beat if the preceding group leaked.
    notes = "".join(
        f"<note><pitch><step>D</step><octave>4</octave></pitch>"
        f"<duration>{duration}</duration></note>"
        for duration in (16, 16, 16, 16, 16, 16, 1, 15)
    )
    source = tmp_path / "unclosed.musicxml"
    source.write_text(
        f"""<score-partwise><part id="P1">
        <measure number="1">
          <attributes><divisions>16</divisions><time><beats>7</beats><beat-type>4</beat-type></time></attributes>
          <note><rest/><duration>16</duration>
            <notations><tuplet type="start" number="3"/></notations></note>
        </measure><measure number="2">{notes}</measure>
        </part></score-partwise>""",
        encoding="utf-8",
    )
    options = PipelineOptions(
        jianpu_measures_per_system=columns,
        jianpu_content_scale_percent=84,
        jianpu_margin_left_mm=20,
        jianpu_margin_right_mm=20,
    )
    result = FullPipelineAction().execute(
        source, tmp_path / "out", run=PipelineRun(ToolConfig(), options)
    )
    assert result.pages[0].path.read_text(encoding="utf-8").count(">2</text>") >= 8
    assert result.jianpu_text_path.is_file()


def test_full_pipeline_forwards_a4_layout_controls(tmp_path: Path) -> None:
    source = tmp_path / "scan.pdf"
    source.write_bytes(b"%PDF-1.4")
    recognized = tmp_path / "audiveris-output.musicxml"
    recognized.write_text(jianpu_to_musicxml("1=C\n4/4\n1 2 |"), encoding="utf-8")
    renderer = CapturingRenderer()

    FullPipelineAction(
        recognizer=FakeRecognizer(source, recognized), renderer=renderer
    ).execute(
        source,
        tmp_path / "out",
        run=PipelineRun(
            config=ToolConfig(audiveris_path="fake-audiveris"),
            options=PipelineOptions(
                jianpu_content_scale_percent=75,
                jianpu_system_gap_percent=88,
                jianpu_short_note_gap_percent=85,
                jianpu_beat_gap_percent=140,
                jianpu_break_beams_at_beat=True,
                jianpu_measures_per_system=5,
                jianpu_margin_top_mm=15.5,
                jianpu_margin_bottom_mm=9,
                jianpu_margin_left_mm=16,
                jianpu_margin_right_mm=17,
                jianpu_header_gap_mm=7.5,
                jianpu_footer_protection_mm=4,
                jianpu_note_size_percent=120,
                jianpu_lyric_size_percent=85,
                jianpu_title_size_percent=130,
                jianpu_annotation_size_percent=95,
                jianpu_part_gap_percent=120,
                jianpu_voice_gap_percent=130,
                jianpu_lyric_line_gap_percent=140,
                jianpu_lyric_note_gap_percent=150,
            ),
        ),
    )

    layout = renderer.kwargs["layout"]
    assert layout.content_scale_percent == 75
    assert layout.system_gap_percent == 88
    assert layout.short_note_gap_percent == 85
    assert layout.beat_gap_percent == 140
    assert layout.break_beams_at_beat is True
    assert layout.measures_per_system == 5
    assert layout.margin_top_mm == 15.5
    assert layout.margin_bottom_mm == 9
    assert layout.margin_left_mm == 16
    assert layout.margin_right_mm == 17
    assert layout.header_gap_mm == 7.5
    assert layout.footer_protection_mm == 4
    assert layout.note_size_percent == 120
    assert layout.lyric_size_percent == 85
    assert layout.title_size_percent == 130
    assert layout.annotation_size_percent == 95
    assert layout.part_gap_percent == 120
    assert layout.voice_gap_percent == 130
    assert layout.lyric_line_gap_percent == 140
    assert layout.lyric_note_gap_percent == 150


def test_full_pipeline_can_hide_measure_numbers(tmp_path) -> None:
    source = tmp_path / "scan.pdf"
    source.write_bytes(b"%PDF-1.4")
    recognized = tmp_path / "audiveris-output.musicxml"
    recognized.write_text(jianpu_to_musicxml("1=C\n4/4\n1 2 |"), encoding="utf-8")
    recognizer = FakeRecognizer(source, recognized)

    outputs = FullPipelineAction(recognizer=recognizer).execute(
        source,
        tmp_path / "out",
        run=PipelineRun(
            config=ToolConfig(audiveris_path="fake-audiveris"),
            options=PipelineOptions(
                target_key="C", measure_number_mode="none", title="Pipeline Test"
            ),
        ),
    )

    svg = outputs.pages[0].path.read_text(encoding="utf-8")
    assert "Pipeline Test" in svg
    assert 'class="measure-no"' not in svg


def test_recognition_keeps_converted_files_when_preview_is_empty(
    tmp_path: Path,
) -> None:
    source = tmp_path / "scan.pdf"
    source.write_bytes(b"%PDF-1.4")
    recognized = tmp_path / "audiveris-output.musicxml"
    xml = jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 |")
    recognized.write_text(xml, encoding="utf-8")
    config = ToolConfig(work_dir=tmp_path / "work", audiveris_path="fake-audiveris")
    uploads = UploadService(config)
    actions = PipelineActions(
        uploads=uploads,
        settings=StaticSettings(config),
        pipeline=FullPipelineAction(
            recognizer=FakeRecognizer(source, recognized),
            renderer=EmptyRenderer(),
        ),
    )
    progress = []
    result = actions.run_pipeline_from_path(
        source,
        progress_callback=lambda _stage, _percent, message: progress.append(
            message.key
        ),
    )
    assert result.svg_file_id == "" and result.render_pages == []
    assert "progress.rendered" not in progress
    assert (
        technical("warning.previewUnavailable", "渲染器未生成任何简谱 SVG 页面")
        in result.warnings
    )
    assert (
        result.musicxml_text.splitlines() == xml.splitlines()
        and uploads.get_path(result.musicxml_file_id).is_file()
    )
    assert result.jianpu_text and uploads.get_path(result.jianpu_file_id).is_file()
    assert result.text_hash


def test_pipeline_actions_do_not_register_partial_outputs_when_render_is_empty(
    tmp_path: Path,
) -> None:
    work_dir = tmp_path / "work"
    input_path = tmp_path / "scan.pdf"
    musicxml_path = tmp_path / "scan.musicxml"
    text_path = tmp_path / "scan.txt"
    input_path.write_bytes(b"%PDF-1.4")
    musicxml_path.write_text("<score-partwise/>", encoding="utf-8")
    text_path.write_text("1=C\n4/4\n1 |", encoding="utf-8")
    uploads = UploadService(ToolConfig(work_dir=work_dir))
    outputs = ScorePipelineOutputs(
        musicxml_path=musicxml_path,
        jianpu_text_path=text_path,
        pages=[],
    )
    actions = PipelineActions(
        uploads=uploads,
        settings=StaticSettings(ToolConfig(work_dir=work_dir)),
        pipeline=EmptyOutputPipeline(outputs),
    )

    with pytest.raises(RenderError, match="未生成任何简谱 SVG 页面"):
        actions.run_pipeline_from_path(input_path)

    assert list(uploads.base_dir.iterdir()) == []


def test_pipeline_actions_read_compressed_mxl_as_musicxml(tmp_path: Path) -> None:
    work_dir = tmp_path / "work"
    input_path = tmp_path / "scan.png"
    musicxml_path = tmp_path / "scan.mxl"
    text_path = tmp_path / "scan.txt"
    svg_path = tmp_path / "scan.svg"
    input_path.write_bytes(b"png")
    xml = '<score-partwise version="4.0"/>'
    with ZipFile(musicxml_path, "w") as archive:
        archive.writestr(
            "META-INF/container.xml",
            """<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>""",
        )
        archive.writestr("score.xml", xml)
    text_path.write_text("1=C\n4/4\n1 |", encoding="utf-8")
    svg_path.write_text("<svg/>", encoding="utf-8")
    uploads = UploadService(ToolConfig(work_dir=work_dir))
    second_svg = tmp_path / "second.svg"
    second_svg.write_text("<svg/>", encoding="utf-8")
    second_map = tmp_path / "second.json"
    second_map.write_text("{}", encoding="utf-8")
    actions = PipelineActions(
        uploads=uploads,
        settings=StaticSettings(ToolConfig(work_dir=work_dir)),
        pipeline=EmptyOutputPipeline(
            ScorePipelineOutputs(
                musicxml_path=musicxml_path,
                jianpu_text_path=text_path,
                pages=[
                    RenderedA4FilePage(svg_path, []),
                    RenderedA4FilePage(second_svg, [], render_map_path=second_map),
                ],
                warnings=[technical("warning.other", "OMR warning")],
            )
        ),
    )

    response = actions.run_pipeline_from_path(input_path)

    assert response.musicxml_text == xml
    first, second = response.render_pages
    assert first.render_map_file_id is None
    assert second.render_map_file_id
    assert (
        uploads.get_path(second.render_map_file_id).read_text(encoding="utf-8") == "{}"
    )
    assert response.warnings == [technical("warning.other", "OMR warning")]


def test_full_pipeline_runs_ocr_for_image_and_outputs_a4_layout(tmp_path) -> None:
    source = tmp_path / "scan.png"
    Image.new("RGB", (320, 480), "white").save(source)
    recognized = tmp_path / "audiveris-output.musicxml"
    recognized.write_text(
        '<score-partwise><part id="P1"><measure number="1">'
        "<attributes><divisions>1</divisions></attributes>"
        "<note><pitch><step>C</step><octave>4</octave></pitch>"
        "<duration>1</duration></note></measure></part></score-partwise>",
        encoding="utf-8",
    )
    recognizer = FakeRecognizer(source, recognized)
    provider = MockOCRProvider(
        [
            OCRTextBlock(
                "原谱标题", bbox=(24, 18, 120, 42), confidence=0.95, role="title"
            ),
            OCRTextBlock("♩ = 84", bbox=(25, 55, 101, 78), role="expression"),
            OCRTextBlock("42", bbox=(8, 10, 24, 28), role="measure_number"),
        ]
    )

    stages: list[str] = []
    outputs = FullPipelineAction(recognizer=recognizer).execute(
        source,
        tmp_path / "out",
        run=PipelineRun(
            config=ToolConfig(audiveris_path="fake-audiveris"),
            ocr_provider=provider,
            enable_omr_ocr=True,
            progress_callback=lambda stage, _percent, _message: stages.append(stage),
            options=PipelineOptions(target_key="C"),
        ),
    )

    svg = outputs.pages[0].path.read_text(encoding="utf-8")
    assert stages[stages.index("ocr") - 1 : stages.index("ocr_done") + 2] == [
        "convert",
        "ocr",
        "ocr_done",
        "convert",
    ]
    assert provider.calls == [source.resolve()]
    assert len(outputs.pages) == 1
    assert 'width="1240"' in svg
    assert 'height="1754"' in svg
    assert 'viewBox="0 0 1240 1754"' in svg
    text = outputs.jianpu_text_path.read_text(encoding="utf-8")
    assert "title=原谱标题\n" in text
    assert "tempo=84\n" in text
    assert "♩=84" in svg
    ocr_blocks = json.loads(outputs.ocr_text)
    assert [block["text"] for block in ocr_blocks] == ["原谱标题", "♩ = 84"]
    assert [item.text for item in outputs.text_attachments] == ["原谱标题", "♩ = 84"]
    assert outputs.text_attachments[0].anchor.kind == "score_start"
    assert "text_attachments" in PipelineResponse.model_json_schema()["properties"]


def test_full_pipeline_skips_ocr_but_keeps_conversion_outputs_when_disabled(
    tmp_path: Path,
) -> None:
    source = tmp_path / "scan.png"
    Image.new("RGB", (320, 480), "white").save(source)
    recognized = tmp_path / "audiveris-output.musicxml"
    recognized.write_text(jianpu_to_musicxml("1=C\n4/4\n1 2 |"), encoding="utf-8")
    provider = MockOCRProvider([OCRTextBlock("不应被调用", role="title")])

    outputs = FullPipelineAction(
        recognizer=FakeRecognizer(source, recognized),
    ).execute(
        source,
        tmp_path / "out",
        run=PipelineRun(
            config=ToolConfig(audiveris_path="fake-audiveris"),
            enable_omr_ocr=False,
            ocr_provider=provider,
        ),
    )

    assert provider.calls == []
    assert outputs.musicxml_path.exists()
    assert outputs.jianpu_text_path.exists()
    assert outputs.pages[0].path.exists()
    assert outputs.ocr_text == ""
    assert outputs.text_attachments == []
    assert isinstance(outputs.text_anchors, list)
    assert outputs.text_hash


def test_pipeline_uses_persisted_ocr_setting_snapshot(tmp_path: Path) -> None:
    work_dir = tmp_path / "work"
    input_path = tmp_path / "scan.pdf"
    musicxml_path = tmp_path / "scan.musicxml"
    text_path = tmp_path / "scan.txt"
    svg_path = tmp_path / "scan.svg"
    input_path.write_bytes(b"%PDF-1.4")
    musicxml_path.write_text("<score-partwise/>", encoding="utf-8")
    text_path.write_text("1=C\n4/4\n1 |", encoding="utf-8")
    svg_path.write_text("<svg/>", encoding="utf-8")
    outputs = ScorePipelineOutputs(
        musicxml_path=musicxml_path,
        jianpu_text_path=text_path,
        pages=[RenderedA4FilePage(svg_path, [])],
    )
    pipeline = CapturingPipeline(outputs)
    actions = PipelineActions(
        uploads=UploadService(ToolConfig(work_dir=work_dir)),
        settings=StaticSettings(
            ToolConfig(work_dir=work_dir, enable_omr_ocr=False),
            enable_omr_ocr=False,
        ),
        pipeline=pipeline,
    )

    actions.run_pipeline_from_path(input_path)

    assert pipeline.enable_omr_ocr is False


def test_preview_failure_keeps_source_files_and_reports_real_cause(
    tmp_path: Path,
) -> None:
    source = tmp_path / "scan.png"
    Image.new("RGB", (64, 64), "white").save(source)
    recognized = tmp_path / "scan.musicxml"
    recognized.write_text(jianpu_to_musicxml("1=C\n4/4\n1 2 3 4 |"), encoding="utf-8")
    config = ToolConfig(work_dir=tmp_path / "work", audiveris_path="fake-audiveris")
    uploads = UploadService(config)

    class Recognizer(FakeRecognizer):
        def execute(
            self, input_file: Path, output_dir: Path, config: ToolConfig
        ) -> Path:
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "scan.omr").write_bytes(b"omr")
            (output_dir / "overlay_sheet1.png").write_bytes(source.read_bytes())
            sheet = {
                "sheet_index": 1,
                "width": 64,
                "height": 64,
                "overlay_file": "overlay_sheet1.png",
            }
            (output_dir / "score-link-map.json").write_text(
                json.dumps({"version": 3, "sheets": [sheet]}), encoding="utf-8"
            )
            return super().execute(input_file, output_dir, config)

    class FailedPreview:
        def render_scores_a4_svg_pages(
            self, *args: object, **kwargs: object
        ) -> list[RenderedA4FilePage]:
            raise RenderError("小节宽度不足")

    actions = PipelineActions(
        uploads=uploads,
        settings=StaticSettings(config),
        pipeline=FullPipelineAction(
            recognizer=Recognizer(source, recognized), renderer=FailedPreview()
        ),
    )
    result = actions.run_pipeline_from_path(source)
    assert technical("warning.previewUnavailable", "小节宽度不足") in result.warnings
    assert result.render_pages == [] and not result.svg_file_id
    for file_id in (
        result.musicxml_file_id,
        result.jianpu_file_id,
        result.overlay_file_id,
        result.source_map_file_id,
        result.omr_file_id,
    ):
        assert file_id and uploads.get_path(file_id).is_file()
