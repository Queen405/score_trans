"""Build a self-contained visual review platform for Jianpu performance marks.

The generated HTML embeds SVG from the *current* rendering engine. It is a review
artifact, not a collection of historical screenshots. Run with PYTHONPATH=backend.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Iterable

from score_trans.domain.mark_catalog import PERFORMANCE_MARKS
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.performance_marks import get_performance_mark
from score_trans.services.export.export_service import svg_page_to_image
from score_trans.services.files.musicxml import musicxml_path_to_scores
from score_trans.services.render.engraving.scene import BBox
from score_trans.services.render.options import A4LayoutOptions, RenderOptions
from score_trans.services.render.publication_style import _a4_renderer

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASES = Path(__file__).parent / "mark_review" / "cases.json"

STANDARD = {
    "accent": "GB/T 46845—2025 §7.9.3",
    "marcato": "GB/T 46845—2025 §7.9.3",
    "tenuto": "GB/T 46845—2025 §7.9.4",
    "staccato": "GB/T 46845—2025 §7.9.2：顶尖向下的实心三角",
    "staccatissimo": "项目扩展语义；不得冒充 §7.9.2.3 微断音",
    "micro-staccato": "GB/T 46845—2025 §7.9.2.3：连线加普通断音",
    "turn": "GB/T 46845—2025 §7.5.5",
    "inverted-turn": "GB/T 46845—2025 §7.5.5：回音符号加竖划",
    "trill-mark": "GB/T 46845—2025 §7.5.3：斜体 tr",
    "long-trill": "GB/T 46845—2025 §7.5.3：tr 与后续波线",
    "fermata": "GB/T 46845—2025 §6.3.10",
    "tremolo": "GB/T 46845—2025 §7.8：左低右高三条短斜线",
    "tremolo-measure": "乐器出版记法；检查整小节省略与逐音标记的区别",
    "continuous-slide": "GB/T 46845—2025 §7.6；出版谱为跨音弧线右端加箭头",
    "continuous-slide-down": "GB/T 46845—2025 §7.6；出版谱为跨音弧线右端加箭头",
    "lower-return-slide": "二胡出版技法：音符上方下弯开放弧线与回钩箭头",
    "upper-return-slide": "二胡出版技法：音符上方上弯开放弧线与回钩箭头",
    "finger-pad-slide": "二胡出版技法：普通滑音箭杆中间加小圆点",
    "arpeggio": "GB/T 46845—2025 §7.7：覆盖和弦全部音符",
    "reverse-arpeggio": "GB/T 46845—2025 §7.7：竖波加向下箭头",
    "grace-before": "GB/T 46845—2025 §7.5.2：小简谱数字前倚音",
    "grace-after": "GB/T 46845—2025 §7.5.2：小简谱数字后倚音",
    "slur-technical-stack": "GB/T 46845—2025 §7.5.3.9、§7.10",
    "down-bow": "GB/T 46845—2025 §7.11.2",
    "up-bow": "GB/T 46845—2025 §7.11.2",
    "pluck": "GB/T 46845—2025 §7.11.2：+",
    "hook-string": "GB/T 46845—2025 §7.11.2：勹",
    "breath-mark": "GB/T 46845—2025 §7.11.6",
    "fingering-1": "GB/T 46845—2025 §7.11.5",
    "fingering-2": "GB/T 46845—2025 §7.11.5",
    "fingering-3": "GB/T 46845—2025 §7.11.5",
    "fingering-4": "GB/T 46845—2025 §7.11.5",
}

# Construction method is reported independently from visual quality. A custom
# path is not presumed defective when its geometry matches the publication sample.
# Add (instrument, case-id) tuples here only for a confirmed, reproducible defect.
NEEDS_REVISION_CASES: set[tuple[str, str]] = set()

# Cases whose geometry is drawn by local SVG paths rather than a font glyph.
SELF_DRAWN_IDS = {
    "tremolo",
    "continuous-slide",
    "continuous-slide-down",
    "scoop",
    "plop",
    "finger-pad-slide",
    "doit",
    "falloff",
    "lower-return-slide",
    "upper-return-slide",
    "natural-harmonic",
    "artificial-harmonic",
    "guzheng-sweep-tremolo",
    "string-sweep",
    "guzheng-double-tuo",
    "guzheng-double-mo",
    "guzheng-board-front-flower",
    "guzheng-on-beat-flower",
    "guzheng-ascending-scrape",
    "guzheng-descending-scrape",
    "guzheng-vibrato",
    "guzheng-ornament-up-slide",
    "guzheng-ornament-down-slide",
    "arpeggio",
    "reverse-arpeggio",
}

VISUAL_FOCUS = {
    "staccato": "重点检查三角而非圆点；100% 缩放仍应清楚，不能成为小墨点。",
    "turn": "检查横向双环结构、笔重和数字宽度的比例。",
    "inverted-turn": "除形状外，中央竖划必须在常规缩放中可辨。",
    "trill-mark": "检查斜体 tr 的辨识度，不能缩成难以阅读的小墨团。",
    "tremolo": "三斜线应紧凑、左低右高，并与下方减时线保持明确层次。",
    "continuous-slide": "真实记法为跨音弧线右端加箭头；保持弧线轻、开放，不改成自造图形。",
    "lower-return-slide": "必须是音符上方的下弯弧线和回钩，不能画成数字右侧的小写 u。",
    "upper-return-slide": "必须是音符上方的上弯弧线和回钩，与下回转方向相反。",
    "finger-pad-slide": "关键识别特征是箭杆圆点；不能使用两条交叠短弧代替。",
    "guzheng-sweep-tremolo": "当前为组合自绘路径，重点核对扫与摇的可读性。",
    "string-sweep": "阮采用教材中的成组带横档小箭头；古筝采用纵向下箭头，不能混用。",
    "guzheng-board-front-flower": "板前花与正板花不能仅靠同一米字符号换位置。",
    "guzheng-on-beat-flower": "检查花指形态和本音的左右/上下关系。",
    "arpeggio": "波浪要均匀，覆盖和弦实际高度，左右不可碰撞数字。",
    "reverse-arpeggio": "除覆盖高度外，下箭头应与波线连续且比例克制。",
    "grace-before": "倚音应小于本音但数字、变音记号和双减时线仍可读。",
    "grace-after": "检查倚音与本音的依附关系、间距和减时线。",
}

CATEGORY_LABELS = {
    "articulation": "发音",
    "ornament": "装饰音",
    "technical": "演奏技术",
    "spanner": "跨音/组合",
    "unknown": "组合",
}


def build_text(case: dict[str, object]) -> str:
    lines = ["title=", "1=C", "4/4", f"instrument={case['instrument']}"]
    note = str(case["note"])
    if case.get("body"):
        body = str(case["body"])
    elif case.get("measure"):
        body = f"{case['mark']} {note} 0 0 0 |"
    elif "^" in note:
        body = f"0 {note} 0 |"
    else:
        body = f"0 ^{case['mark']} {note} 0 0 |"
    return "\n".join([*lines, body])


def render_text(text: str, title: str = ""):
    scores = [part.score for part in parse_jianpu_parts(text)]
    renderer = _a4_renderer(
        RenderOptions(title=title),
        A4LayoutOptions(measures_per_system=4, break_beams_at_beat=True),
    )
    return renderer.render_scores(scores, title=title, initial_measure_number=1)


def union(boxes: Iterable[BBox]) -> BBox | None:
    items = list(boxes)
    if not items:
        return None
    left = min(box.x for box in items)
    top = min(box.y for box in items)
    right = max(box.x + box.width for box in items)
    bottom = max(box.y + box.height for box in items)
    return BBox(left, top, right - left, bottom - top)


def crop_svg(page, case: dict[str, object]) -> tuple[str, dict[str, object]]:
    expect = str(case.get("expect", "mark"))
    if expect == "grace":
        kinds = {"grace-notes"}
    elif expect.startswith("span:"):
        kinds = {expect[5:]}
    else:
        kinds = {"performance-mark"}
    target_records = [r for r in page.scene.geometry_records if r.kind in kinds]
    target = union(r.bbox for r in target_records)
    notes = union(
        r.bbox
        for r in page.scene.geometry_records
        if r.kind in {"note", "playback-note", "grace-notes"}
    )
    focus = target or notes or BBox(70, 140, 240, 100)
    # Keep enough musical context to judge placement, not only an isolated icon.
    x = focus.x - 62
    y = focus.y - 38
    width = max(190, focus.width + 124)
    height = max(142, focus.height + 112)
    if notes is not None:
        x = min(x, notes.x - 20)
        right = max(x + width, notes.x + notes.width + 24)
        bottom = max(y + height, notes.y + notes.height + 28)
        width = right - x
        height = bottom - y
    scale = page.scene.coordinate_scale
    view = (x * scale, y * scale, width * scale, height * scale)
    svg = re.sub(
        r'width="[^"]+" height="[^"]+" viewBox="[^"]+"',
        f'width="{view[2]:.3f}" height="{view[3]:.3f}" '
        f'viewBox="{view[0]:.3f} {view[1]:.3f} {view[2]:.3f} {view[3]:.3f}"',
        page.svg,
        count=1,
    )
    diagnostics = dict(Counter(issue["kind"] for issue in page.scene.geometry_issues))
    return svg, {
        "found": bool(target_records),
        "targetCount": len(target_records),
        "diagnostics": diagnostics,
        "engine": re.search(r'data-engine-version="([^"]+)"', page.svg).group(1),
    }


def category_for(case: dict[str, object]) -> str:
    mark = get_performance_mark(str(case["id"]))
    if mark is not None:
        return mark.category
    if case.get("expect") == "grace":
        return "ornament"
    return "spanner"


def render_pdf_page(source: Path, target: Path, dpi: int = 160) -> bool:
    if not source.is_file() or not shutil.which("pdftoppm"):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            "pdftoppm",
            "-f",
            "1",
            "-l",
            "1",
            "-singlefile",
            "-r",
            str(dpi),
            "-png",
            str(source),
            str(target.with_suffix("")),
        ],
        capture_output=True,
        check=False,
    )
    return result.returncode == 0 and target.is_file()


def append_text_real_entry(
    entries: list[dict[str, object]],
    output: Path,
    *,
    slug: str,
    title: str,
    excerpt: Path,
    reference_source: Path,
    reference_target: Path,
    source_kind: str,
    note: str,
    pdf: bool = False,
) -> None:
    if pdf:
        render_pdf_page(reference_source, reference_target)
    elif reference_source.is_file():
        shutil.copy2(reference_source, reference_target)
    try:
        pages = render_text(excerpt.read_text(encoding="utf-8-sig"), title)
        rendered = []
        for index, page in enumerate(pages, 1):
            svg_path = output / "real" / f"{slug}-{index}.svg"
            png_path = output / "real" / f"{slug}-{index}.png"
            svg_path.write_text(page.svg, encoding="utf-8")
            svg_page_to_image(page.svg.encode("utf-8"), png_path, dpi=140)
            rendered.append(png_path.relative_to(output).as_posix())
        entries.append(
            {
                "title": title,
                "sourceKind": source_kind,
                "reference": reference_target.relative_to(output).as_posix()
                if reference_target.exists()
                else "",
                "pages": rendered,
                "note": note,
            }
        )
    except Exception as exc:
        entries.append({"title": title, "error": str(exc), "pages": []})


def write_real_scores(output: Path) -> list[dict[str, object]]:
    real_dir = output / "real"
    reference_dir = output / "references"
    real_dir.mkdir(parents=True, exist_ok=True)
    reference_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, object]] = []

    taohuawu_pdf = ROOT / "examples/二胡/桃花坞—李渊清—简谱(1).pdf"
    taohuawu_ref = reference_dir / "taohuawu-p1.png"
    render_pdf_page(taohuawu_pdf, taohuawu_ref)
    try:
        pages = render_text(
            (
                Path(__file__).parent / "mark_review" / "taohuawu-excerpt.jianpu"
            ).read_text(encoding="utf-8-sig"),
            "桃花坞（视觉节录）",
        )
        rendered = []
        for index, page in enumerate(pages, 1):
            svg_path = real_dir / f"taohuawu-{index}.svg"
            png_path = real_dir / f"taohuawu-{index}.png"
            svg_path.write_text(page.svg, encoding="utf-8")
            svg_page_to_image(page.svg.encode("utf-8"), png_path, dpi=140)
            rendered.append(png_path.relative_to(output).as_posix())
        entries.append(
            {
                "title": "《桃花坞》二胡出版谱节录",
                "sourceKind": "人工依据原谱复核构造 · 非 OMR 结果",
                "reference": taohuawu_ref.relative_to(output).as_posix()
                if taohuawu_ref.exists()
                else "",
                "pages": rendered,
                "note": "重点看断音三角、重音、延长号、倚音与长颤音在真实旋律密度下的比例。",
            }
        )
    except Exception as exc:
        entries.append({"title": "《桃花坞》节录", "error": str(exc), "pages": []})

    ruan_mxl = ROOT / "examples/中阮/5.瑞雪迎春 - 分谱_页面_078.mxl"
    ruan_png = ROOT / "examples/中阮/5.瑞雪迎春 - 分谱_页面_078.png"
    ruan_ref = reference_dir / "ruixue-p078.png"
    if ruan_png.is_file():
        shutil.copy2(ruan_png, ruan_ref)
    try:
        scores = musicxml_path_to_scores(
            ruan_mxl,
            target_key="auto",
            title="瑞雪迎春（第 78 页）",
            instrument_profile="ruan",
        )
        renderer = _a4_renderer(
            RenderOptions(title="瑞雪迎春（第 78 页）"),
            A4LayoutOptions(measures_per_system=4),
        )
        pages = renderer.render_scores(scores, title="瑞雪迎春（第 78 页）")
        rendered = []
        issue_counter: Counter[str] = Counter()
        for index, page in enumerate(pages, 1):
            svg_path = real_dir / f"ruixue-{index}.svg"
            png_path = real_dir / f"ruixue-{index}.png"
            svg_path.write_text(page.svg, encoding="utf-8")
            svg_page_to_image(page.svg.encode("utf-8"), png_path, dpi=140)
            rendered.append(png_path.relative_to(output).as_posix())
            issue_counter.update(issue["kind"] for issue in page.scene.geometry_issues)
        entries.append(
            {
                "title": "《瑞雪迎春》中阮第 78 页",
                "sourceKind": "项目既有 Audiveris OMR MusicXML · 真实转换链路",
                "reference": ruan_ref.relative_to(output).as_posix()
                if ruan_ref.exists()
                else "",
                "pages": rendered,
                "note": f"检查和弦、震音、重音与歌词密集页面。几何诊断：{dict(issue_counter) or '无'}",
            }
        )
    except Exception as exc:
        entries.append(
            {"title": "《瑞雪迎春》中阮第 78 页", "error": str(exc), "pages": []}
        )

    append_text_real_entry(
        entries,
        output,
        slug="amanisa",
        title="《阿曼尼莎》二胡出版谱节录",
        excerpt=Path(__file__).parent / "mark_review" / "amanisa-excerpt.jianpu",
        reference_source=ROOT / "examples/二胡/阿曼尼莎 二胡简谱.pdf",
        reference_target=reference_dir / "amanisa-p1.png",
        source_kind="人工依据原谱复核构造 · 非 OMR 结果",
        note="检查高低八度、附点、倚音、断音、延长号与长颤音在另一份真实二胡谱中的效果。",
        pdf=True,
    )
    append_text_real_entry(
        entries,
        output,
        slug="guzheng-sweep-doublemo",
        title="《扫摇和双抹练习》古筝出版谱节录",
        excerpt=Path(__file__).parent
        / "mark_review"
        / "guzheng-sweep-doublemo-excerpt.jianpu",
        reference_source=ROOT
        / "tests/fixtures/visual-sources/guzheng-sweep-doublemo-p1.jpg",
        reference_target=reference_dir / "guzheng-sweep-doublemo-p1.jpg",
        source_kind="人工依据原谱复核构造 · 非 OMR 结果",
        note="检查摇指、扫摇、双抹、刮奏、琶音和花指在与二胡、中阮不同的谱面密度下的效果。",
    )
    return entries


def write_references(output: Path) -> list[dict[str, str]]:
    ref_dir = output / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)
    refs = []
    existing = ROOT / "tmp/pdfs/gb-visual/pages"
    for page, label in [
        (61, "倚音"),
        (63, "波音与颤音"),
        (64, "回音"),
        (67, "琶音"),
        (69, "震音"),
        (71, "断音与重音"),
        (74, "技术符号"),
    ]:
        source = existing / f"gb-{page}.png"
        target = ref_dir / f"gb-{page}.png"
        if source.is_file():
            shutil.copy2(source, target)
            refs.append(
                {
                    "path": target.relative_to(output).as_posix(),
                    "label": f"国标 PDF 第 {page} 页 · {label}",
                }
            )
    technique_dir = ROOT / "examples" / "语法规则"
    technique_labels = {
        "0bac716c77055a779cca0fdc0b5d0a19.jpg": "二胡常用演奏符号 · 项目既有出版参照",
        "0dc6bdecd8f4b13ac7e55d6dbfb8a746.jpg": "古筝右手组合指法 · 项目既有技法参照",
        "722a368b971e0e96242739fd89db09dc.jpg": "古筝其他指法 · 项目既有技法参照",
        "7abcdab191a32c9989fd92d3fc07dfcc.jpg": "古筝左手辅助指法 · 项目既有技法参照",
    }
    for filename, label in technique_labels.items():
        source = technique_dir / filename
        if source.is_file():
            target = ref_dir / filename
            shutil.copy2(source, target)
            refs.append({"path": target.relative_to(output).as_posix(), "label": label})
    return refs


HTML = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>简谱出版视觉审查台</title><style>
:root{--ink:#17202a;--muted:#687386;--line:#dfe4ea;--paper:#fff;--bg:#f3f5f8;--accent:#9d2f2f;--blue:#245b8f;--zoom:1}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 "Microsoft YaHei","Noto Sans CJK SC",sans-serif}header{background:#172536;color:#fff;padding:30px max(24px,calc((100vw - 1500px)/2))}header h1{margin:0 0 6px;font:600 29px/1.3 "Noto Serif CJK SC","SimSun",serif;letter-spacing:.05em}header p{margin:5px 0;color:#cbd5e1}.stats{display:flex;gap:10px;flex-wrap:wrap;margin-top:18px}.stat{background:#ffffff12;border:1px solid #ffffff22;border-radius:7px;padding:7px 12px}.warning{margin:22px max(24px,calc((100vw - 1500px)/2)) 0;background:#fff8e8;border-left:4px solid #c67c16;padding:12px 16px;color:#714b11}.toolbar{position:sticky;top:0;z-index:5;background:#fffffff2;backdrop-filter:blur(10px);border-bottom:1px solid var(--line);padding:14px max(24px,calc((100vw - 1500px)/2));display:flex;gap:12px;align-items:center;flex-wrap:wrap}input,select,button{font:inherit;border:1px solid #cbd3dc;border-radius:6px;background:white;padding:7px 10px;color:var(--ink)}input[type=search]{min-width:240px}input[type=range]{padding:0;min-width:130px}.tabs{display:flex;gap:4px}.tabs button.active{background:#243b55;color:#fff;border-color:#243b55}.panel{display:none;max-width:1500px;margin:auto;padding:24px}.panel.active{display:block}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:16px}.card{background:var(--paper);border:1px solid var(--line);border-radius:10px;overflow:hidden;box-shadow:0 2px 7px #16253608}.card-head{padding:12px 14px 8px;display:flex;gap:8px;align-items:flex-start}.card-head h3{font-size:16px;margin:0;flex:1}.tag{font-size:11px;border-radius:10px;padding:1px 8px;background:#edf1f5;color:#536173;white-space:nowrap}.tag.needs{background:#fff0ee;color:#a13227}.tag.review{background:#fff6df;color:#916312}.tag.ok{background:#eaf6ef;color:#28724a}.syntax{font:12px Consolas,monospace;color:#9d2f68;background:#f9eff5;padding:1px 5px;border-radius:4px}.mark-canvas{height:215px;overflow:auto;background:#fff;border-top:1px solid #edf0f3;border-bottom:1px solid #edf0f3;display:flex;align-items:flex-start;justify-content:center}.mark-canvas svg{display:block;flex:none;width:calc(100% * var(--zoom));height:calc(205px * var(--zoom));min-width:calc(290px * var(--zoom))}.meta{padding:10px 14px 13px;font-size:12px;color:var(--muted)}.meta p{margin:4px 0}.meta details{margin-top:6px}.missing{color:#b42318;font-weight:700}.section-title{display:flex;align-items:end;justify-content:space-between;gap:20px;margin:0 0 15px}.section-title h2{margin:0;font:600 23px "Noto Serif CJK SC","SimSun",serif}.section-title p{margin:0;color:var(--muted)}.real-card,.ref-card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:18px}.compare{display:grid;grid-template-columns:1fr 1fr;gap:14px}.compare h4{margin:0 0 8px;color:var(--muted)}.compare img{display:block;width:100%;height:auto;border:1px solid #e3e6ea;background:#fff}.render-pages{display:grid;gap:10px}.reference-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}.ref-card{margin:0}.ref-card img{width:100%;display:block}.ref-card h3{margin:0 0 10px;font-size:14px}.error{background:#fff0ee;color:#8f271f;padding:12px;border-radius:6px}footer{max-width:1500px;margin:20px auto 40px;padding:0 24px;color:var(--muted);font-size:12px}@media(max-width:760px){.compare{grid-template-columns:1fr}.grid{grid-template-columns:1fr}.panel{padding:14px}.toolbar{position:static}input[type=search]{min-width:160px}.section-title{display:block}}@media print{.toolbar,.warning{display:none}.panel{display:block}.card{break-inside:avoid;box-shadow:none}.mark-canvas{height:auto}.mark-canvas svg{height:auto;width:100%;min-width:0}header{background:white;color:black;padding:10px 0}header p{color:#555}}
</style></head><body>
<header><h1>简谱出版视觉审查台</h1><p>当前渲染引擎实时 SVG · 国标 / 商业出版谱 / 真实转换结果对照</p><p>生成时间：__GENERATED__ · 引擎：__ENGINE__ · 当前提交：__COMMIT__</p><div class="stats">__STATS__</div></header>
<div class="warning"><b>验收口径：</b>“结构通过”只表示找到了目标图元且没有渲染异常，不代表视觉已符合出版要求。橙色与红色项目仍需人工依据样例审查。</div>
<nav class="toolbar"><div class="tabs"><button class="active" data-tab="marks">标记逐项</button><button data-tab="real">真实谱子</button><button data-tab="references">国标依据</button></div><input id="search" type="search" placeholder="搜索名称、ID、语法…"><select id="instrument"><option value="">全部乐器</option><option value="erhu">二胡</option><option value="ruan">阮</option><option value="guzheng">古筝</option></select><select id="category"><option value="">全部类别</option><option value="articulation">发音</option><option value="ornament">装饰音</option><option value="technical">演奏技术</option><option value="spanner">跨音/组合</option></select><select id="visual"><option value="">全部视觉状态</option><option value="needs">重点修订</option><option value="review">对照复核</option></select><label>缩放 <input id="zoom" type="range" min="0.75" max="3" step="0.25" value="1"><span id="zoomValue">100%</span></label><span id="visibleCount"></span></nav>
<main><section id="marks" class="panel active"><div class="section-title"><h2>标记与组合案例</h2><p>每个画面均来自本次运行生成的 SVG，可缩放、筛选并查看源文件。</p></div><div id="markGrid" class="grid">__CARDS__</div></section>
<section id="real" class="panel"><div class="section-title"><h2>真实谱子对照</h2><p>明确区分 OMR 结果与人工复核构造的视觉覆盖用例。</p></div>__REAL__</section>
<section id="references" class="panel"><div class="section-title"><h2>国标原始页面</h2><p>不使用文字转述代替形状核对；应直接比较弧线、笔重、比例和置位。</p></div><div class="reference-grid">__REFERENCES__</div></section></main>
<footer>生成命令：<code>PYTHONPATH=backend python tools/build_mark_review.py</code> · 所有 SVG 和 PNG 同步保存在本目录，可单独打开检查。</footer>
<script>
const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
qa('[data-tab]').forEach(b=>b.onclick=()=>{qa('[data-tab]').forEach(x=>x.classList.toggle('active',x===b));qa('.panel').forEach(p=>p.classList.toggle('active',p.id===b.dataset.tab));filter()});
function filter(){const text=q('#search').value.trim().toLowerCase(),inst=q('#instrument').value,cat=q('#category').value,vis=q('#visual').value;let n=0;qa('.mark-card').forEach(c=>{const show=(!text||c.dataset.search.includes(text))&&(!inst||c.dataset.instrument===inst)&&(!cat||c.dataset.category===cat)&&(!vis||c.dataset.visual===vis);c.hidden=!show;if(show)n++});q('#visibleCount').textContent=`显示 ${n} / ${qa('.mark-card').length}`}
['search','instrument','category','visual'].forEach(id=>q('#'+id).addEventListener('input',filter));q('#zoom').oninput=e=>{document.documentElement.style.setProperty('--zoom',e.target.value);q('#zoomValue').textContent=Math.round(e.target.value*100)+'%'};filter();
</script></body></html>"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/mark-review")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--skip-real-scores", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    svg_dir = args.output / "marks"
    svg_dir.mkdir(exist_ok=True)
    cases = json.loads(args.cases.read_text(encoding="utf-8-sig"))
    cards = []
    manifest = []
    engines = set()
    for index, case in enumerate(cases, 1):
        item = dict(case)
        item["category"] = category_for(case)
        item["visual"] = (
            "needs"
            if (str(case["instrument"]), str(case["id"])) in NEEDS_REVISION_CASES
            else "review"
        )
        item["construction"] = (
            "自绘路径" if case["id"] in SELF_DRAWN_IDS else "字体/组合图元"
        )
        item["standard"] = STANDARD.get(
            str(case["id"]), "乐器出版记法与项目内审计矩阵；需结合原谱复核"
        )
        item["focus"] = VISUAL_FOCUS.get(
            str(case["id"]), "核对字形、尺寸、笔重、置位和与相邻符号的间距。"
        )
        name = f"{index:02d}-{case['instrument']}-{case['id']}"
        try:
            page = render_text(build_text(case))[0]
            svg, check = crop_svg(page, case)
            (svg_dir / f"{name}.svg").write_text(svg, encoding="utf-8")
            engines.add(str(check["engine"]))
            item.update(check)
            item["svg"] = f"marks/{name}.svg"
            error = ""
        except Exception as exc:
            svg = ""
            error = str(exc)
            item.update({"found": False, "error": error, "diagnostics": {}})
        manifest.append(item)
        visual_label = "重点修订" if item["visual"] == "needs" else "对照复核"
        structure = (
            '<span class="tag ok">结构通过</span>'
            if item.get("found") and not error
            else '<span class="tag needs">结构异常</span>'
        )
        body = svg if svg else f'<div class="error">{escape(error)}</div>'
        cards.append(
            f'''<article class="card mark-card" data-instrument="{case["instrument"]}" data-category="{item["category"]}" data-visual="{item["visual"]}" data-search="{escape(str(case).lower(), quote=True)}"><div class="card-head"><h3>{index:02d} · {escape(str(case["label"]))}</h3><span class="tag {item["visual"]}">{visual_label}</span>{structure}</div><div class="meta"><span class="syntax">{escape(str(case["id"]))}</span> <span class="syntax">{escape(str(case["mark"]))}</span> · {escape(str(case["instrument"]))} · {escape(item["construction"])}</div><div class="mark-canvas">{body}</div><div class="meta"><p>{escape(item["standard"])}</p><p>{escape(item["focus"])}</p><details><summary>结构诊断与源文件</summary><p>目标图元：{item.get("targetCount", 0)}；几何诊断：{escape(str(item.get("diagnostics", {})))}</p><p><a href="marks/{name}.svg" target="_blank">打开独立 SVG</a></p><pre>{escape(build_text(case))}</pre></details></div></article>'''
        )
        print(
            f"[{index:02d}/{len(cases)}] {name}: {'ok' if item.get('found') else 'CHECK'}",
            flush=True,
        )

    real_entries = [] if args.skip_real_scores else write_real_scores(args.output)
    references = write_references(args.output)
    real_html = []
    for entry in real_entries:
        error = (
            f'<div class="error">{escape(str(entry.get("error")))}</div>'
            if entry.get("error")
            else ""
        )
        reference = (
            f'<div><h4>原始出版谱 / 输入</h4><img src="{entry.get("reference", "")}" loading="lazy"></div>'
            if entry.get("reference")
            else ""
        )
        pages = "".join(
            f'<img src="{path}" loading="lazy">' for path in entry.get("pages", [])
        )
        real_html.append(
            f'<article class="real-card"><h3>{escape(str(entry["title"]))}</h3><p>{escape(str(entry.get("sourceKind", "")))}</p><p>{escape(str(entry.get("note", "")))}</p>{error}<div class="compare">{reference}<div><h4>当前简谱输出</h4><div class="render-pages">{pages}</div></div></div></article>'
        )
    reference_html = "".join(
        f'<article class="ref-card"><h3>{escape(ref["label"])}</h3><a href="{ref["path"]}"><img src="{ref["path"]}" loading="lazy"></a></article>'
        for ref in references
    )
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        commit = "unknown"
    found = sum(1 for item in manifest if item.get("found"))
    stats = "".join(
        f'<span class="stat">{label}：<b>{value}</b></span>'
        for label, value in [
            ("案例", len(manifest)),
            ("注册标记", len(PERFORMANCE_MARKS)),
            ("结构通过", f"{found}/{len(manifest)}"),
            (
                "自绘路径案例",
                sum(item["construction"] == "自绘路径" for item in manifest),
            ),
            ("真实谱例", len(real_entries)),
        ]
    )
    html = (
        HTML.replace("__GENERATED__", datetime.now().isoformat(timespec="seconds"))
        .replace("__ENGINE__", escape(", ".join(sorted(engines)) or "error"))
        .replace("__COMMIT__", commit)
        .replace("__STATS__", stats)
        .replace("__CARDS__", "".join(cards))
        .replace("__REAL__", "".join(real_html) or "<p>本次跳过真实谱例。</p>")
        .replace("__REFERENCES__", reference_html)
    )
    (args.output / "index.html").write_text(html, encoding="utf-8")
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"审查台：{args.output / 'index.html'}")


if __name__ == "__main__":
    main()
