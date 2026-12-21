from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image, ImageDraw

from score_trans.domain.score.part_names import part_name_attachments
from score_trans.domain.sources.text_placement import place_source_text_attachments
from score_trans.exec.pipeline.recognition import FullPipelineAction, PipelineRun
from score_trans.models.convert.schemas import MusicXmlBatchConvertRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService
from score_trans.services.jianpu.conversion import convert_batch
from score_trans.services.ocr.providers import OpenAICompatibleOCRProvider
from score_trans.services.ocr.providers import openai_compatible


def _box(text: str, y: int) -> str:
    return f"<|ref|>text<|/ref|><|det|>[[110, {y}, 890, {y + 100}]]<|/det|>\n{text}\n"


def _xml(count: int = 2) -> str:
    names = "".join(
        f'<score-part id="P{i}"><part-name>Voice</part-name></score-part>'
        for i in range(1, count + 1)
    )
    parts = "".join(
        f'<part id="P{i}"><measure number="1"><attributes><divisions>1</divisions></attributes><note id="st__n-s1-i{i}"><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration></note></measure></part>'
        for i in range(1, count + 1)
    )
    return f"<score-partwise><part-list>{names}</part-list>{parts}</score-partwise>"


class _Recognizer:
    def execute(self, input_file: Path, output_dir: Path, config: ToolConfig) -> Path:
        output_dir.mkdir(exist_ok=True)
        xml = output_dir / "test.musicxml"
        xml.write_text(_xml(), encoding="utf8")
        parts = "".join(
            f'<part id="{i}"><staff left="160"><lines><line><point y="{y}"/></line></lines></staff></part>'
            for i, y in [(1, 100), (2, 300)]
        )
        with ZipFile(output_dir / "test.omr", "w") as book:
            book.writestr(
                "sheet#1/sheet#1.xml",
                f'<sheet><picture width="600" height="400"/><system>{parts}</system></sheet>',
            )
        return xml


