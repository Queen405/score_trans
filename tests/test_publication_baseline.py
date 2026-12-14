from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.models.render.layout import PUBLICATION_ENGINE_VERSION
from score_trans.services.render.engraving.renderer import PublicationRenderer
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import render_scores_a4_pages
from score_trans.services.render.options import A4LayoutOptions

FIXTURES = Path(__file__).parent / "fixtures" / "publication"
CASES = json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))


def _svg_digest(svg: str) -> str:
    # 缓存版本单独核对，避免仅版本递增就需要重新验收所有谱面。
    version = f'data-engine-version="{PUBLICATION_ENGINE_VERSION}"'
    assert version in svg.partition(">")[0]
    stable = svg.replace(version, 'data-engine-version="{version}"', 1)
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()


def test_publication_review_corpus_is_complete() -> None:
    assert len(CASES) == len({case["name"] for case in CASES}) == 8


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_publication_review_corpus_is_deterministic(case: dict) -> None:
    parts = parse_jianpu_parts(
        (FIXTURES / case["path"]).resolve().read_text(encoding="utf-8")
    )
    layout = A4LayoutOptions(measures_per_system=case["measures_per_system"])
    first = render_scores_a4_pages([part.score for part in parts], layout=layout)
    second = render_scores_a4_pages([part.score for part in parts], layout=layout)
    assert len(first) >= case.get("min_pages", 1), case["name"]
    assert len(first) <= case.get("max_pages", len(first)), case["name"]
    assert [page.svg for page in first] == [page.svg for page in second]
    assert all(page.svg.startswith("<svg") for page in first)
    assert len(first) == len(case["sha256"])
    for number, (page, expected) in enumerate(
        zip(first, case["sha256"], strict=True), 1
    ):
        assert _svg_digest(page.svg) == expected, f"{case['name']} page {number}"
    scene_pages = PublicationRenderer(
        PublicationStyle(measures_per_system=case["measures_per_system"])
    ).render_scores([part.score for part in parts])
    assert not any(
        issue["kind"] == "page-overflow"
        for page in scene_pages
        for issue in page.scene.geometry_issues
    )
