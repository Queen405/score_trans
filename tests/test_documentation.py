"""手册内的完整例谱要能严格解析，站内链接和目录应随文件移动一同更新。"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
GUIDES = sorted(DOCS.rglob("*.md"))
PAGES = [
    ROOT / name
    for name in (
        "README.md",
        "backend/AGENTS.md",
        "CONTEXT.md",
        "RELEASE.md",
        "THIRD_PARTY_NOTICES.md",
        "desktop/AGENTS.md",
        "tools/mark_review/README.md",
        "tests/fixtures/visual-sources/README.md",
    )
] + GUIDES
FENCE = re.compile(r"^```([^\n]*)\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)
LINK = re.compile(r"\]\(([^)]+)\)")


def test_guides_are_listed_in_the_documentation_index() -> None:
    index = DOCS / "README.md"
    targets = set(LINK.findall(index.read_text(encoding="utf-8")))
    missing = [
        path.relative_to(DOCS).as_posix()
        for path in GUIDES
        if path != index and path.relative_to(DOCS).as_posix() not in targets
    ]
    assert not missing


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_document_links_resolve_locally(page: Path) -> None:
    text = page.read_text(encoding="utf-8")
    body = FENCE.sub("", text)
    assert "```" not in body, "代码块没有成对闭合"
    for href in LINK.findall(body):
        if href.startswith(("http://", "https://", "mailto:", "#")):
            continue
        relative = href.split("#", 1)[0]
        target = (page.parent / relative).resolve()
        assert target.is_relative_to(ROOT) and target.exists(), href
        # Windows 的文件存在检查忽略大小写，托管仓库的链接区分大小写。
        parent = page.parent
        for part in Path(relative).parts:
            if part == "..":
                parent = parent.parent
            else:
                assert part in {entry.name for entry in parent.iterdir()}, href
                parent = parent / part


def test_jianpu_examples_are_complete_scores() -> None:
    for page in (
        ROOT / "README.md",
        DOCS / "jianpu-syntax.md",
        DOCS / "performance-marks.md",
        DOCS / "midi-playback.md",
    ):
        text = page.read_text(encoding="utf-8")
        samples = [block for lang, block in FENCE.findall(text) if lang == "jianpu"]
        assert samples, page
        for number, sample in enumerate(samples, start=1):
            label = f"{page.name} 例谱 {number}"
            parts = parse_jianpu_parts(sample)
            assert parts and all(part.score.measures for part in parts), label
            diagnostics, _, lyrics = validate_jianpu_document(
                sample, check_measure_durations=True
            )
            assert not diagnostics and not lyrics, (label, diagnostics, lyrics)
