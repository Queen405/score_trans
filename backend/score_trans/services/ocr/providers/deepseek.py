from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import httpx
from PIL import Image

from ....models.common.errors import OCRError
from ....models.score import OCRTextBlock
from ....models.settings.provider_profiles import DEEPSEEK_API_BASE_URL
from ....utils.warnings import localized_warning
from ..core.text import normalize_text_role

_OCR_URL = f"{DEEPSEEK_API_BASE_URL}/v1/tools/ocr"
_OCR_TIMEOUT = 185.0
_LAYOUT_REGION = re.compile(
    r"<[|｜]ref[|｜]>(.*?)<[|｜]/ref[|｜]>\s*"
    r"<[|｜](box|det)[|｜]>(.*?)<[|｜]/\2[|｜]>",
    re.DOTALL,
)
_HEADING = re.compile(r"^#{1,6}\s+")
_LAYOUT_LABELS = {
    "text",
    "other",
    "title",
    "sub_title",
    "subtitle",
    "header",
    "footer",
    "lyrics",
    "lyric",
    "tempo",
    "expression",
    "instrument",
    "equation",
    "table",
}
_NON_TEXT_LABELS = {"image", "figure", "figure_image"}
logger = logging.getLogger(__name__)


class DeepSeekOfficialOCRProvider:
    def __init__(self, *, api_key: str) -> None:
        self.api_key = api_key

    def recognize(self, image_path: str | Path) -> list[OCRTextBlock]:
        if not self.api_key:
            raise OCRError("请在 DeepSeek 官方 OCR 设置中填写 API Key。")

        path = Path(image_path)
        with Image.open(path) as image:
            width, height = image.size
        try:
            with path.open("rb") as image_file:
                response = httpx.post(
                    _OCR_URL,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    data={"purpose": "rich_layout_recognition"},
                    files={"file": (path.name, image_file)},
                    timeout=_OCR_TIMEOUT,
                )
                response.raise_for_status()
                result = response.json()
        except httpx.HTTPStatusError as exc:
            raise OCRError(
                f"DeepSeek 官方 OCR 请求失败（HTTP {exc.response.status_code}）。"
            ) from exc
        except (httpx.RequestError, ValueError) as exc:
            raise OCRError("DeepSeek 官方 OCR 请求失败或返回了无效响应。") from exc

        if not isinstance(result, dict):
            raise OCRError("DeepSeek 官方 OCR 返回了无效响应。")
        if error := result.get("error"):
            detail = error.get("message", "") if isinstance(error, dict) else ""
            raise OCRError(f"DeepSeek 官方 OCR 识别失败。{detail}")
        pages = result.get("pages")
        if not isinstance(pages, list) or not pages or not isinstance(pages[0], dict):
            raise OCRError("DeepSeek 官方 OCR 响应缺少页面结果。")
        page = pages[0]
        text = page.get("text")
        if not isinstance(text, str):
            raise OCRError("DeepSeek 官方 OCR 响应缺少页面文本。")
        if page.get("finish_reason") == "length":
            localized_warning(
                logger,
                "warning.ocrTruncated",
                "DeepSeek official OCR returned a truncated page",
            )
        return _page_blocks(text, width, height)


def _page_blocks(text: str, width: int, height: int) -> list[OCRTextBlock]:
    regions = list(_LAYOUT_REGION.finditer(text))
    if not regions:
        return _text_blocks(text)

    blocks = _text_blocks(text[: regions[0].start()])
    for index, region in enumerate(regions):
        ref = region[1].strip()
        end = regions[index + 1].start() if index + 1 < len(regions) else len(text)
        content = text[region.end() : end].strip()
        label = ref.lower().replace("-", "_").replace(" ", "_")
        if label in _NON_TEXT_LABELS:
            continue
        role = label if label in _LAYOUT_LABELS else ""
        if not role:
            # Some responses put the recognized words directly inside <ref>.
            content = "\n".join(filter(None, (ref, content)))
        elif not content and ref != label:
            content = ref
        blocks.extend(
            _text_blocks(content, role, _pixel_bbox(region[3], width, height))
        )
    return blocks


def _text_blocks(
    content: str,
    role: str = "",
    bbox: tuple[float, float, float, float] | None = None,
) -> list[OCRTextBlock]:
    blocks = []
    for line in content.splitlines():
        line = line.strip()
        if line.startswith("!["):
            continue
        is_heading = _HEADING.match(line) is not None
        text = _HEADING.sub("", line).strip()
        if text:
            blocks.append(
                OCRTextBlock(
                    text=text,
                    bbox=bbox,
                    role=normalize_text_role(
                        "title" if is_heading else role,
                        text,
                    ),
                )
            )
    return blocks


def _pixel_bbox(
    raw: str, width: int, height: int
) -> tuple[float, float, float, float] | None:
    try:
        values = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(values, list) or not values:
        return None
    rectangles = values if isinstance(values[0], list) else [values]
    valid = [
        (x1, y1, x2, y2)
        for rect in rectangles
        if isinstance(rect, list)
        and len(rect) == 4
        and all(isinstance(value, (float, int)) for value in rect)
        for x1, y1, x2, y2 in [rect]
        if 0 <= x1 < x2 <= 1000 and 0 <= y1 < y2 <= 1000
    ]
    if not valid:
        return None
    return (
        min(rect[0] for rect in valid) * width / 1000,
        min(rect[1] for rect in valid) * height / 1000,
        max(rect[2] for rect in valid) * width / 1000,
        max(rect[3] for rect in valid) * height / 1000,
    )