@pytest.mark.parametrize("failure", ["none", "timeout", "invalid", "both"])
def test_optional_deepseek_part_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    path = tmp_path / "page.png"
    image = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(image)
    for y in (100, 300):
        draw.text((30, y), "label", fill="black")
    image.save(path)
    provider = OpenAICompatibleOCRProvider(
        api_key="test", model="deepseek-ai/DeepSeek-OCR"
    )
    calls = []

    def chat(**kwargs: object) -> str:
        calls.append(kwargs)
        if failure == "both" or (len(calls) == 2 and failure == "timeout"):
            raise TimeoutError()
        if len(calls) == 1:
            return '{"text_blocks":[{"role":"title","text":"Example"}]}'
        if failure == "invalid":
            return "invalid"
        return _box("Bb Clarinet 1", 120) + _box("Tuba\n(String Bass)", 640)

    monkeypatch.setattr(openai_compatible, "chat_completions", chat)
    output = FullPipelineAction(recognizer=_Recognizer()).execute(
        path,
        tmp_path / "output",
        run=PipelineRun(
            config=ToolConfig(), ocr_provider=provider, enable_omr_ocr=True
        ),
    )
    assert len(calls) == 2
    content = calls[1]["messages"][0]["content"]
    assert content[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert content[1]["text"] == "<|grounding|>Convert the document to markdown."
    assert output.musicxml_path.read_text(encoding="utf8") == _xml()
    text = output.jianpu_text_path.read_text(encoding="utf8")
    assert output.pages
    if failure == "none":
        assert '// @part 1 name="B♭ Clarinet 1"' in text
        assert '// @part 2 name="Tuba (String Bass)"' in text
        assert "Example" in text
    else:
        assert text.count('name="Voice"') == 2


def test_coordinate_binding_rejects_duplicate_missing_and_unsafe_names() -> None:
    response = (
        _box("Flute", 20)
        + _box("Piccolo", 40)
        + _box("// @part 8", 510)
        + _box("Oboe", 810)
    )
    items = part_name_attachments(response, ["P1", "P2", "P3", "P4"])
    assert [(a.id, a.text) for a in items] == [("part-name:P4", "Oboe")]
    assert not place_source_text_attachments(
        [items], ["<svg/>"], [[]]
    ).rendered_blocks_by_page


def test_later_full_names_respect_numbering_structure_and_gaps() -> None:
    def page(i: int, first: str = "", second: str = "", count: int = 2) -> dict:
        response = _box(first, 100) + _box(second, 600)
        return dict(
            page_id=str(i),
            kind="musicxml",
            working_musicxml=_xml(count),
            text_attachments=part_name_attachments(response, ["P1", "P2"]),
        )

    req = MusicXmlBatchConvertRequest(
        pages=[
            page(1, "Cl. 1", "Tpt. 2"),
            page(2),
            page(3, "Bb Clarinet 1", "Bb Trumpet 1"),
            page(4, count=1),
            dict(page_id="gap", kind="gap"),
            page(5),
        ]
    )
    results = convert_batch(UploadService(), req).pages
    assert all('name="B♭ Clarinet 1"' in r.jianpu_text for r in results[:3])
    assert 'name="Tpt. 2"' in results[0].jianpu_text
    assert 'name="Voice"' in results[1].jianpu_text
    assert all('name="Voice"' in r.jianpu_text for r in results[3:])


def test_existing_name_survives_and_renamed_part_keeps_anchors() -> None:
    xml = _xml().replace("<part-name>Voice", "<part-name>Violin", 1)
    names = part_name_attachments(
        _box("Piccolo", 100) + _box("Eb Alto Sax. 1, 2", 600), ["P1", "P2"]
    )

    def convert(items: list):
        req = MusicXmlBatchConvertRequest(
            pages=[
                dict(
                    page_id="1",
                    kind="musicxml",
                    working_musicxml=xml,
                    text_attachments=items,
                )
            ]
        )
        return convert_batch(UploadService(), req).pages[0]

    before, after = convert([]), convert(names)
    assert after.jianpu_text == before.jianpu_text.replace(
        'name="Voice"', 'name="E♭ Alto Sax. 1, 2"'
    )
    assert 'name="Violin"' in after.jianpu_text
    assert before.text_anchors

    def positions(doc):
        return [
            (a.source_id, doc.jianpu_text[a.start_utf16 : a.end_utf16])
            for a in doc.text_anchors
        ]

    assert positions(before) == positions(after)


def test_full_page_instruments_bind_across_split_systems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class SplitRecognizer(_Recognizer):
        def execute(
            self, input_file: Path, output_dir: Path, config: ToolConfig
        ) -> Path:
            path = super().execute(input_file, output_dir, config)
            path.write_text(
                _xml().replace('id="P2"><part-name>Voice', 'id="P2"><part-name>Piano'),
                encoding="utf8",
            )

            def part(pid: int, *centers: int) -> str:
                staffs = "".join(
                    f'<staff left="300"><lines><line><point y="{y}"/></line></lines></staff>'
                    for y in centers
                )
                return f'<part id="{pid}">{staffs}</part>'

            systems = [
                part(1, 380),
                part(3, 490) + part(4, 594),
                part(1, 752) + part(2, 852, 966),
            ]
            with ZipFile(output_dir / "test.omr", "w") as book:
                book.writestr(
                    "sheet#1/sheet#1.xml",
                    '<sheet><picture width="1800" height="2000"/>'
                    + "".join("<system>" + row + "</system>" for row in systems)
                    + "</sheet>",
                )
            return path

    image = tmp_path / "scan.png"
    Image.new("RGB", (900, 1000), "white").save(image)
    provider = OpenAICompatibleOCRProvider(
        api_key="test", model="deepseek-ai/DeepSeek-OCR"
    )
    calls = []

    def chat(**kwargs: object) -> str:
        calls.append(kwargs)
        return '{"text_blocks":[{"role":"instrument","bbox":[102,175,137,188],"text":"二胡"},{"role":"instrument","bbox":[102,260,137,273],"text":"钢琴"}]}'

    monkeypatch.setattr(openai_compatible, "chat_completions", chat)
    output = FullPipelineAction(recognizer=SplitRecognizer()).execute(
        image,
        tmp_path / "out",
        run=PipelineRun(
            config=ToolConfig(), ocr_provider=provider, enable_omr_ocr=True
        ),
    )
    text = output.jianpu_text_path.read_text(encoding="utf8")
    assert len(calls) == 1
    assert '// @part 1 name="二胡"' in text
    assert '// @part 2 name="钢琴"' in text
    assert "Piano" in output.musicxml_path.read_text(encoding="utf8")


def test_repeated_staff_layout_supplies_names_to_next_page() -> None:
    from score_trans.domain.score.part_names import name_attachment, unify_part_names
    from score_trans.models.score import JianpuScore

    def part(pid: int, name: str, hand: str | None = None) -> JianpuScore:
        return JianpuScore(musicxml_part_id=f"P{pid}", part_name=name, part_staff=hand)

    first = [
        part(1, "二胡"),
        part(2, "钢琴", "1"),
        part(2, "钢琴", "2"),
        part(3, "二胡"),
        part(4, "钢琴 (staff 1)"),
        part(5, "钢琴 (staff 2)"),
    ]
    second = [part(1, "Voice"), part(2, "Piano", "1"), part(2, "Piano", "2")]
    unify_part_names(
        [
            (first, [name_attachment(s.musicxml_part_id, s.part_name) for s in first]),
            (second, []),
        ]
    )
    assert [s.part_name for s in second] == ["二胡", "钢琴", "钢琴"]
    assert len(first) == 6
